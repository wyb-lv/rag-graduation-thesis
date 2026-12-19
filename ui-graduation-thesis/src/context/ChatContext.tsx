import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Conversation, Message, User, SourceCitation, ActiveView, UserRoleType } from '@/types'
import rawData from '@/data/conversations.json'
import {
  askQuestionStream,
  askVoiceStream,
  deleteConversation as deleteConversationApi,
  getConversationMessages,
  listConversations,
} from '@/services/conversationService'
import { bumpAuthEpoch, fetchMyProfile, getKhoa, getRole, logoutApi } from '@/services/authService'
import { ROLES } from '@/services/accountService'

export type RightSidebarTab = 'hidden' | 'sources' | 'detail'

interface ChatContextType {
  // Navigation / View
  activeView: ActiveView
  setActiveView: (view: ActiveView) => void

  // Auth
  token: string | null
  /** ADMIN dùng mọi tính năng; STAFF, LECTURER, STUDENT chỉ hỏi đáp AI. */
  isAdmin: boolean
  userRole: UserRoleType
  userCohort: number | undefined
  selectedStore: string
  setSelectedStore: (store: string) => void
  currentUser: string | null
  loginSuccess: (token: string, username: string) => void
  logout: () => void

  // Left Sidebar
  isLeftSidebarExpanded: boolean
  toggleLeftSidebar: () => void

  // Right Sidebar (Tài liệu tham chiếu)
  rightSidebarTab: RightSidebarTab
  setRightSidebarTab: (tab: RightSidebarTab) => void
  toggleRightSidebar: () => void
  selectedSourceIndex: number
  setSelectedSourceIndex: (idx: number) => void
  openSourceDetail: (index?: number, msgSources?: SourceCitation[]) => void

  // User
  user: User

  // Chat & Conversations
  conversations: Conversation[]
  activeId: string | null
  messages: Message[]
  isLoading: boolean
  sources: SourceCitation[]

  // Actions
  selectConversation: (id: string) => void
  startNewChat: () => void
  deleteConversation: (id: string) => Promise<void>
  sendMessage: (content: string) => Promise<void>
  sendVoiceMessage: (file: File, durationSec: number) => Promise<void>
}

// Bản demo cũ từng lưu token giả; dọn đi để máy đó không vào được giao diện mà không đăng nhập
if (localStorage.getItem('accessToken')?.startsWith('demo-jwt-token')) {
  ;['accessToken', 'refreshToken', 'username', 'khoa'].forEach((k) => localStorage.removeItem(k))
}

function sourceIdentity(source: SourceCitation): string {
  return `${source.documentId ?? source.title}::${source.text ?? ''}`
}

function collectConversationSources(messages: Message[]): SourceCitation[] {
  const collected: SourceCitation[] = []
  const seen = new Set<string>()

  for (let i = messages.length - 1; i >= 0; i--) {
    const msgSources = messages[i].sources
    if (!msgSources || msgSources.length === 0) continue
    const sorted = [...msgSources].sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
    for (const src of sorted) {
      const key = sourceIdentity(src)
      if (!seen.has(key)) {
        seen.add(key)
        collected.push(src)
      }
    }
  }

  return collected
}

const ChatContext = createContext<ChatContextType | null>(null)

export function ChatProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('accessToken'))
  const [currentUser, setCurrentUser] = useState<string | null>(() => localStorage.getItem('username'))
  const [profileCohort, setProfileCohort] = useState<number | undefined>(undefined)
  const [profileRole, setProfileRole] = useState<UserRoleType | undefined>(undefined)
  const [selectedStore, setSelectedStore] = useState<string>('')
  const [activeView, setActiveView] = useState<ActiveView>('chat')

  const rawRole = getRole(token)
  const effectiveRole = profileRole ?? rawRole
  const userRole: UserRoleType = ROLES.find((r) => r.value === effectiveRole)?.value ?? 'STUDENT'
  const userCohort = profileCohort ?? getKhoa()

  const [isLeftSidebarExpanded, setIsLeftSidebarExpanded] = useState(false)
  const [rightSidebarTab, setRightSidebarTab] = useState<RightSidebarTab>('hidden')
  const [selectedSourceIndex, setSelectedSourceIndex] = useState(0)

  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const activeIdRef = useRef<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  // Mỗi hội thoại một session_id do server cấp ở câu hỏi đầu; gửi lại ở các câu sau để server nhớ ngữ cảnh.
  // Hội thoại nạp từ server dùng chính id của nó làm session_id.
  const sessionIds = useRef(new Map<string, string>())
  // Tăng mỗi lần chọn / mở chat mới: kết quả nạp tin nhắn của lần chọn cũ (về trễ) không được ghi đè màn hình hiện tại
  const navSeq = useRef(0)
  const sendingRef = useRef(false)
  const idSeqRef = useRef(0)
  const streamControllersRef = useRef(new Map<string, AbortController>())
  const voiceUrlsByChatRef = useRef(new Map<string, string[]>())

  const nextId = (prefix: string) =>
    `${prefix}-${typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${++idSeqRef.current}`}`

  const revokeVoiceUrls = (chatId?: string) => {
    if (chatId) {
      voiceUrlsByChatRef.current.get(chatId)?.forEach((url) => URL.revokeObjectURL(url))
      voiceUrlsByChatRef.current.delete(chatId)
      return
    }
    voiceUrlsByChatRef.current.forEach((urls) => urls.forEach((url) => URL.revokeObjectURL(url)))
    voiceUrlsByChatRef.current.clear()
  }

  const abortAllStreams = () => {
    streamControllersRef.current.forEach((ctrl) => ctrl.abort())
    streamControllersRef.current.clear()
    sendingRef.current = false
    setIsLoading(false)
  }

  const setActiveChatId = (id: string | null) => {
    activeIdRef.current = id
    setActiveId(id)
  }

  const [currentMessages, setCurrentMessages] = useState<Message[]>([])
  const sources = useMemo(() => collectConversationSources(currentMessages), [currentMessages])

  const rawUser = rawData.user as User
  const user: User = {
    ...rawUser,
    name: currentUser || rawUser.name,
    initials: currentUser ? currentUser.slice(0, 2).toUpperCase() : rawUser.initials,
  }

  const loginSuccess = (newToken: string, newUsername: string) => {
    bumpAuthEpoch()
    localStorage.setItem('accessToken', newToken)
    localStorage.setItem('username', newUsername)
    setToken(newToken)
    setCurrentUser(newUsername)
    setActiveView('chat')
  }

  const logout = () => {
    bumpAuthEpoch()
    abortAllStreams()
    logoutApi(localStorage.getItem('refreshToken'))
    revokeVoiceUrls()
    localStorage.removeItem('accessToken')
    localStorage.removeItem('refreshToken')
    localStorage.removeItem('username')
    localStorage.removeItem('khoa')
    setToken(null)
    setCurrentUser(null)
    setProfileCohort(undefined)
    setProfileRole(undefined)
    setSelectedStore('')
    setActiveView('chat')
  }

  useEffect(() => {
    const onRefreshed = (e: Event) => {
      const nextToken = (e as CustomEvent<string>).detail
      if (typeof nextToken === 'string' && nextToken) {
        setToken(nextToken)
      }
    }
    window.addEventListener('auth:expired', logout)
    window.addEventListener('auth:refreshed', onRefreshed)
    return () => {
      window.removeEventListener('auth:expired', logout)
      window.removeEventListener('auth:refreshed', onRefreshed)
    }
  }, [])

  useEffect(() => {
    return () => {
      abortAllStreams()
      revokeVoiceUrls()
    }
  }, [])

  // Đăng nhập (hoặc tải lại trang khi còn token): nạp danh sách hội thoại của người dùng từ server; đăng xuất: bỏ sạch
  useEffect(() => {
    if (!token) {
      navSeq.current++
      sessionIds.current.clear()
      setProfileCohort(undefined)
      setProfileRole(undefined)
      setSelectedStore('')
      setConversations([])
      setActiveChatId(null)
      setCurrentMessages([])
      setSelectedSourceIndex(0)
      setRightSidebarTab('hidden')
      return
    }
    let cancelled = false
    fetchMyProfile().then((profile) => {
      if (!cancelled && profile) {
        setProfileCohort(profile.cohort)
        setProfileRole(profile.role)
      }
    })
    listConversations()
      .then((list) => {
        if (cancelled) return
        list.forEach((c) => sessionIds.current.set(c.id, c.id))
        // chat mới tạo trong lúc chờ nằm trên cùng, bỏ qua id đã ánh xạ sang session_id server
        setConversations((prev) => {
          const mappedSids = new Set(sessionIds.current.values())
          return [...prev, ...list.filter((c) => !prev.some((p) => p.id === c.id) && !mappedSids.has(c.id))]
        })
      })
      .catch((err) => console.warn('[ChatHSU] Không tải được lịch sử chat:', err))
    return () => {
      cancelled = true
    }
  }, [token])

  const toggleLeftSidebar = () => setIsLeftSidebarExpanded((prev) => !prev)

  const toggleRightSidebar = () => {
    setRightSidebarTab((prev) => (prev === 'hidden' ? 'sources' : 'hidden'))
  }

  const openSourceDetail = (index = 0, msgSources?: SourceCitation[]) => {
    const target = msgSources?.[index]
    const matchedIdx = target
      ? sources.findIndex((s) => s.id === target.id || sourceIdentity(s) === sourceIdentity(target))
      : -1
    setSelectedSourceIndex(matchedIdx >= 0 ? matchedIdx : 0)
    setRightSidebarTab('detail')
  }

  const selectConversation = async (id: string) => {
    const seq = ++navSeq.current
    setActiveView('chat')
    setActiveChatId(id)
    setSelectedSourceIndex(0)
    const conv = conversations.find((c) => c.id === id)
    setCurrentMessages(conv?.messages || [])
    // Hội thoại từ server chưa có tin nhắn (danh sách chỉ trả tiêu đề): nạp khi mở; chat tạo ở đây luôn có sẵn tin nhắn
    if (!conv || conv.messages.length > 0) return
    try {
      const msgs = await getConversationMessages(id)
      setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, messages: msgs } : c)))
      if (seq === navSeq.current) setCurrentMessages(msgs)
    } catch (err: unknown) {
      if (seq !== navSeq.current) return
      const errMsg = err instanceof Error ? err.message : 'Có lỗi xảy ra'
      setCurrentMessages([{ id: `load-error-${id}`, role: 'assistant', content: `Xin lỗi, không tải được cuộc hội thoại này: ${errMsg}` }])
    }
  }

  const startNewChat = () => {
    navSeq.current++
    setActiveView('chat')
    setActiveChatId(null)
    setCurrentMessages([])
    setSelectedSourceIndex(0)
    setRightSidebarTab('hidden')
  }

  const deleteConversation = async (id: string) => {
    streamControllersRef.current.get(id)?.abort()
    streamControllersRef.current.delete(id)
    revokeVoiceUrls(id)
    const sid = sessionIds.current.get(id)
    if (sid) {
      await deleteConversationApi(sid)
    }
    sessionIds.current.delete(id)
    setConversations((prev) => prev.filter((c) => c.id !== id))
    if (activeIdRef.current === id) {
      navSeq.current++
      setActiveChatId(null)
      setCurrentMessages([])
      setSelectedSourceIndex(0)
      setRightSidebarTab('hidden')
    }
  }

  const updateConvMessage = (chatId: string, msgId: string, updater: (msg: Message) => Message) => {
    setConversations((prev) =>
      prev.map((c) =>
        c.id === chatId ? { ...c, messages: c.messages.map((m) => (m.id === msgId ? updater(m) : m)) } : c
      )
    )
  }

  const sendMessage = async (content: string) => {
    if (sendingRef.current) return
    sendingRef.current = true
    navSeq.current++

    const userMsg: Message = { id: nextId('user'), role: 'user', content }
    const botMsgId = nextId('assistant')
    const botMsgPlaceholder: Message = { id: botMsgId, role: 'assistant', content: '', sources: [] }
    const updatedMessages = [...currentMessages, userMsg, botMsgPlaceholder]
    setCurrentMessages(updatedMessages)
    setIsLoading(true)
    let currentChatId = activeIdRef.current

    if (!currentChatId) {
      currentChatId = nextId('chat')
      setActiveChatId(currentChatId)
      const newConv: Conversation = {
        id: currentChatId,
        title: content.slice(0, 30),
        messages: updatedMessages,
      }
      setConversations((prev) => [newConv, ...prev])
    } else {
      setConversations((prev) =>
        prev.map((c) => (c.id === currentChatId ? { ...c, messages: [...c.messages, userMsg, botMsgPlaceholder] } : c))
      )
    }
    const chatId = currentChatId
    const controller = new AbortController()
    streamControllersRef.current.set(chatId, controller)
    let accumulatedContent = ''
    let latestSources: SourceCitation[] = []
    try {
      await askQuestionStream(content, {
        onSession: (sessionId) => sessionIds.current.set(chatId, sessionId),
        onSources: (incomingSources) => {
          latestSources = incomingSources
          updateConvMessage(chatId, botMsgId, (msg) => ({ ...msg, sources: incomingSources }))
          if (activeIdRef.current === chatId) {
            setCurrentMessages((prev) =>
              prev.map((msg) => (msg.id === botMsgId ? { ...msg, sources: incomingSources } : msg))
            )
          }
        },
        onDelta: (deltaText) => {
          accumulatedContent += deltaText
          updateConvMessage(chatId, botMsgId, (msg) => ({ ...msg, content: accumulatedContent }))
          if (activeIdRef.current === chatId) {
            setCurrentMessages((prev) =>
              prev.map((msg) => (msg.id === botMsgId ? { ...msg, content: accumulatedContent } : msg))
            )
          }
        },
      }, undefined, sessionIds.current.get(chatId), controller.signal, selectedStore || undefined)

      if (controller.signal.aborted) return
      const finalBotMsg: Message = {
        id: botMsgId,
        role: 'assistant',
        content: accumulatedContent,
        sources: latestSources,
      }
      updateConvMessage(chatId, botMsgId, () => finalBotMsg)
      if (activeIdRef.current === chatId) {
        setCurrentMessages((prev) => prev.map((msg) => (msg.id === botMsgId ? finalBotMsg : msg)))
      }
    } catch (err: unknown) {
      if (controller.signal.aborted) return
      const errMsg = err instanceof Error ? err.message : 'Có lỗi xảy ra'
      const errorContent = `${accumulatedContent ? `${accumulatedContent}\n\n` : ''}Xin lỗi, đã xảy ra lỗi: ${errMsg}`
      const errorMsg: Message = { id: botMsgId, role: 'assistant', content: errorContent, sources: latestSources }
      updateConvMessage(chatId, botMsgId, () => errorMsg)
      if (activeIdRef.current === chatId) {
        setCurrentMessages((prev) => prev.map((msg) => (msg.id === botMsgId ? errorMsg : msg)))
      }
    } finally {
      if (streamControllersRef.current.get(chatId) === controller) {
        streamControllersRef.current.delete(chatId)
      }
      sendingRef.current = false
      setIsLoading(false)
    }
  }

  /**
   * Luồng 1: Người dùng chọn file âm thanh và bấm Gửi:
   * - Hiện ngay bong bóng tin nhắn Voice bên phải (có nút Play/Pause nghe lại kèm thời lượng đoạn voice).
   * - Gửi file lên POST /ask/voice/stream để server tách chữ và gọi thẳng sang ask/stream.
   */
  const sendVoiceMessage = async (file: File, durationSec: number) => {
    if (sendingRef.current) return
    sendingRef.current = true
    navSeq.current++

    const audioUrl = URL.createObjectURL(file)
    const userMsgId = nextId('user-voice')
    const userMsg: Message = {
      id: userMsgId,
      role: 'user',
      content: file.name,
      audioUrl,
      audioDuration: durationSec,
      audioFileName: file.name,
    }
    const botMsgId = nextId('assistant')
    const botMsgPlaceholder: Message = { id: botMsgId, role: 'assistant', content: '', sources: [] }
    const updatedMessages = [...currentMessages, userMsg, botMsgPlaceholder]
    setCurrentMessages(updatedMessages)
    setIsLoading(true)

    let currentChatId = activeIdRef.current
    if (!currentChatId) {
      currentChatId = nextId('chat')
      setActiveChatId(currentChatId)
      const newConv: Conversation = {
        id: currentChatId,
        title: `Tin nhắn thoại (${file.name.slice(0, 18)})`,
        messages: updatedMessages,
      }
      setConversations((prev) => [newConv, ...prev])
    } else {
      setConversations((prev) =>
        prev.map((c) => (c.id === currentChatId ? { ...c, messages: [...c.messages, userMsg, botMsgPlaceholder] } : c))
      )
    }

    const chatId = currentChatId
    const chatUrls = voiceUrlsByChatRef.current.get(chatId) ?? []
    chatUrls.push(audioUrl)
    voiceUrlsByChatRef.current.set(chatId, chatUrls)

    const controller = new AbortController()
    streamControllersRef.current.set(chatId, controller)
    let accumulatedContent = ''
    let latestSources: SourceCitation[] = []

    try {
      await askVoiceStream(file, {
        onSession: (sessionId) => sessionIds.current.set(chatId, sessionId),
        onTranscription: (transcribedText) => {
          if (transcribedText) {
            setConversations((prev) =>
              prev.map((c) =>
                c.id === chatId
                  ? {
                      ...c,
                      title: c.title.startsWith('Tin nhắn thoại') ? transcribedText.slice(0, 30) : c.title,
                      messages: c.messages.map((m) => (m.id === userMsgId ? { ...m, content: transcribedText } : m)),
                    }
                  : c
              )
            )
            if (activeIdRef.current === chatId) {
              setCurrentMessages((prev) =>
                prev.map((msg) => (msg.id === userMsgId ? { ...msg, content: transcribedText } : msg))
              )
            }
          }
        },
        onSources: (incomingSources) => {
          latestSources = incomingSources
          updateConvMessage(chatId, botMsgId, (msg) => ({ ...msg, sources: incomingSources }))
          if (activeIdRef.current === chatId) {
            setCurrentMessages((prev) =>
              prev.map((msg) => (msg.id === botMsgId ? { ...msg, sources: incomingSources } : msg))
            )
          }
        },
        onDelta: (deltaText) => {
          accumulatedContent += deltaText
          updateConvMessage(chatId, botMsgId, (msg) => ({ ...msg, content: accumulatedContent }))
          if (activeIdRef.current === chatId) {
            setCurrentMessages((prev) =>
              prev.map((msg) => (msg.id === botMsgId ? { ...msg, content: accumulatedContent } : msg))
            )
          }
        },
      }, { signal: controller.signal, kho: selectedStore || undefined }, sessionIds.current.get(chatId))

      if (controller.signal.aborted) return
      const finalBotMsg: Message = {
        id: botMsgId,
        role: 'assistant',
        content: accumulatedContent,
        sources: latestSources,
      }
      updateConvMessage(chatId, botMsgId, () => finalBotMsg)
      if (activeIdRef.current === chatId) {
        setCurrentMessages((prev) => prev.map((msg) => (msg.id === botMsgId ? finalBotMsg : msg)))
      }
    } catch (err: unknown) {
      if (controller.signal.aborted) return
      const errMsg = err instanceof Error ? err.message : 'Có lỗi xảy ra khi xử lý file âm thanh'
      const errorContent = `${accumulatedContent ? `${accumulatedContent}\n\n` : ''}Xin lỗi, đã xảy ra lỗi: ${errMsg}`
      const errorMsg: Message = { id: botMsgId, role: 'assistant', content: errorContent, sources: latestSources }
      updateConvMessage(chatId, botMsgId, () => errorMsg)
      if (activeIdRef.current === chatId) {
        setCurrentMessages((prev) => prev.map((msg) => (msg.id === botMsgId ? errorMsg : msg)))
      }
    } finally {
      if (streamControllersRef.current.get(chatId) === controller) {
        streamControllersRef.current.delete(chatId)
      }
      sendingRef.current = false
      setIsLoading(false)
    }
  }

  return (
    <ChatContext.Provider
      value={{
        activeView,
        setActiveView,
        token,
        isAdmin: userRole === 'ADMIN',
        userRole,
        userCohort,
        selectedStore,
        setSelectedStore,
        currentUser,
        loginSuccess,
        logout,
        isLeftSidebarExpanded,
        toggleLeftSidebar,
        rightSidebarTab,
        setRightSidebarTab,
        toggleRightSidebar,
        selectedSourceIndex,
        setSelectedSourceIndex,
        openSourceDetail,
        user,
        conversations,
        activeId,
        messages: currentMessages,
        isLoading,
        sources,
        selectConversation,
        startNewChat,
        deleteConversation,
        sendMessage,
        sendVoiceMessage,
      }}
    >
      {children}
    </ChatContext.Provider>
  )
}

export function useChat() {
  const ctx = useContext(ChatContext)
  if (!ctx) throw new Error('useChat must be used within a ChatProvider')
  return ctx
}

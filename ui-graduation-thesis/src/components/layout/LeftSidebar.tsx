import { useState } from 'react'
import { SidebarLeftIcon, SearchIcon, PencilIcon } from '@/components/icons'
import { ChatHistoryList } from '@/components/sidebar/ChatHistoryList'
import { UserProfile } from '@/components/sidebar/UserProfile'
import { useChat } from '@/context/ChatContext'

export function LeftSidebar() {
  const {
    user,
    isAdmin,
    conversations,
    activeId,
    toggleLeftSidebar,
    startNewChat,
    selectConversation,
    deleteConversation,
    activeView,
    setActiveView,
  } = useChat()
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')

  const trimmedQuery = searchQuery.trim().toLowerCase()
  const visibleConversations = trimmedQuery
    ? conversations.filter((c) => c.title.toLowerCase().includes(trimmedQuery))
    : conversations

  const toggleSearch = () => {
    setSearchOpen((prev) => {
      if (prev) setSearchQuery('')
      return !prev
    })
  }

  return (
    <aside className="w-[260px] h-full flex flex-col justify-between bg-sidebar text-fg z-20 flex-shrink-0 select-none border-r border-stroke">
      {/* Header: Title bên trái, Search + Toggle bên phải chữ */}
      <div className="h-14 flex items-center justify-between px-3 flex-shrink-0">
        <span className="text-[17px] font-semibold tracking-tight text-fg pl-1">
          {import.meta.env.VITE_APP_TITLE || 'ChatHSU'}
        </span>
        <div className="flex items-center gap-0.5 text-muted">
          <button
            aria-label="Tìm kiếm"
            aria-expanded={searchOpen}
            title="Tìm kiếm đoạn chat"
            onClick={toggleSearch}
            className={`w-9 h-9 flex items-center justify-center rounded-lg transition-colors ${
              searchOpen ? 'bg-panel text-fg' : 'hover:text-fg hover:bg-hover'
            }`}
            type="button"
          >
            <SearchIcon className="w-5 h-5" />
          </button>
          <button
            aria-label="Đóng thanh bên"
            className="w-9 h-9 flex items-center justify-center hover:text-fg rounded-lg hover:bg-hover transition-colors"
            type="button"
            onClick={toggleLeftSidebar}
          >
            <SidebarLeftIcon className="w-5 h-5" />
          </button>
        </div>
      </div>

      {/* Main scroll list: Container px-2 (8px), pt-1.5 (6px) */}
      <div className="flex-1 flex flex-col min-h-0 overflow-y-auto no-scrollbar px-2 pt-1.5">
        {searchOpen && (
          <div className="mb-3 px-0.5">
            <input
              type="search"
              autoFocus
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm lịch sử chat…"
              aria-label="Lọc lịch sử hội thoại"
              className="w-full h-8 px-2.5 rounded-lg bg-surface border border-stroke text-[13px] text-fg placeholder:text-muted focus:outline-none focus:border-stroke-strong"
            />
          </div>
        )}

        <div className="space-y-1 mb-5 text-[14px]">
          {/* Hàng 2: Đoạn chat mới - pl-2 (8px) + container 8px = đúng 16px (Tâm X = 26px) */}
          <button
            className={`w-full h-9 flex items-center gap-3 pl-2 pr-3 rounded-lg transition-colors text-left ${
              activeView === 'chat' && !activeId
                ? 'bg-panel text-fg font-medium'
                : 'text-fg-secondary font-normal hover:bg-hover hover:text-fg'
            }`}
            type="button"
            onClick={startNewChat}
          >
            <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
              <PencilIcon className="w-5 h-5 text-current" />
            </div>
            <span className="truncate">Đoạn chat mới</span>
          </button>

          {/* Hàng 3: Tải tài liệu & OCR */}
          {isAdmin && (
            <button
              className={`w-full h-9 flex items-center gap-3 pl-2 pr-3 rounded-lg transition-colors text-left ${
                activeView === 'ocr'
                  ? 'bg-panel text-fg font-medium'
                  : 'text-fg-secondary font-normal hover:bg-hover hover:text-fg'
              }`}
              type="button"
              onClick={() => setActiveView('ocr')}
            >
              <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
                <svg className="w-5 h-5 text-current" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
              </div>
              <span className="truncate">Tải tài liệu & OCR</span>
            </button>
          )}

          {/* Hàng 4: Quản lý tài khoản */}
          {isAdmin && (
            <button
              className={`w-full h-9 flex items-center gap-3 pl-2 pr-3 rounded-lg transition-colors text-left ${
                activeView === 'accounts'
                  ? 'bg-panel text-fg font-medium'
                  : 'text-fg-secondary font-normal hover:bg-hover hover:text-fg'
              }`}
              type="button"
              onClick={() => setActiveView('accounts')}
            >
              <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
                <svg className="w-5 h-5 text-current" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" />
                </svg>
              </div>
              <span className="truncate">Quản lý tài khoản</span>
            </button>
          )}
        </div>

        {/* Danh sách lịch sử chat */}
        <ChatHistoryList
          conversations={visibleConversations}
          activeId={activeView === 'chat' ? activeId : null}
          onSelect={selectConversation}
          onDelete={deleteConversation}
        />
      </div>

      {/* Hồ sơ người dùng ở đáy */}
      <UserProfile user={user} />
    </aside>
  )
}
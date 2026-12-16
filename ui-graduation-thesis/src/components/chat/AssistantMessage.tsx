import { Children, cloneElement, isValidElement, useMemo, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Message, SourceCitation } from '@/types'
import { MessageActions } from './MessageActions'
import { useChat } from '@/context/ChatContext'

interface AssistantMessageProps {
  message: Message
  isStreaming?: boolean
}

const CITATION_RE = /\[([^[\]\n]{4,180})\]/g
const CITATION_KEYWORD_RE =
  /(?:điều|khoản|điểm|chương|quy chế|quy định|thông báo|hướng dẫn|biểu mẫu|phụ lục|\.pdf|\.docx?)/i
const SKIP_CITATION_TAGS = new Set(['code', 'pre', 'a', 'button'])
const CITATION_PILL_BASE_CLASS =
  'inline-flex items-center px-1.5 py-[1.5px] ml-1 mr-0 rounded-full bg-panel/80 border border-stroke text-[10px] leading-[1.2] text-muted font-normal align-[1px]'

function findMatchingSourceIndex(citationText: string, sources: SourceCitation[]): number {
  if (sources.length === 0) return -1
  const lower = citationText.toLowerCase()
  const docPart = lower.split(',')[0].trim().replace(/\.(pdf|docx?|txt|md)$/i, '')
  const dieuMatch = lower.match(/điều\s+(\d+[a-z]?)/i)
  const dieuNeedle = dieuMatch ? `điều ${dieuMatch[1]}` : null
  const trangMatch = lower.match(/trang\s+(\d+)/)
  const khoanMatch = lower.match(/khoản\s+(\d+)/i)
  const khoanRe = khoanMatch
    ? new RegExp(`(?:^|\\n)\\s*${khoanMatch[1]}\\.\\s|khoản\\s+${khoanMatch[1]}\\b`, 'i')
    : null

  let bestIndex = -1
  let bestScore = 0

  for (let i = 0; i < sources.length; i++) {
    const src = sources[i]
    const titleLower = src.title.toLowerCase().replace(/\.(pdf|docx?|txt|md)$/i, '')
    let score = 0

    if (docPart.length >= 4 && (titleLower.includes(docPart) || docPart.includes(titleLower))) {
      score += 10
    }
    if (dieuNeedle) {
      if ((src.dieu ?? '').toLowerCase().includes(dieuNeedle)) {
        score += 8
      } else if ((src.text ?? '').toLowerCase().includes(dieuNeedle)) {
        score += 3
      }
    }
    if (khoanRe?.test(src.text ?? '')) {
      score += 6
    }
    // hai đoạn cùng Điều nằm ở hai trang khác nhau
    if (trangMatch && src.trang?.startsWith(`Trang ${trangMatch[1]}`)) {
      score += 2
    }

    if (score > bestScore) {
      bestScore = score
      bestIndex = i
    }
  }

  return bestScore > 0 ? bestIndex : -1
}

function renderCitationsInString(
  text: string,
  sources: SourceCitation[],
  openSourceDetail: (index?: number, msgSources?: SourceCitation[]) => void,
  keyPrefix: string
): ReactNode {
  if (!text.includes('[')) return text

  const regex = new RegExp(CITATION_RE.source, 'g')
  const parts: ReactNode[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null

  while ((match = regex.exec(text)) !== null) {
    const inner = match[1].trim()
    const matchedIdx = findMatchingSourceIndex(inner, sources)
    const isCitation = matchedIdx >= 0 || CITATION_KEYWORD_RE.test(inner)
    if (!isCitation) continue

    if (match.index > lastIndex) {
      const preceding = text.slice(lastIndex, match.index).replace(/[ \t]+$/, '')
      if (preceding) parts.push(preceding)
    }

    const key = `${keyPrefix}-${match.index}`
    if (sources.length > 0) {
      const targetIndex = matchedIdx >= 0 ? matchedIdx : 0
      const targetTitle = sources[targetIndex]?.title || inner
      parts.push(
        <button
          key={key}
          type="button"
          onClick={() => openSourceDetail(targetIndex, sources)}
          title={`Xem nguồn đối chiếu: ${targetTitle}`}
          className={`${CITATION_PILL_BASE_CLASS} hover:bg-hover hover:border-stroke-strong hover:text-fg transition-colors cursor-pointer`}
        >
          {inner}
        </button>
      )
    } else {
      parts.push(
        <span key={key} className={CITATION_PILL_BASE_CLASS}>
          {inner}
        </span>
      )
    }

    lastIndex = match.index + match[0].length
  }

  if (parts.length === 0) return text
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex))
  }
  return parts
}

function renderCitationsInNode(
  node: ReactNode,
  sources: SourceCitation[],
  openSourceDetail: (index?: number, msgSources?: SourceCitation[]) => void,
  keyPrefix = 'n'
): ReactNode {
  if (typeof node === 'string') {
    return renderCitationsInString(node, sources, openSourceDetail, keyPrefix)
  }
  if (node == null || typeof node === 'number' || typeof node === 'boolean') {
    return node
  }
  if (Array.isArray(node)) {
    return Children.map(node, (child, idx) =>
      renderCitationsInNode(child, sources, openSourceDetail, `${keyPrefix}-${idx}`)
    )
  }
  if (isValidElement<{ children?: ReactNode }>(node)) {
    if (typeof node.type === 'string' && SKIP_CITATION_TAGS.has(node.type)) {
      return node
    }
    if (node.props.children !== undefined) {
      return cloneElement(
        node,
        undefined,
        renderCitationsInNode(node.props.children, sources, openSourceDetail, `${keyPrefix}-c`)
      )
    }
  }
  return node
}

export function AssistantMessage({ message, isStreaming = false }: AssistantMessageProps) {
  const { openSourceDetail } = useChat()
  const hasContent = Boolean(message.content.trim())

  const sortedSources = useMemo(
    () =>
      message.sources && message.sources.length > 0
        ? [...message.sources].sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
        : [],
    [message.sources]
  )

  const markdownComponents: Components = useMemo(
    () => ({
      table: ({ children }) => (
        <div className="markdown-table-wrap">
          <table>{children}</table>
        </div>
      ),
      a: ({ href, title, children }) => (
        <a href={href} title={title} target="_blank" rel="noopener noreferrer">
          {children}
        </a>
      ),
      p: ({ children }) => <p>{renderCitationsInNode(children, sortedSources, openSourceDetail, 'p')}</p>,
      li: ({ className, children }) => (
        <li className={className}>{renderCitationsInNode(children, sortedSources, openSourceDetail, 'li')}</li>
      ),
      td: ({ style, children }) => (
        <td style={style}>{renderCitationsInNode(children, sortedSources, openSourceDetail, 'td')}</td>
      ),
      blockquote: ({ children }) => (
        <blockquote>{renderCitationsInNode(children, sortedSources, openSourceDetail, 'bq')}</blockquote>
      ),
    }),
    [openSourceDetail, sortedSources]
  )

  if (!hasContent) return null

  return (
    <article aria-label="Phản hồi của ChatHSU" className="flex flex-col items-start w-full space-y-2.5 select-text">
      <div className="markdown-body w-full">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
          {message.content}
        </ReactMarkdown>
      </div>

      {!isStreaming && (
        <div className="pt-1">
          <MessageActions content={message.content} />
        </div>
      )}
    </article>
  )
}



import { useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  SidebarRightIcon,
  BookIcon,
  DownloadIcon,
  EyeIcon,
  DocumentIcon,
  ExternalLinkIcon,
} from '@/components/icons'
import { useChat } from '@/context/ChatContext'
import { downloadDocument } from '@/services/documentService'
import type { SourceCitation } from '@/types'

interface DocumentSourceGroup {
  key: string
  title: string
  docType?: string
  chunks: { source: SourceCitation; index: number }[]
}

function cleanExcerptText(text?: string): string {
  if (!text) return ''
  return text.replace(/^\[[^\n\]]+\]\s*\n?/, '').trim()
}

function makeCompactPreview(text?: string, maxLen = 115): string {
  const cleaned = cleanExcerptText(text).replace(/\s+/g, ' ').trim()
  if (!cleaned) return ''
  return cleaned.length > maxLen ? `${cleaned.slice(0, maxLen).trimEnd()}…` : cleaned
}

function extractKhoanRange(text?: string): string | undefined {
  const body = cleanExcerptText(text)
  if (!body) return undefined

  const nums: number[] = []
  const lineNumRe = /^\s*(\d{1,2})\.\s/gm
  let match: RegExpExecArray | null
  while ((match = lineNumRe.exec(body)) !== null) {
    const n = Number(match[1])
    if (n > 0 && n <= 50 && (nums.length === 0 || n > nums[nums.length - 1])) {
      nums.push(n)
    }
  }

  if (nums.length === 1) return `Khoản ${nums[0]}`
  if (nums.length > 1) return `Khoản ${nums[0]}–${nums[nums.length - 1]}`

  const explicitMatch = body.match(/^Khoản\s+(\d{1,2})\b/im)
  return explicitMatch ? `Khoản ${explicitMatch[1]}` : undefined
}

function groupSourcesByDocument(sources: SourceCitation[]): DocumentSourceGroup[] {
  const groups: DocumentSourceGroup[] = []
  const byKey = new Map<string, DocumentSourceGroup>()

  sources.forEach((source, index) => {
    const key = String(source.documentId ?? source.title)
    let group = byKey.get(key)
    if (!group) {
      group = {
        key,
        title: source.title,
        docType: source.docType || source.fileType,
        chunks: [],
      }
      byKey.set(key, group)
      groups.push(group)
    } else if (!group.docType && (source.docType || source.fileType)) {
      group.docType = source.docType || source.fileType
    }
    group.chunks.push({ source, index })
  })

  return groups
}

export function RightSidebar() {
  const {
    rightSidebarTab,
    setRightSidebarTab,
    toggleRightSidebar,
    sources,
    selectedSourceIndex,
    setSelectedSourceIndex,
    isAdmin,
  } = useChat()

  const [downloadingDoc, setDownloadingDoc] = useState(false)
  const [downloadError, setDownloadError] = useState<string | null>(null)

  const activeIndex = sources[selectedSourceIndex] ? selectedSourceIndex : 0
  const selectedSource = sources[activeIndex]
  const groupedSources = useMemo(() => groupSourcesByDocument(sources), [sources])
  const selectedGroup = useMemo(
    () =>
      selectedSource
        ? groupedSources.find((g) => g.key === String(selectedSource.documentId ?? selectedSource.title))
        : undefined,
    [groupedSources, selectedSource]
  )

  const handleSelectSource = (index: number) => {
    setDownloadError(null)
    setSelectedSourceIndex(index)
    setRightSidebarTab('detail')
  }

  return (
    <aside className="w-[340px] h-full flex flex-col justify-between bg-sidebar text-fg z-20 flex-shrink-0 border-l border-stroke select-none">
      {/* Header Row 1: Cao chuẩn h-14 (56px) - Trùng baseline với TopHeader */}
      <div className="h-14 flex items-center justify-between pl-4 pr-2.5 border-b border-stroke flex-shrink-0">
        <span className="text-[14px] font-semibold text-fg tracking-tight">
          Tài liệu tham chiếu
        </span>
        <button
          aria-label="Đóng thanh tài liệu"
          className="p-1.5 text-fg-secondary hover:text-fg rounded-lg hover:bg-hover transition-colors"
          type="button"
          onClick={toggleRightSidebar}
        >
          <SidebarRightIcon className="w-5 h-5" />
        </button>
      </div>

      {/* Header Row 2: Tab switcher */}
      <div className="p-3 border-b border-stroke flex-shrink-0">
        <div className="flex bg-surface p-1 rounded-xl border border-stroke gap-1 text-[13px]">
          <button
            className={`flex-1 py-1.5 px-2 rounded-lg font-medium flex items-center justify-center gap-1.5 transition-colors ${
              rightSidebarTab === 'sources'
                ? 'bg-elevated text-fg shadow-xs'
                : 'text-muted hover:text-fg'
            }`}
            type="button"
            onClick={() => setRightSidebarTab('sources')}
          >
            <BookIcon className={`w-3.5 h-3.5 ${rightSidebarTab === 'sources' ? 'text-fg' : ''}`} />
            <span>Nguồn trích</span>
            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-panel text-fg-secondary ml-0.5">
              {groupedSources.length}
            </span>
          </button>
          <button
            className={`flex-1 py-1.5 px-2 rounded-lg font-medium flex items-center justify-center gap-1.5 transition-colors ${
              rightSidebarTab === 'detail'
                ? 'bg-elevated text-fg shadow-xs'
                : 'text-muted hover:text-fg'
            }`}
            type="button"
            onClick={() => setRightSidebarTab('detail')}
          >
            <EyeIcon className={`w-3.5 h-3.5 ${rightSidebarTab === 'detail' ? 'text-fg' : ''}`} />
            <span>Xem chi tiết</span>
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 flex flex-col min-h-0 overflow-y-auto no-scrollbar p-3.5 space-y-4">
        {rightSidebarTab === 'sources' && (
          groupedSources.length === 0 ? (
            <div className="flex-1 flex items-center justify-center text-center text-xs text-muted py-12 px-4">
              Chưa có tài liệu tham chiếu.
            </div>
          ) : (
            <div className="space-y-3">
              {groupedSources.map((group) => (
                <div
                  key={group.key}
                  className="rounded-xl bg-elevated border border-stroke overflow-hidden"
                >
                  {/* Document Group Header */}
                  <div className="p-2.5 bg-surface/60 flex items-start gap-2.5">
                    <div className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 text-fg-secondary bg-surface border border-stroke mt-0.5">
                      <DocumentIcon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0 flex-1 space-y-1">
                      <h4 className="text-[13px] font-semibold text-fg leading-snug line-clamp-2">
                        {group.title}
                      </h4>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {group.docType && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-panel text-fg-secondary border border-stroke font-medium">
                            {group.docType}
                          </span>
                        )}
                        {group.chunks.length > 1 && (
                          <span className="text-[10.5px] text-muted font-mono">
                            {group.chunks.length} đoạn
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Grouped Excerpt Rows */}
                  <div className="divide-y divide-stroke/70 border-t border-stroke">
                    {(() => {
                      const baseCounts = new Map<string, number>()
                      group.chunks.forEach(({ source }) => {
                        const base = source.dieu || source.chuong || ''
                        if (base) baseCounts.set(base, (baseCounts.get(base) ?? 0) + 1)
                      })

                      return group.chunks.map((chunk, chunkIdx) => {
                        const isSelected = chunk.index === activeIndex
                        const baseLabel = chunk.source.dieu || chunk.source.chuong || ''
                        const rawText = chunk.source.text
                        const khoanRange = extractKhoanRange(rawText)
                        const isDuplicateBase = baseLabel ? (baseCounts.get(baseLabel) ?? 0) > 1 : false

                        const excerptLabel =
                          baseLabel && khoanRange
                            ? `${baseLabel} · ${khoanRange}`
                            : baseLabel && isDuplicateBase
                              ? `${baseLabel} (Đoạn ${chunkIdx + 1})`
                              : baseLabel || khoanRange || `Đoạn trích ${chunkIdx + 1}`

                        const preview =
                          makeCompactPreview(rawText) ||
                          chunk.source.description ||
                          'Xem nội dung đối chiếu'

                        return (
                          <button
                            key={chunk.source.id}
                            type="button"
                            onClick={() => handleSelectSource(chunk.index)}
                            className={`block w-full text-left p-2.5 transition-colors cursor-pointer ${
                              isSelected ? 'bg-panel/80' : 'hover:bg-hover'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[12px] font-medium text-fg truncate">
                                {chunk.source.trang ? `${chunk.source.trang} · ${excerptLabel}` : excerptLabel}
                              </span>
                              {chunk.source.score !== undefined && (
                                <span className="text-[10px] px-1.5 py-0.5 rounded bg-panel text-fg-secondary font-mono flex-shrink-0">
                                  {(chunk.source.score * 100).toFixed(0)}%
                                </span>
                              )}
                            </div>
                            <p className="text-[11px] text-muted mt-1 line-clamp-2 max-h-[36px] overflow-hidden leading-relaxed">
                              {preview}
                            </p>
                          </button>
                        )
                      })
                    })()}
                  </div>
                </div>
              ))}
            </div>
          )
        )}

        {rightSidebarTab === 'detail' && selectedSource && (
          <div className="space-y-4 text-left select-text">
            <div className="rounded-xl bg-elevated border border-stroke overflow-hidden shadow-xs flex flex-col">
              <div className="p-3 bg-surface border-b border-stroke space-y-2.5">
                <div className="flex items-start gap-2.5 min-w-0">
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 text-fg-secondary bg-panel border border-stroke mt-0.5">
                    <DocumentIcon className="w-4 h-4" />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-start justify-between gap-2">
                      <h4 className="text-[13px] font-semibold text-fg leading-snug line-clamp-2">
                        {selectedSource.title}
                      </h4>
                      {(selectedSource.docType || selectedSource.fileType) && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-panel text-fg-secondary border border-stroke font-medium flex-shrink-0">
                          {selectedSource.docType || selectedSource.fileType}
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-muted leading-snug">
                      {[
                        selectedSource.trang,
                        selectedSource.chuong,
                        selectedSource.dieu,
                        extractKhoanRange(selectedSource.text),
                        selectedSource.doan && `Đoạn ${selectedSource.doan}`,
                      ]
                        .filter(Boolean)
                        .join(' · ') ||
                        selectedSource.description ||
                        'Tài liệu trường Đại học Hoa Sen'}
                    </p>
                  </div>
                </div>

                {/* Quick Switcher for sibling excerpts in the same document */}
                {selectedGroup && selectedGroup.chunks.length > 1 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {(() => {
                      const shortDieus = selectedGroup.chunks.map(
                        (c) => c.source.dieu?.match(/^(Điều\s+\d+[a-z]?)/i)?.[1] || ''
                      )
                      const shortDieuCounts = new Map<string, number>()
                      shortDieus.forEach((d) => {
                        if (d) shortDieuCounts.set(d, (shortDieuCounts.get(d) ?? 0) + 1)
                      })

                      return selectedGroup.chunks.map((chunk, idx) => {
                        const isActive = chunk.index === activeIndex
                        const shortDieu = shortDieus[idx]
                        const khoanRange = extractKhoanRange(chunk.source.text)
                        const isDupDieu = shortDieu ? (shortDieuCounts.get(shortDieu) ?? 0) > 1 : false
                        const trangLabel = chunk.source.trang
                        const pillLabel =
                          !isDupDieu && shortDieu
                            ? shortDieu
                            : [khoanRange, trangLabel].filter(Boolean).join(' · ') || `Đoạn ${idx + 1}`

                        return (
                          <button
                            key={chunk.source.id}
                            type="button"
                            title={
                              [trangLabel, chunk.source.dieu, khoanRange].filter(Boolean).join(' · ') ||
                              `Đoạn trích ${idx + 1}`
                            }
                            onClick={() => handleSelectSource(chunk.index)}
                            className={`px-2 py-0.5 rounded-md text-[11px] border transition-colors cursor-pointer ${
                              isActive
                                ? 'bg-btn-primary-bg text-btn-primary-fg border-transparent font-medium'
                                : 'bg-elevated text-muted hover:text-fg border-stroke hover:border-stroke-strong'
                            }`}
                          >
                            {pillLabel}
                          </button>
                        )
                      })
                    })()}
                  </div>
                )}
              </div>

              {/* Excerpt Body */}
              <div className="p-3.5 bg-elevated space-y-2.5">
                <div className="border-b border-stroke pb-2 flex items-center justify-between gap-2">
                  <h5 className="text-[12px] font-semibold text-fg tracking-tight">
                    Đoạn văn bản trích dẫn đối chiếu
                  </h5>
                  {selectedSource.score !== undefined && (
                    <span className="text-[10.5px] font-mono text-muted">
                      {(selectedSource.score * 100).toFixed(1)}%
                    </span>
                  )}
                </div>
                <div className="markdown-body markdown-body--compact bg-surface p-3 rounded-lg border border-stroke">
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm]}
                    components={{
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
                    }}
                  >
                    {cleanExcerptText(selectedSource.text) ||
                      'Không có nội dung xem trước.'}
                  </ReactMarkdown>
                </div>
              </div>

              {/* Footer */}
              <div className="p-2.5 bg-surface border-t border-stroke space-y-1.5 text-[11px] text-muted">
                {downloadError && (
                  <p role="alert" className="text-red-500 leading-snug">
                    {downloadError}
                  </p>
                )}
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                    Đã xác thực bởi HSU RAG
                  </span>
                  <div className="flex items-center gap-3">
                    {isAdmin &&
                      selectedSource.documentId !== undefined &&
                      Number.isFinite(Number(selectedSource.documentId)) && (
                        <button
                          type="button"
                          disabled={downloadingDoc}
                          onClick={async () => {
                            const docId = Number(selectedSource.documentId)
                            setDownloadingDoc(true)
                            setDownloadError(null)
                            try {
                              await downloadDocument(docId, selectedSource.title)
                            } catch (err) {
                              setDownloadError(
                                err instanceof Error ? err.message : 'Không thể tải tệp gốc.'
                              )
                            } finally {
                              setDownloadingDoc(false)
                            }
                          }}
                          className="text-fg hover:underline disabled:opacity-50 flex items-center gap-1 font-medium cursor-pointer"
                        >
                          <DownloadIcon className="w-3 h-3" />
                          <span>{downloadingDoc ? 'Đang tải…' : 'Tải tệp gốc'}</span>
                        </button>
                      )}
                    <button
                      type="button"
                      className="text-fg hover:underline flex items-center gap-1 font-medium cursor-pointer"
                      onClick={() => setRightSidebarTab('sources')}
                    >
                      <span>Xem nguồn khác</span>
                      <ExternalLinkIcon className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {rightSidebarTab === 'detail' && !selectedSource && (
          <div className="flex-1 flex items-center justify-center text-center text-xs text-muted py-12 px-4">
            Chưa có tài liệu tham chiếu.
          </div>
        )}
      </div>

      {/* Bottom bar */}
      <div className="p-3 border-t border-stroke flex items-center justify-between text-xs text-muted bg-sidebar">
        <span className="truncate text-[11px]">
          {groupedSources.length > 0
            ? `${groupedSources.length} tài liệu · ${sources.length} đoạn trích`
            : '0 tài liệu tham chiếu'}
        </span>
      </div>
    </aside>
  )
}
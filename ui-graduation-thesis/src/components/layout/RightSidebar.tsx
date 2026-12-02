import { SidebarRightIcon, BookIcon, EyeIcon, DocumentIcon, ExternalLinkIcon } from '@/components/icons'
import { useChat } from '@/context/ChatContext'

export function RightSidebar() {
  const {
    rightSidebarTab,
    setRightSidebarTab,
    toggleRightSidebar,
    sources,
    selectedSourceIndex,
    setSelectedSourceIndex,
  } = useChat()

  const selectedSource = sources[selectedSourceIndex] || sources[0]

  const handleSelectSource = (index: number) => {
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
              {sources.length}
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
          <div className="space-y-2">
            {sources.map((source, idx) => (
              <div
                key={source.id}
                className="p-2.5 rounded-xl bg-elevated hover:bg-hover border border-stroke transition-all cursor-pointer group"
                onClick={() => handleSelectSource(idx)}
              >
                <div className="flex items-start gap-2.5">
                  <div className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 text-fg-secondary bg-surface border border-stroke">
                    <DocumentIcon className="w-4 h-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-1">
                      <h4 className="text-[13px] font-medium text-fg truncate transition-colors">
                        {source.title}
                      </h4>
                      {source.score !== undefined && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-panel text-fg-secondary font-mono flex-shrink-0">
                          {(source.score * 100).toFixed(0)}%
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-muted mt-0.5 line-clamp-2">
                      {source.text || source.description || 'Xem nội dung đối chiếu'}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {rightSidebarTab === 'detail' && selectedSource && (
          <div className="space-y-4 text-left select-text">
            <div className="rounded-xl bg-elevated border border-stroke overflow-hidden shadow-xs flex flex-col">
              <div className="p-3 bg-surface border-b border-stroke flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 text-fg-secondary bg-panel border border-stroke">
                    <DocumentIcon className="w-4 h-4" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <h4 className="text-[13px] font-semibold text-fg truncate">
                        {selectedSource.title}
                      </h4>
                      <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-panel text-fg-secondary border border-stroke font-semibold flex-shrink-0">
                        {selectedSource.fileType || 'PDF'}
                      </span>
                    </div>
                    <p className="text-[11px] text-muted truncate">
                      {selectedSource.description || 'Tài liệu trường Đại học Hoa Sen'}
                    </p>
                  </div>
                </div>
              </div>

              {/* Excerpt Body */}
              <div className="p-3.5 bg-elevated space-y-3 font-sans text-xs leading-relaxed text-fg-secondary">
                <div className="border-b border-stroke pb-2">
                  <h5 className="text-[12px] font-semibold text-fg tracking-tight">
                    Đoạn văn bản trích dẫn đối chiếu
                  </h5>
                </div>
                <p className="text-fg-secondary bg-surface p-2.5 rounded-lg border border-stroke leading-relaxed">
                  {selectedSource.text || selectedSource.previewText || 'Không có nội dung xem trước.'}
                </p>
              </div>

              {/* Footer */}
              <div className="p-2.5 bg-surface border-t border-stroke flex items-center justify-between text-[11px] text-muted">
                <span className="flex items-center gap-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                  Đã xác thực bởi HSU RAG
                </span>
                <button
                  type="button"
                  className="text-fg hover:underline flex items-center gap-1 font-medium"
                  onClick={() => setRightSidebarTab('sources')}
                >
                  <span>Xem nguồn khác</span>
                  <ExternalLinkIcon className="w-3 h-3" />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Bottom bar */}
      <div className="p-3 border-t border-stroke flex items-center justify-between text-xs text-muted bg-sidebar">
        <span className="truncate text-[11px]">
          {sources.length}&nbsp;tài liệu liên kết chat
        </span>
      </div>
    </aside>
  )
}
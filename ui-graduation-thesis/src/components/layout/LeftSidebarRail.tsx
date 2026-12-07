import { SidebarLeftIcon, PencilIcon, ChatBubbleIcon } from '@/components/icons'
import { UserAvatar } from '@/components/sidebar/UserAvatar'
import { useChat } from '@/context/ChatContext'

export function LeftSidebarRail() {
  const { toggleLeftSidebar, startNewChat, user, isAdmin, activeView, setActiveView, activeId } = useChat()

  return (
    <aside className="w-[52px] h-full flex flex-col justify-between items-center z-20 flex-shrink-0 bg-sidebar text-fg select-none border-r border-stroke">
      {/* Top Group */}
      <div className="flex flex-col items-center w-full">
        {/* Hàng 1: Nút mở thanh bên (h-14, Tâm Y = 28px) */}
        <div className="h-14 w-full flex items-center justify-center flex-shrink-0">
          <button
            aria-label="Mở thanh bên trái"
            className="w-9 h-9 flex items-center justify-center text-fg-secondary hover:text-fg rounded-lg hover:bg-hover transition-colors"
            type="button"
            onClick={toggleLeftSidebar}
          >
            <SidebarLeftIcon className="w-5 h-5" />
          </button>
        </div>

        {/* Action icons: Container px-2 (8px), pt-1.5 (6px) */}
        <div className="flex flex-col items-center space-y-1 w-full px-2 pt-1.5">
          {/* Hàng 2: Đoạn chat mới - Nút w-9 (36px), Icon cách lề đúng 16px (Tâm X = 26px) */}
          <button
            aria-label="Đoạn chat mới"
            className={`w-9 h-9 flex items-center justify-center rounded-lg transition-colors ${
              activeView === 'chat' && !activeId
                ? 'text-fg bg-panel'
                : 'text-muted hover:text-fg hover:bg-hover'
            }`}
            type="button"
            onClick={startNewChat}
          >
            <PencilIcon className="w-5 h-5" />
          </button>

          {/* Hàng 3: Tải tài liệu & OCR */}
          {isAdmin && (
            <button
              aria-label="Tải tài liệu & OCR"
              title="Tải tài liệu & OCR"
              className={`w-9 h-9 flex items-center justify-center rounded-lg transition-colors ${
                activeView === 'ocr'
                  ? 'text-fg bg-panel'
                  : 'text-muted hover:text-fg hover:bg-hover'
              }`}
              type="button"
              onClick={() => setActiveView('ocr')}
            >
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
            </button>
          )}

          {/* Hàng 4: Quản lý tài khoản */}
          {isAdmin && (
            <button
              aria-label="Quản lý tài khoản"
              title="Quản lý tài khoản"
              className={`w-9 h-9 flex items-center justify-center rounded-lg transition-colors ${
                activeView === 'accounts'
                  ? 'text-fg bg-panel'
                  : 'text-muted hover:text-fg hover:bg-hover'
              }`}
              type="button"
              onClick={() => setActiveView('accounts')}
            >
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" />
              </svg>
            </button>
          )}

          {/* Hàng 4: Lịch sử chat */}
          <button
            aria-label="Lịch sử chat"
            className="w-9 h-9 flex items-center justify-center text-muted hover:text-fg rounded-lg hover:bg-hover transition-colors"
            type="button"
            onClick={toggleLeftSidebar}
          >
            <ChatBubbleIcon className="w-5 h-5" />
          </button>
        </div>
      </div>

      {/* Đáy: Avatar căn giữa cột 52px (Cách lề đúng 10px, Tâm X = 26px) */}
      <div className="h-14 w-full flex items-center justify-center border-t border-stroke flex-shrink-0">
        <button
          aria-label="Hồ sơ người dùng"
          title="Mở hồ sơ & đăng xuất"
          type="button"
          onClick={toggleLeftSidebar}
          className="cursor-pointer rounded-full focus:outline-none"
        >
          <UserAvatar initials={user.initials} color={user.avatarColor} />
        </button>
      </div>
    </aside>
  )
}
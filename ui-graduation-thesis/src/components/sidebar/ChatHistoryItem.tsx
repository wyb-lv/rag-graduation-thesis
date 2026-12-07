import { useId, useRef, useState, type ToggleEvent } from 'react'
import { MoreDotsIcon, TrashIcon } from '@/components/icons'

interface ChatHistoryItemProps {
  title: string
  isActive: boolean
  onClick: () => void
  onDelete: () => Promise<void>
}

export function ChatHistoryItem({ title, isActive, onClick, onDelete }: ChatHistoryItemProps) {
  const rawId = useId()
  const popoverId = `conv-menu-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`
  const triggerRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)

  const handleToggle = (e: ToggleEvent<HTMLDivElement>) => {
    const open = (e.nativeEvent as globalThis.ToggleEvent).newState === 'open'
    setIsOpen(open)
    if (!open || CSS.supports('position-area: inline-end')) return

    const trigger = triggerRef.current
    const popover = popoverRef.current
    if (!trigger || !popover) return

    const rect = trigger.getBoundingClientRect()
    const menuWidth = popover.offsetWidth || 112
    const menuHeight = popover.offsetHeight || 42
    const rightSpace = window.innerWidth - rect.right
    const left =
      rightSpace >= menuWidth + 12
        ? rect.right + 6
        : Math.max(8, rect.left - menuWidth - 6)
    const top = Math.min(Math.max(8, rect.top), Math.max(8, window.innerHeight - menuHeight - 8))
    popover.style.left = `${left}px`
    popover.style.top = `${top}px`
  }

  const handleDelete = async () => {
    setIsDeleting(true)
    try {
      await onDelete()
      if (popoverRef.current?.isConnected && popoverRef.current.matches(':popover-open')) {
        popoverRef.current.hidePopover()
      }
    } catch (err) {
      console.error('[ChatHSU] Xoá cuộc hội thoại thất bại:', err)
      window.alert(err instanceof Error ? err.message : 'Không xoá được cuộc hội thoại')
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <div
      className={`group flex items-center rounded-xl transition-colors ${
        isActive || isOpen ? 'bg-panel text-fg' : 'text-fg-secondary hover:bg-hover hover:text-fg'
      }`}
    >
      <button
        className={`flex-1 min-w-0 truncate text-left pl-3 pr-1 py-2 ${isActive ? 'font-medium' : 'font-normal'}`}
        type="button"
        onClick={onClick}
      >
        {title}
      </button>

      <button
        ref={triggerRef}
        type="button"
        popoverTarget={popoverId}
        aria-label={`Tuỳ chọn cho ${title}`}
        aria-expanded={isOpen}
        className={`mr-1 w-7 h-7 flex items-center justify-center rounded-lg flex-shrink-0 transition-colors ${
          isOpen ? 'bg-hover text-fg' : 'text-muted hover:text-fg hover:bg-hover'
        }`}
      >
        <MoreDotsIcon className="w-4 h-4" />
      </button>

      <div
        ref={popoverRef}
        id={popoverId}
        popover="auto"
        className="conv-action-popover"
        onToggle={handleToggle}
      >
        <button
          type="button"
          disabled={isDeleting}
          className="conv-action-item conv-action-item--danger"
          onClick={handleDelete}
        >
          <TrashIcon className="w-4 h-4 flex-shrink-0" />
          <span>{isDeleting ? 'Đang xoá...' : 'Xoá'}</span>
        </button>
      </div>
    </div>
  )
}
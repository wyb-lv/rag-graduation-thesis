interface ChatHistoryItemProps {
  title: string
  isActive: boolean
  onClick: () => void
}

export function ChatHistoryItem({ title, isActive, onClick }: ChatHistoryItemProps) {
  return (
    <button
      className={`w-full flex items-center px-3 py-2 rounded-xl text-left truncate transition-colors ${
        isActive ? 'bg-panel text-fg font-medium' : 'text-fg-secondary font-normal hover:bg-hover hover:text-fg'
      }`}
      type="button"
      onClick={onClick}
    >
      {title}
    </button>
  )
}
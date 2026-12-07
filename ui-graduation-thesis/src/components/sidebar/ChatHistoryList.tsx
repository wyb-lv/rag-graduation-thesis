import type { Conversation } from '@/types'
import { ChatHistoryItem } from './ChatHistoryItem'

interface ChatHistoryListProps {
  conversations: Conversation[]
  activeId: string | null
  onSelect: (id: string) => void
  onDelete: (id: string) => Promise<void>
}

export function ChatHistoryList({ conversations, activeId, onSelect, onDelete }: ChatHistoryListProps) {
  return (
    <div className="mb-2">
      <div className="px-2.5 py-1 text-xs text-muted font-medium">Đoạn chat</div>
      <div className="space-y-0.5 text-[14px]">
        {conversations.map(conv => (
          <ChatHistoryItem
            key={conv.id}
            title={conv.title}
            isActive={conv.id === activeId}
            onClick={() => onSelect(conv.id)}
            onDelete={() => onDelete(conv.id)}
          />
        ))}
      </div>
    </div>
  )
}

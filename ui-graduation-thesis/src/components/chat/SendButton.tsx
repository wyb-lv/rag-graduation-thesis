import { SendArrowIcon } from '@/components/icons'

interface SendButtonProps {
  onClick: () => void
  disabled?: boolean
}

export function SendButton({ onClick, disabled }: SendButtonProps) {
  return (
    <button
      aria-label="Gửi tin nhắn"
      className="w-[34px] h-[34px] bg-btn-primary-bg hover:bg-btn-primary-hover text-btn-primary-fg rounded-full flex items-center justify-center transition-colors ml-0.5 disabled:opacity-40 disabled:cursor-not-allowed"
      type="button"
      onClick={onClick}
      disabled={disabled}
    >
      <SendArrowIcon className="w-4 h-4" />
    </button>
  )
}

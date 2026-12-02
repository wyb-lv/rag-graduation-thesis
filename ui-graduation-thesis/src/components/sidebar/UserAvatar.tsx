interface UserAvatarProps {
  initials: string
  color: string
  size?: 'sm' | 'md'
}

export function UserAvatar({ initials, color, size = 'md' }: UserAvatarProps) {
  void color
  const sizeClasses = size === 'sm' ? 'w-8 h-8 text-xs' : 'w-8 h-8 text-xs'
  return (
    <div
      className={`${sizeClasses} rounded-full flex items-center justify-center font-semibold tracking-tight bg-panel text-fg border border-stroke-strong flex-shrink-0`}
    >
      {initials}
    </div>
  )
}

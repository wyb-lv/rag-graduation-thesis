import { ThemeToggle } from '@/components/ui/Primitives'

export function TopHeader() {
  return (
    <header className="h-14 flex items-center justify-end px-5 gap-3 flex-shrink-0 z-10 border-b border-stroke/60 bg-canvas">
      <ThemeToggle />
    </header>
  )
}

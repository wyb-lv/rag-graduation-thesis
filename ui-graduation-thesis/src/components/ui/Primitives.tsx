import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { CloseIcon, MoonIcon, SunIcon } from '@/components/icons'

function getResolvedTheme(): 'light' | 'dark' {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')
  if (meta?.content === 'light' || meta?.content === 'dark') {
    return meta.content
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => getResolvedTheme())

  useEffect(() => {
    const sync = () => setTheme(getResolvedTheme())
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    media.addEventListener('change', sync)
    window.addEventListener('storage', sync)
    window.addEventListener('theme:change', sync)
    return () => {
      media.removeEventListener('change', sync)
      window.removeEventListener('storage', sync)
      window.removeEventListener('theme:change', sync)
    }
  }, [])

  const toggleTheme = () => {
    const next: 'light' | 'dark' = theme === 'dark' ? 'light' : 'dark'
    const system: 'light' | 'dark' = window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'dark'
      : 'light'
    const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')

    try {
      if (next === system) {
        localStorage.removeItem('color-scheme')
      } else {
        localStorage.setItem('color-scheme', next)
      }
    } catch {
      // Bỏ qua nếu trình duyệt chặn localStorage
    }

    if (meta) {
      meta.content = next === system ? 'light dark' : next
    }
    setTheme(next)
    window.dispatchEvent(new Event('theme:change'))
  }

  const isDark = theme === 'dark'

  return (
    <button
      type="button"
      role="switch"
      aria-checked={isDark}
      aria-label="Chế độ giao diện tối"
      title={isDark ? 'Đang dùng giao diện tối — bấm để chuyển sang sáng' : 'Đang dùng giao diện sáng — bấm để chuyển sang tối'}
      onClick={toggleTheme}
      className="theme-switch"
    >
      <SunIcon className="w-3.5 h-3.5" />
      <MoonIcon className="w-3.5 h-3.5" />
      <span className="theme-switch-thumb" aria-hidden="true">
        {isDark ? <MoonIcon className="w-3.5 h-3.5" /> : <SunIcon className="w-3.5 h-3.5" />}
      </span>
    </button>
  )
}

interface ModalDialogProps {
  title: string
  size?: 'sm' | 'md' | 'preview'
  pending?: boolean
  onClose: () => void
  headerActions?: ReactNode
  children: ReactNode
}

export function ModalDialog({
  title,
  size = 'md',
  pending = false,
  onClose,
  headerActions,
  children,
}: ModalDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const onCloseRef = useRef(onClose)
  const pendingRef = useRef(pending)

  useEffect(() => {
    onCloseRef.current = onClose
    pendingRef.current = pending
  }, [onClose, pending])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    const handleClose = () => {
      // Bỏ qua sự kiện 'close' bất đồng bộ tồn dư từ dialog.close() trong cleanup của React StrictMode
      if (dialog.open) return
      dialog.returnValue = ''
      onCloseRef.current()
    }
    const handleCancel = (e: Event) => {
      if (pendingRef.current) e.preventDefault()
    }

    dialog.addEventListener('close', handleClose)
    dialog.addEventListener('cancel', handleCancel)
    if (!dialog.open) dialog.showModal()

    let removeLightDismiss: (() => void) | undefined
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      const isOutside = (e: PointerEvent) => {
        const rect = dialog.getBoundingClientRect()
        return (
          e.clientX < rect.left ||
          e.clientX > rect.right ||
          e.clientY < rect.top ||
          e.clientY > rect.bottom
        )
      }
      let downOutside = false
      const onDown = (e: PointerEvent) => {
        downOutside = isOutside(e)
      }
      const onUp = (e: PointerEvent) => {
        if (downOutside && isOutside(e) && !pendingRef.current) {
          dialog.close()
        }
        downOutside = false
      }
      dialog.addEventListener('pointerdown', onDown)
      dialog.addEventListener('pointerup', onUp)
      removeLightDismiss = () => {
        dialog.removeEventListener('pointerdown', onDown)
        dialog.removeEventListener('pointerup', onUp)
      }
    }

    return () => {
      dialog.removeEventListener('close', handleClose)
      dialog.removeEventListener('cancel', handleCancel)
      removeLightDismiss?.()
      if (dialog.open) dialog.close()
    }
  }, [])

  const dialogClass =
    size === 'preview' ? 'preview-dialog' : size === 'sm' ? 'auth-dialog' : 'user-dialog'

  return (
    <dialog
      ref={dialogRef}
      className={dialogClass}
      aria-labelledby={titleId}
      {...({ closedby: pending ? 'none' : 'any' } as Record<string, string>)}
    >
      <div className="relative p-6 sm:p-7">
        <div className="flex items-start justify-between gap-4 pr-10">
          <h2 id={titleId} className="text-xl font-semibold tracking-tight text-fg break-words">
            {title}
          </h2>
          {headerActions}
        </div>
        <button
          type="button"
          aria-label="Đóng hộp thoại"
          disabled={pending}
          onClick={() => dialogRef.current?.close()}
          className="button button--icon modal-close"
        >
          <CloseIcon />
        </button>
        <div className="mt-5">{children}</div>
      </div>
    </dialog>
  )
}

interface PaginationBarProps {
  page: number
  totalPages: number
  size: number
  disabled?: boolean
  onPageChange: (page: number) => void
  onSizeChange: (size: number) => void
}

export function PaginationBar({
  page,
  totalPages,
  size,
  disabled = false,
  onPageChange,
  onSizeChange,
}: PaginationBarProps) {
  const pages = Math.max(1, totalPages)
  const sizeId = useId()

  return (
    <div className="management-pagination">
      <div className="flex items-center gap-2.5">
        <label htmlFor={sizeId} className="text-sm text-muted">
          Số dòng mỗi trang
        </label>
        <select
          id={sizeId}
          value={size}
          disabled={disabled}
          onChange={(e) => onSizeChange(Number(e.target.value))}
          className="select-control filter-pill"
        >
          {[10, 20, 50].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </div>

      <span className="text-sm text-muted">
        Trang {page + 1} / {pages}
      </span>

      <div className="flex items-center gap-2">
        <button
          type="button"
          className="button button--secondary !min-h-[36px] !px-3.5 !py-1.5 !text-xs"
          disabled={disabled || page <= 0}
          onClick={() => onPageChange(page - 1)}
        >
          Trang trước
        </button>
        <button
          type="button"
          className="button button--secondary !min-h-[36px] !px-3.5 !py-1.5 !text-xs"
          disabled={disabled || page + 1 >= pages}
          onClick={() => onPageChange(page + 1)}
        >
          Trang sau
        </button>
      </div>
    </div>
  )
}

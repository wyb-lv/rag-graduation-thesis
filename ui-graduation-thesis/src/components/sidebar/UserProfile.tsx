import { useEffect, useState, type FormEvent } from 'react'
import type { User } from '@/types'
import { UserAvatar } from './UserAvatar'
import { useChat } from '@/context/ChatContext'
import { changeMyPassword } from '@/services/authService'
import { getRoleLabel } from '@/services/accountService'
import { ModalDialog } from '@/components/ui/Primitives'
import { KeyIcon } from '@/components/icons'

interface UserProfileProps {
  user: User
}

export function UserProfile({ user }: UserProfileProps) {
  const { logout, userRole, userCohort } = useChat()
  const roleLabel = getRoleLabel(userRole)
  const subtitle =
    userRole === 'STUDENT' && userCohort
      ? `${roleLabel} · Khóa ${userCohort}`
      : roleLabel

  const [pwOpen, setPwOpen] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [pwSaving, setPwSaving] = useState(false)
  const [pwError, setPwError] = useState<string | null>(null)
  const [pwSuccess, setPwSuccess] = useState<string | null>(null)

  useEffect(() => {
    if (!pwSuccess) return
    const timer = window.setTimeout(() => {
      setPwOpen(false)
      setPwSuccess(null)
    }, 1100)
    return () => window.clearTimeout(timer)
  }, [pwSuccess])

  const openPwModal = () => {
    setCurrentPassword('')
    setNewPassword('')
    setConfirmPassword('')
    setPwError(null)
    setPwSuccess(null)
    setPwOpen(true)
  }

  const closePwModal = () => {
    if (pwSaving) return
    setPwOpen(false)
    setPwError(null)
    setPwSuccess(null)
  }

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault()
    if (!currentPassword) {
      setPwError('Vui lòng nhập mật khẩu hiện tại.')
      return
    }
    const trimmedNew = newPassword.trim()
    if (trimmedNew.length < 8 || trimmedNew.length > 72) {
      setPwError('Mật khẩu mới phải từ 8 đến 72 ký tự (không tính khoảng trắng đầu/cuối).')
      return
    }
    if (newPassword === currentPassword) {
      setPwError('Mật khẩu mới phải khác mật khẩu hiện tại.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPwError('Xác nhận mật khẩu mới chưa khớp.')
      return
    }

    setPwSaving(true)
    setPwError(null)
    setPwSuccess(null)
    try {
      await changeMyPassword(currentPassword, newPassword)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPwSuccess('Đã đổi mật khẩu thành công.')
    } catch (err) {
      setPwError(err instanceof Error ? err.message : 'Không thể đổi mật khẩu.')
    } finally {
      setPwSaving(false)
    }
  }

  return (
    <div className="h-14 px-2.5 border-t border-stroke flex items-center justify-between gap-2 flex-shrink-0">
      <div className="flex items-center gap-3 min-w-0">
        <UserAvatar initials={user.initials} color={user.avatarColor} />
        <div className="min-w-0 flex flex-col">
          <span className="text-[14px] text-fg font-medium truncate leading-tight">
            {user.name}
          </span>
          <span className="text-xs text-muted truncate">
            {subtitle}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-1 flex-shrink-0">
        <button
          type="button"
          onClick={openPwModal}
          title="Đổi mật khẩu"
          aria-label="Đổi mật khẩu"
          className="w-8 h-8 rounded-lg flex items-center justify-center text-muted hover:text-fg hover:bg-hover transition-colors flex-shrink-0 cursor-pointer"
        >
          <KeyIcon className="w-4 h-4" />
        </button>

        <button
          type="button"
          onClick={logout}
          title="Đăng xuất"
          aria-label="Đăng xuất"
          className="w-8 h-8 rounded-lg flex items-center justify-center text-muted hover:text-red-500 hover:bg-hover transition-colors flex-shrink-0 cursor-pointer"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
          </svg>
        </button>
      </div>

      {pwOpen && (
        <ModalDialog
          title="Đổi mật khẩu"
          size="sm"
          pending={pwSaving}
          onClose={closePwModal}
        >
          {pwError && (
            <div id="pw-form-error" role="alert" className="notice-banner notice-banner--error mb-4">
              {pwError}
            </div>
          )}
          {pwSuccess && (
            <div role="status" className="notice-banner notice-banner--success mb-4">
              {pwSuccess}
            </div>
          )}

          <form onSubmit={handleChangePassword} noValidate className="space-y-4">
            <div>
              <label htmlFor="pw-current" className="field-label required-label">
                Mật khẩu hiện tại
              </label>
              <input
                id="pw-current"
                type="password"
                autoComplete="current-password"
                disabled={pwSaving}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                aria-invalid={Boolean(pwError && !currentPassword) || undefined}
                aria-describedby={pwError ? 'pw-form-error' : undefined}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="pw-new" className="field-label required-label">
                Mật khẩu mới
              </label>
              <input
                id="pw-new"
                type="password"
                autoComplete="new-password"
                placeholder="Tối thiểu 8 ký tự"
                disabled={pwSaving}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                aria-invalid={
                  Boolean(
                    pwError &&
                      (newPassword.trim().length < 8 ||
                        newPassword.trim().length > 72 ||
                        newPassword === currentPassword)
                  ) || undefined
                }
                aria-describedby={pwError ? 'pw-form-error' : undefined}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="pw-confirm" className="field-label required-label">
                Xác nhận mật khẩu mới
              </label>
              <input
                id="pw-confirm"
                type="password"
                autoComplete="new-password"
                disabled={pwSaving}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                aria-invalid={Boolean(pwError && newPassword !== confirmPassword) || undefined}
                aria-describedby={pwError ? 'pw-form-error' : undefined}
                className="field-input"
              />
            </div>

            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                disabled={pwSaving}
                onClick={closePwModal}
                className="button button--secondary"
              >
                Huỷ
              </button>
              <button
                type="submit"
                disabled={pwSaving}
                className="button button--primary"
              >
                {pwSaving ? 'Đang lưu…' : 'Lưu mật khẩu'}
              </button>
            </div>
          </form>
        </ModalDialog>
      )}
    </div>
  )
}
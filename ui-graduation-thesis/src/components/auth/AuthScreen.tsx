import { useState, type FormEvent } from 'react'
import { useChat } from '@/context/ChatContext'
import { ThemeToggle } from '@/components/ui/Primitives'
import { changePasswordApi, loginApi, type LoginResponse } from '@/services/authService'

export function AuthScreen() {
  const { loginSuccess } = useChat()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [khoa, setKhoa] = useState('')
  const [pending, setPending] = useState<LoginResponse | null>(null)
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  const [loading, setLoading] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setErrorMessage(null)

    if (!username.trim() || !password.trim()) {
      setErrorMessage('Vui lòng điền đầy đủ tên đăng nhập và mật khẩu.')
      return
    }

    setLoading(true)
    try {
      const res = await loginApi(username.trim(), password)
      if (khoa.trim()) localStorage.setItem('khoa', khoa.trim())
      else localStorage.removeItem('khoa')

      if (res.mustChangePassword) {
        setPending(res)
        return
      }
      loginSuccess(res.accessToken, res.username)
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : 'Đã có lỗi xảy ra khi xác thực.')
    } finally {
      setLoading(false)
    }
  }

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault()
    setErrorMessage(null)
    if (!pending) return

    if (newPassword.length < 8 || newPassword.length > 72) {
      setErrorMessage('Mật khẩu mới phải từ 8 đến 72 ký tự.')
      return
    }
    if (newPassword !== confirmPassword) {
      setErrorMessage('Mật khẩu xác nhận không khớp.')
      return
    }
    if (newPassword === password) {
      setErrorMessage('Mật khẩu mới phải khác mật khẩu tạm.')
      return
    }

    setLoading(true)
    try {
      await changePasswordApi(pending.accessToken, password, newPassword)
      if (pending.refreshToken) localStorage.setItem('refreshToken', pending.refreshToken)
      loginSuccess(pending.accessToken, pending.username)
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : 'Đã có lỗi xảy ra khi đổi mật khẩu.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-dvh w-full bg-canvas text-fg flex flex-col justify-center">
      <div className="fixed top-3 right-5 z-20">
        <ThemeToggle />
      </div>

      <section className="account-page" aria-labelledby="auth-title">
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
          Trợ lý AI Đại học Hoa Sen
        </p>
        <h1 id="auth-title" className="mt-2 text-2xl sm:text-3xl font-semibold tracking-tight">
          {pending ? 'Đổi mật khẩu lần đầu' : 'Đăng nhập'}
        </h1>
        <p className="mt-2 text-sm text-muted leading-relaxed">
          {pending
            ? 'Tài khoản đang sử dụng mật khẩu tạm. Vui lòng đặt mật khẩu mới để tiếp tục.'
            : 'Tra cứu quy chế học vụ, trích xuất tài liệu OCR và hỏi đáp thông minh.'}
        </p>

        {errorMessage && (
          <div role="alert" className="notice-banner notice-banner--error mt-5">
            {errorMessage}
          </div>
        )}

        {pending ? (
          <form onSubmit={handleChangePassword} noValidate className="mt-7 flex flex-col gap-5">
            <div>
              <label htmlFor="new-password" className="field-label required-label">
                Mật khẩu mới (8–72 ký tự)
              </label>
              <input
                id="new-password"
                type="password"
                required
                autoFocus
                minLength={8}
                maxLength={72}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="confirm-password" className="field-label required-label">
                Xác nhận mật khẩu mới
              </label>
              <input
                id="confirm-password"
                type="password"
                required
                minLength={8}
                maxLength={72}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="field-input"
              />
            </div>

            <button type="submit" disabled={loading} className="button button--primary w-full mt-1">
              {loading ? 'Đang xử lý…' : 'Đổi mật khẩu và vào hệ thống'}
            </button>

            <div>
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  setPending(null)
                  setNewPassword('')
                  setConfirmPassword('')
                  setErrorMessage(null)
                }}
              >
                Quay lại đăng nhập
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleSubmit} noValidate className="mt-7 flex flex-col gap-5">
            <div>
              <label htmlFor="login-username" className="field-label required-label">
                Tên đăng nhập
              </label>
              <input
                id="login-username"
                type="text"
                required
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="VD: sinhvien_k22"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="login-password" className="field-label required-label">
                Mật khẩu
              </label>
              <input
                id="login-password"
                type="password"
                required
                autoComplete="current-password"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="login-khoa" className="field-label">
                Khóa nhập học (không bắt buộc)
              </label>
              <input
                id="login-khoa"
                type="number"
                min={10}
                max={2100}
                placeholder="VD: 2024 (lọc quy định theo khóa của bạn)"
                value={khoa}
                onChange={(e) => setKhoa(e.target.value)}
                className="field-input"
              />
            </div>

            <button type="submit" disabled={loading} className="button button--primary w-full mt-1">
              {loading ? 'Đang đăng nhập…' : 'Đăng nhập'}
            </button>
          </form>
        )}
      </section>
    </div>
  )
}

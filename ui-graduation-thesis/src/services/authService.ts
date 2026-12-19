import type { UserRoleType } from '@/types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:9090').replace(/\/+$/, '')

export interface LoginResponse {
  accessToken: string
  refreshToken?: string
  username: string
  /** Mật khẩu tạm do admin cấp / đặt lại: phải đổi trước khi dùng hệ thống. */
  mustChangePassword: boolean
}

export async function loginApi(username: string, password: string): Promise<LoginResponse> {
  const res = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (res.ok) {
    const data = await res.json()
    // Chưa đổi mật khẩu tạm thì chưa lưu phiên: AuthScreen lưu refreshToken sau khi đổi xong
    if (data.refreshToken && !data.mustChangePassword) {
      localStorage.setItem('refreshToken', data.refreshToken)
    }
    return {
      accessToken: data.accessToken || data.token,
      refreshToken: data.refreshToken,
      username: data.username || username,
      mustChangePassword: data.mustChangePassword === true,
    }
  }
  const err = await res.json().catch(() => ({}))
  throw new Error(err.message || err.detail || `Đăng nhập không thành công (${res.status})`)
}

/** Tự đổi mật khẩu bằng token vừa nhận (chưa lưu vào localStorage nên không dùng authFetch). Không thu hồi phiên đang đăng nhập. */
export async function changePasswordApi(accessToken: string, currentPassword: string, newPassword: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/accounts/me/change-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify({ currentPassword, newPassword }),
  })
  if (res.ok) return
  if (res.status === 400) throw new Error('Mật khẩu mới không hợp lệ (8–72 ký tự).')
  const err = await res.json().catch(() => ({}))
  throw new Error(err.message || err.detail || `Đổi mật khẩu không thành công (${res.status})`)
}

export interface MyProfile {
  username?: string
  email?: string
  departmentId?: number
  role?: UserRoleType
  cohort?: number
}

/** Lấy hồ sơ tài khoản hiện tại (bao gồm vai trò và khóa từ CSDL). */
export async function fetchMyProfile(): Promise<MyProfile | null> {
  try {
    const res = await authFetch(`${API_BASE_URL}/api/accounts/me`)
    if (!res.ok) return null
    const data = await res.json()
    return {
      username: typeof data.username === 'string' ? data.username : undefined,
      email: typeof data.email === 'string' ? data.email : undefined,
      departmentId: typeof data.departmentId === 'number' ? data.departmentId : undefined,
      role: typeof data.role === 'string' ? (data.role as UserRoleType) : undefined,
      cohort: typeof data.cohort === 'number' ? data.cohort : undefined,
    }
  } catch {
    return null
  }
}

/** Tự đổi mật khẩu khi đã đăng nhập (UC-03), tự làm mới access token nếu hết hạn. */
export async function changeMyPassword(currentPassword: string, newPassword: string): Promise<void> {
  const res = await authFetch(`${API_BASE_URL}/api/accounts/me/change-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ currentPassword, newPassword }),
  })
  if (res.ok) return
  const err = await res.json().catch(() => ({}))
  const msg = err.message || err.detail
  if (res.status === 400) {
    throw new Error(typeof msg === 'string' && msg.trim() ? msg : 'Mật khẩu hiện tại không đúng hoặc mật khẩu mới không hợp lệ (8–72 ký tự).')
  }
  throw new Error(typeof msg === 'string' && msg.trim() ? msg : `Đổi mật khẩu không thành công (${res.status})`)
}

/** Role trong access token. Chỉ để ẩn / hiện giao diện: quyền thật do api-gateway kiểm tra từng request. */
export function getRole(token: string | null): string | undefined {
  try {
    const payload = token?.split('.')[1]
    if (!payload) return undefined
    const role = JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/'))).role
    return typeof role === 'string' ? role : undefined
  } catch {
    return undefined
  }
}

/** Khóa của sinh viên (vd 2024), gửi kèm câu hỏi để chỉ lấy quy định áp dụng cho khóa đó. */
export function getKhoa(): number | undefined {
  const raw = localStorage.getItem('khoa')
  if (!raw) return undefined
  let n = Number(raw)
  if (!Number.isInteger(n)) return undefined
  // Nếu sinh viên nhập 2 chữ số (vd: Khóa 21, 22, 24) -> tự quy đổi thành 2021, 2022, 2024
  if (n >= 10 && n <= 99) {
    n += 2000
  }
  return n >= 1990 && n <= 2100 ? n : undefined
}

// Nhiều request cùng hết hạn thì chỉ refresh một lần (và khóa theo tab bằng Web Locks tránh reuse detection)
let refreshing: Promise<boolean> | null = null
let authEpoch = 0

export function bumpAuthEpoch(): void {
  authEpoch += 1
}

async function runRefreshLocked(failedAccessToken: string, epoch: number): Promise<boolean> {
  const currentAccess = localStorage.getItem('accessToken') ?? ''
  if (currentAccess && currentAccess !== failedAccessToken && epoch === authEpoch) {
    return true
  }
  const refreshToken = localStorage.getItem('refreshToken')
  if (!refreshToken || epoch !== authEpoch) return false
  try {
    const res = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken }),
    })
    if (!res.ok) return false
    const data = await res.json()
    if (epoch !== authEpoch || localStorage.getItem('refreshToken') !== refreshToken) {
      return false
    }
    localStorage.setItem('accessToken', data.accessToken)
    localStorage.setItem('refreshToken', data.refreshToken)
    window.dispatchEvent(new CustomEvent('auth:refreshed', { detail: data.accessToken }))
    return true
  } catch {
    return false
  }
}

function refreshSession(failedAccessToken: string, epoch: number): Promise<boolean> {
  if (!refreshing) {
    const exec = () => runRefreshLocked(failedAccessToken, epoch)
    const promise =
      typeof navigator !== 'undefined' && navigator.locks?.request
        ? navigator.locks.request('hsu-auth-refresh', exec)
        : exec()
    refreshing = promise.finally(() => {
      refreshing = null
    })
  }
  return refreshing
}

/** Thu hồi refresh token & tăng token_version trên server (fire-and-forget để không chặn đăng xuất khi rớt mạng). */
export function logoutApi(refreshToken: string | null): void {
  if (!refreshToken) return
  void fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refreshToken }),
  }).catch(() => {})
}

/** fetch kèm Bearer token; gặp 401 thì refresh một lần rồi gọi lại, vẫn 401 thì báo phiên hết hạn (auth:expired). */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const epoch = authEpoch
  const send = () => {
    const accessToken = localStorage.getItem('accessToken') ?? ''
    return {
      token: accessToken,
      promise: fetch(url, {
        ...init,
        headers: { ...init.headers, Authorization: `Bearer ${accessToken}` },
      }),
    }
  }
  const first = send()
  let res = await first.promise
  if (res.status === 401) {
    if (epoch !== authEpoch || init.signal?.aborted) return res
    if (await refreshSession(first.token, epoch)) {
      if (epoch !== authEpoch || init.signal?.aborted) return res
      res = await send().promise
    }
    if (res.status === 401 && epoch === authEpoch) {
      window.dispatchEvent(new Event('auth:expired'))
    }
  }
  return res
}

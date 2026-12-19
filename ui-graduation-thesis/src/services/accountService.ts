import type { AccountItem, CreateAccountInput, UpdateAccountInput, UserRoleType } from '@/types'
import { authFetch } from '@/services/authService'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:9090').replace(/\/+$/, '')
const NETWORK_ERROR_MSG = 'Không kết nối được tới máy chủ quản lý tài khoản.'

export const ROLES: { value: UserRoleType; label: string }[] = [
  { value: 'STUDENT', label: 'Sinh viên' },
  { value: 'LECTURER', label: 'Giảng viên' },
  { value: 'STAFF', label: 'Nhân viên' },
  { value: 'ADMIN', label: 'Quản trị viên' },
]

export function getRoleLabel(role?: UserRoleType | string): string {
  return ROLES.find((r) => r.value === role)?.label ?? (role || 'Người dùng')
}

function normalizeRole(role: unknown): UserRoleType {
  return ROLES.find((r) => r.value === role)?.value ?? 'STUDENT'
}

interface RawBackendAccount {
  id: number
  username: string
  email: string
  departmentId?: number | null
  departmentName?: string
  position?: string | null
  role?: unknown
  cohort?: number | null
  active?: boolean
  isActive?: boolean
  createdAt?: string
  updatedAt?: string
}

function mapAccount(raw: RawBackendAccount): AccountItem {
  const departmentId = Number(raw.departmentId ?? 1)
  return {
    id: raw.id,
    username: raw.username,
    email: raw.email,
    departmentId,
    departmentName: raw.departmentName || getDeptName(departmentId),
    position: raw.position ?? undefined,
    role: normalizeRole(raw.role),
    cohort: raw.cohort ?? undefined,
    isActive: raw.active ?? raw.isActive ?? true,
    createdAt: raw.createdAt,
    updatedAt: raw.updatedAt,
  }
}

async function readErrorMessage(res: Response, fallback: string): Promise<string> {
  if (res.status === 401) return 'Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.'
  if (res.status === 403) return 'Chỉ quản trị viên (ADMIN) mới có quyền quản lý tài khoản.'
  const body = await res.json().catch(() => ({}))
  const msg = body.message || body.detail || body.error
  return typeof msg === 'string' && msg.trim() ? msg : `${fallback} (${res.status})`
}

async function fetchAccountsRequest(url: string, init: RequestInit | undefined, fallback: string): Promise<Response> {
  let res: Response
  try {
    res = await authFetch(url, init)
  } catch (err) {
    if (err instanceof TypeError) {
      throw new Error(NETWORK_ERROR_MSG)
    }
    throw err
  }
  if (!res.ok) {
    throw new Error(await readErrorMessage(res, fallback))
  }
  return res
}

function getDeptName(id: number): string {
  switch (id) {
    case 1:
      return 'Ban Giám Hiệu'
    case 2:
      return 'Khoa Công Nghệ Thông Tin'
    case 3:
      return 'Phòng Đào Tạo'
    case 4:
      return 'Phòng Công Tác Sinh Viên'
    default:
      return `Phòng ban #${id}`
  }
}

// 1. Lấy toàn bộ danh sách tài khoản qua tất cả các trang (backend giới hạn size <= 100)
export async function fetchAccounts(): Promise<AccountItem[]> {
  const all: AccountItem[] = []
  let page = 0
  while (true) {
    const res = await fetchAccountsRequest(
      `${API_BASE_URL}/api/accounts?page=${page}&size=100`,
      undefined,
      'Không tải được danh sách tài khoản'
    )
    const data = await res.json()
    if (Array.isArray(data)) {
      all.push(...data.map(mapAccount))
      break
    }
    const items = Array.isArray(data?.content) ? data.content : []
    all.push(...items.map(mapAccount))
    if (typeof data?.totalPages !== 'number' || page + 1 >= data.totalPages || items.length === 0) {
      break
    }
    page += 1
  }
  return all
}

// 2. Tạo tài khoản mới
export async function createAccount(input: CreateAccountInput): Promise<AccountItem> {
  const res = await fetchAccountsRequest(
    `${API_BASE_URL}/api/accounts`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: input.username,
        email: input.email,
        departmentId: input.departmentId,
        position: '',
        role: normalizeRole(input.role),
        cohort: input.cohort ?? null,
        tempPassword: input.password || '12345678',
      }),
    },
    'Không tạo được tài khoản'
  )
  return mapAccount(await res.json())
}

// 3. Cập nhật tài khoản
export async function updateAccount(id: number, input: UpdateAccountInput): Promise<AccountItem> {
  const res = await fetchAccountsRequest(
    `${API_BASE_URL}/api/accounts/${id}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: input.email,
        departmentId: input.departmentId,
        position: input.position ?? '',
        role: normalizeRole(input.role),
        cohort: input.cohort ?? null,
      }),
    },
    'Không cập nhật được tài khoản'
  )
  const updated = mapAccount(await res.json())
  if (input.password?.trim()) {
    await fetchAccountsRequest(
      `${API_BASE_URL}/api/accounts/${id}/reset-password`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tempPassword: input.password.trim() }),
      },
      'Không đặt lại được mật khẩu'
    )
  }
  return updated
}

async function setAccountStatus(id: number, active: boolean): Promise<void> {
  await fetchAccountsRequest(
    `${API_BASE_URL}/api/accounts/${id}/status`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ active }),
    },
    active ? 'Không khôi phục được tài khoản' : 'Không vô hiệu hoá được tài khoản'
  )
}

// 4. SOFT DELETE: Vô hiệu hoá tài khoản (active = false, không xóa dòng khỏi CSDL)
export async function softDeleteAccount(id: number): Promise<void> {
  return setAccountStatus(id, false)
}

// 5. RESTORE: Kích hoạt lại tài khoản đã xóa mềm
export async function restoreAccount(id: number): Promise<void> {
  return setAccountStatus(id, true)
}

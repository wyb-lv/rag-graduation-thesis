import { useEffect, useMemo, useState, type FormEvent } from 'react'
import type { AccountItem, CreateAccountInput, UpdateAccountInput, UserRoleType } from '@/types'
import { useChat } from '@/context/ChatContext'
import {
  createAccount,
  fetchAccounts,
  getRoleLabel,
  restoreAccount,
  softDeleteAccount,
  updateAccount,
  ROLES,
} from '@/services/accountService'
import {
  DeactivateIcon,
  EditIcon,
  ReactivateIcon,
  RefreshIcon,
  SearchIcon,
} from '@/components/icons'
import { ModalDialog, PaginationBar } from '@/components/ui/Primitives'

const DEPARTMENTS = [
  { id: 1, name: 'Ban Giám Hiệu' },
  { id: 2, name: 'Khoa Công Nghệ Thông Tin' },
  { id: 3, name: 'Phòng Đào Tạo' },
  { id: 4, name: 'Phòng Công Tác Sinh Viên' },
]

type DialogMode =
  | { kind: 'create' }
  | { kind: 'edit'; account: AccountItem }
  | { kind: 'view'; account: AccountItem }
  | { kind: 'deactivate'; account: AccountItem }

export function AccountManagementView() {
  const { currentUser } = useChat()
  const [accounts, setAccounts] = useState<AccountItem[]>([])
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  // Search, Filters & Pagination
  const [searchTerm, setSearchTerm] = useState('')
  const [deptFilter, setDeptFilter] = useState<string>('')
  const [roleFilter, setRoleFilter] = useState<'ALL' | UserRoleType>('ALL')
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'INACTIVE'>('ALL')
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useState(10)

  // Dialog & Form state
  const [dialog, setDialog] = useState<DialogMode | null>(null)
  const [modalError, setModalError] = useState<string | null>(null)
  const [formData, setFormData] = useState({
    username: '',
    email: '',
    password: '',
    departmentId: 1,
    role: 'STUDENT' as UserRoleType,
    cohort: '',
  })

  const showSuccess = (msg: string) => {
    setSuccessMsg(msg)
    window.setTimeout(() => setSuccessMsg(null), 3500)
  }

  const loadData = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchAccounts()
      setAccounts(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được danh sách tài khoản.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadData()
  }, [])

  const filteredAccounts = useMemo(() => {
    const keyword = searchTerm.trim().toLowerCase()
    return accounts.filter((acc) => {
      const matchSearch =
        !keyword ||
        acc.username.toLowerCase().includes(keyword) ||
        acc.email.toLowerCase().includes(keyword)
      const matchDept = !deptFilter || acc.departmentId === Number(deptFilter)
      const matchRole = roleFilter === 'ALL' || acc.role === roleFilter
      const matchStatus =
        statusFilter === 'ALL' ||
        (statusFilter === 'ACTIVE' && acc.isActive) ||
        (statusFilter === 'INACTIVE' && !acc.isActive)

      return matchSearch && matchDept && matchRole && matchStatus
    })
  }, [accounts, searchTerm, deptFilter, roleFilter, statusFilter])

  const totalPages = Math.max(1, Math.ceil(filteredAccounts.length / pageSize))
  const safePage = Math.min(page, totalPages - 1)
  const pagedAccounts = filteredAccounts.slice(safePage * pageSize, (safePage + 1) * pageSize)

  const openCreate = () => {
    setModalError(null)
    setFormData({
      username: '',
      email: '',
      password: '',
      departmentId: 1,
      role: 'STUDENT',
      cohort: '',
    })
    setDialog({ kind: 'create' })
  }

  const openAccountForm = (kind: 'edit' | 'view', acc: AccountItem) => {
    setModalError(null)
    setFormData({
      username: acc.username,
      email: acc.email,
      password: '',
      departmentId: acc.departmentId || 1,
      role: acc.role,
      cohort: acc.role === 'STUDENT' && acc.cohort ? String(acc.cohort) : '',
    })
    setDialog({ kind, account: acc })
  }

  const handleSubmitForm = async (e: FormEvent) => {
    e.preventDefault()
    if (!dialog || (dialog.kind !== 'create' && dialog.kind !== 'edit')) return

    if (dialog.kind === 'create' && !formData.username.trim()) {
      setModalError('Vui lòng nhập tên đăng nhập.')
      return
    }

    const trimmedEmail = formData.email.trim()
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setModalError('Vui lòng nhập email hợp lệ.')
      return
    }

    const trimmedCohort = formData.role === 'STUDENT' ? formData.cohort.trim() : ''
    let cohort: number | undefined
    if (trimmedCohort) {
      const parsedCohort = Number(trimmedCohort)
      if (!Number.isInteger(parsedCohort) || parsedCohort < 1990 || parsedCohort > 2100) {
        setModalError('Khóa sinh viên phải là số nguyên từ 1990 đến 2100.')
        return
      }
      cohort = parsedCohort
    }

    const trimmedPassword = formData.password.trim()
    if (trimmedPassword && (trimmedPassword.length < 8 || trimmedPassword.length > 72)) {
      setModalError('Mật khẩu tạm phải từ 8 đến 72 ký tự (không tính khoảng trắng đầu/cuối).')
      return
    }

    setModalError(null)
    setSubmitting(true)
    try {
      if (dialog.kind === 'edit') {
        const updatePayload: UpdateAccountInput = {
          email: trimmedEmail,
          departmentId: formData.departmentId,
          position: dialog.account.position ?? '',
          role: formData.role,
          cohort,
        }
        if (trimmedPassword) {
          updatePayload.password = trimmedPassword
        }
        await updateAccount(dialog.account.id, updatePayload)
        showSuccess(`Đã cập nhật tài khoản ${dialog.account.username}.`)
      } else {
        const createPayload: CreateAccountInput = {
          username: formData.username.trim(),
          email: trimmedEmail,
          password: trimmedPassword || '12345678',
          departmentId: formData.departmentId,
          role: formData.role,
          cohort,
        }
        await createAccount(createPayload)
        showSuccess(`Đã tạo tài khoản ${createPayload.username}.`)
      }
      setDialog(null)
      await loadData()
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Thao tác không thành công.')
      if (dialog.kind === 'edit') {
        await loadData().catch(() => {})
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleConfirmSoftDelete = async () => {
    if (dialog?.kind !== 'deactivate') return
    setModalError(null)
    setSubmitting(true)
    try {
      await softDeleteAccount(dialog.account.id)
      showSuccess(`Đã vô hiệu hoá tài khoản ${dialog.account.username}.`)
      setDialog(null)
      await loadData()
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Vô hiệu hoá thất bại.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleRestore = async (acc: AccountItem) => {
    setError(null)
    try {
      await restoreAccount(acc.id)
      showSuccess(`Đã khôi phục tài khoản ${acc.username}.`)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Khôi phục thất bại.')
    }
  }

  const resetFilters = () => {
    setSearchTerm('')
    setDeptFilter('')
    setRoleFilter('ALL')
    setStatusFilter('ALL')
    setPage(0)
  }

  const hasFilters =
    Boolean(searchTerm.trim()) ||
    Boolean(deptFilter) ||
    roleFilter !== 'ALL' ||
    statusFilter !== 'ALL'

  const isReadOnly = dialog?.kind === 'view'

  return (
    <section className="flex-1 overflow-y-auto p-6 sm:p-10 text-fg select-text">
      <div className="max-w-[1440px] mx-auto">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4 mb-8">
          <div>
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight">
              Quản lý tài khoản
            </h1>
            <p className="mt-1 text-sm text-muted">
              Quản lý người dùng, phân quyền truy cập và trạng thái hoạt động.
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => void loadData()}
              disabled={loading}
              className="button button--secondary"
            >
              <RefreshIcon className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              <span>Làm mới</span>
            </button>
            <button type="button" onClick={openCreate} className="button button--primary">
              + Tạo tài khoản
            </button>
          </div>
        </div>

        {/* Toolbar */}
        <div className="flex flex-wrap items-center gap-3 mb-6">
          <div className="relative flex-1 min-w-[220px] max-w-[320px]">
            <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted pointer-events-none">
              <SearchIcon className="w-4 h-4" />
            </span>
            <input
              type="search"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value)
                setPage(0)
              }}
              placeholder="Tìm tên đăng nhập hoặc email…"
              aria-label="Tìm kiếm tài khoản"
              className="search-pill"
            />
          </div>

          <select
            value={deptFilter}
            onChange={(e) => {
              setDeptFilter(e.target.value)
              setPage(0)
            }}
            aria-label="Lọc theo phòng ban"
            className="select-control filter-pill"
          >
            <option value="">Tất cả phòng ban</option>
            {DEPARTMENTS.map((dept) => (
              <option key={dept.id} value={dept.id}>
                {dept.name}
              </option>
            ))}
          </select>

          <select
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value as 'ALL' | UserRoleType)
              setPage(0)
            }}
            aria-label="Lọc theo vai trò"
            className="select-control filter-pill"
          >
            <option value="ALL">Tất cả vai trò</option>
            {ROLES.map((role) => (
              <option key={role.value} value={role.value}>
                {role.label} ({role.value})
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as 'ALL' | 'ACTIVE' | 'INACTIVE')
              setPage(0)
            }}
            aria-label="Lọc theo trạng thái"
            className="select-control filter-pill"
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="ACTIVE">Đang hoạt động</option>
            <option value="INACTIVE">Đã vô hiệu hoá</option>
          </select>

          {hasFilters && (
            <button
              type="button"
              onClick={resetFilters}
              className="button button--secondary !min-h-[38px] !py-1.5 !px-4 !text-sm"
            >
              Xoá bộ lọc
            </button>
          )}

          <span className="text-sm text-muted ml-1" role="status">
            {filteredAccounts.length} tài khoản
          </span>
        </div>

        {/* Notices */}
        {error && (
          <div role="alert" className="notice-banner notice-banner--error mb-5 flex items-center justify-between gap-3">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} className="text-sm underline">
              Đóng
            </button>
          </div>
        )}
        {successMsg && (
          <div role="status" className="notice-banner notice-banner--success mb-5">
            {successMsg}
          </div>
        )}

        {/* Data Table */}
        <div aria-busy={loading}>
          <div className="overflow-x-auto rounded-xl border border-stroke bg-elevated">
            <table className="data-table" aria-label="Bảng danh sách tài khoản">
              <thead>
                <tr>
                  <th scope="col">Tài khoản</th>
                  <th scope="col">Phòng ban</th>
                  <th scope="col">Vai trò</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Ngày tạo</th>
                  <th scope="col" className="text-right">
                    Thao tác
                  </th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={6} className="text-center py-12 text-muted">
                      Đang tải danh sách tài khoản…
                    </td>
                  </tr>
                ) : pagedAccounts.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="text-center py-12 text-muted">
                      {hasFilters
                        ? 'Không có tài khoản nào khớp với bộ lọc.'
                        : 'Chưa có tài khoản nào.'}
                    </td>
                  </tr>
                ) : (
                  pagedAccounts.map((acc) => {
                    const isSelf = acc.username === currentUser
                    return (
                      <tr
                        key={acc.id}
                        className={`cursor-pointer transition-colors ${!acc.isActive ? 'row-inactive' : ''}`}
                        onClick={(e) => {
                          if (!(e.target as HTMLElement).closest('button')) {
                            openAccountForm('view', acc)
                          }
                        }}
                      >
                        <td>
                          <button
                            type="button"
                            onClick={() => openAccountForm('view', acc)}
                            className="font-medium text-fg underline-offset-4 hover:underline text-left"
                          >
                            {acc.username}
                          </button>
                          <span className="block text-xs text-muted break-all mt-0.5">
                            {acc.email}
                          </span>
                          {isSelf && (
                            <span className="block text-xs text-muted mt-0.5">
                              Tài khoản của bạn
                            </span>
                          )}
                        </td>
                        <td>{acc.departmentName || `Phòng ban #${acc.departmentId}`}</td>
                        <td>
                          <span className="status-badge status-badge--neutral" title={acc.role}>
                            {getRoleLabel(acc.role)}
                          </span>
                          {acc.role === 'STUDENT' && acc.cohort && (
                            <span className="block text-xs text-muted mt-0.5">
                              Khóa {acc.cohort}
                            </span>
                          )}
                        </td>
                        <td>
                          {acc.isActive ? (
                            <span className="status-badge status-badge--success">
                              Đang hoạt động
                            </span>
                          ) : (
                            <span className="status-badge status-badge--neutral">
                              Đã vô hiệu hoá
                            </span>
                          )}
                        </td>
                        <td className="text-muted text-xs whitespace-nowrap">
                          {acc.createdAt || '—'}
                        </td>
                        <td className="text-right">
                          <div className="inline-flex items-center justify-end gap-1">
                            <button
                              type="button"
                              aria-label={`Chỉnh sửa ${acc.username}`}
                              title={`Chỉnh sửa ${acc.username}`}
                              onClick={() => openAccountForm('edit', acc)}
                              className="button row-action"
                            >
                              <EditIcon />
                            </button>

                            {acc.isActive ? (
                              <button
                                type="button"
                                aria-label={`Vô hiệu hoá ${acc.username}`}
                                title={
                                  isSelf
                                    ? 'Không thể tự vô hiệu hoá tài khoản của chính bạn'
                                    : `Vô hiệu hoá ${acc.username}`
                                }
                                disabled={isSelf}
                                onClick={() => {
                                  setModalError(null)
                                  setDialog({ kind: 'deactivate', account: acc })
                                }}
                                className="button row-action row-action--danger"
                              >
                                <DeactivateIcon />
                              </button>
                            ) : (
                              <button
                                type="button"
                                aria-label={`Khôi phục ${acc.username}`}
                                title={`Khôi phục ${acc.username}`}
                                onClick={() => void handleRestore(acc)}
                                className="button row-action"
                              >
                                <ReactivateIcon />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>

          <PaginationBar
            page={safePage}
            totalPages={totalPages}
            size={pageSize}
            disabled={loading}
            onPageChange={setPage}
            onSizeChange={(nextSize) => {
              setPageSize(nextSize)
              setPage(0)
            }}
          />
        </div>
      </div>

      {/* Dialog: Tạo / Sửa / Xem chi tiết tài khoản */}
      {dialog && (dialog.kind === 'create' || dialog.kind === 'edit' || dialog.kind === 'view') && (
        <ModalDialog
          title={
            dialog.kind === 'view'
              ? 'Chi tiết tài khoản'
              : dialog.kind === 'edit'
                ? `Chỉnh sửa: ${dialog.account.username}`
                : 'Tạo tài khoản mới'
          }
          pending={submitting}
          onClose={() => setDialog(null)}
        >
          <p className="text-sm text-muted mb-5">
            Thông tin định danh, đơn vị trực thuộc và quyền truy cập hệ thống.
          </p>

          {modalError && (
            <div id="acc-form-error" role="alert" className="notice-banner notice-banner--error mb-4">
              {modalError}
            </div>
          )}

          <form onSubmit={handleSubmitForm} noValidate>
            <fieldset disabled={submitting || isReadOnly} className="border-0 p-0 m-0 min-w-0">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="acc-username" className={`field-label ${!isReadOnly ? 'required-label' : ''}`}>
                    Tên đăng nhập
                  </label>
                  <input
                    id="acc-username"
                    type="text"
                    required
                    disabled={dialog.kind !== 'create'}
                    placeholder="VD: nguyenvana"
                    value={formData.username}
                    onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                    aria-invalid={Boolean(modalError && dialog.kind === 'create' && !formData.username.trim()) || undefined}
                    aria-describedby={modalError ? 'acc-form-error' : undefined}
                    className="field-input"
                  />
                </div>

                <div>
                  <label htmlFor="acc-email" className={`field-label ${!isReadOnly ? 'required-label' : ''}`}>
                    Email trường / công vụ
                  </label>
                  <input
                    id="acc-email"
                    type="email"
                    required
                    placeholder="a.nguyen@hoasen.edu.vn"
                    value={formData.email}
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    aria-invalid={Boolean(modalError && (!formData.email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email.trim()))) || undefined}
                    aria-describedby={modalError ? 'acc-form-error' : undefined}
                    className="field-input"
                  />
                </div>

                <div>
                  <label htmlFor="acc-dept" className="field-label">
                    Phòng ban / Khoa
                  </label>
                  <select
                    id="acc-dept"
                    value={formData.departmentId}
                    onChange={(e) => setFormData({ ...formData, departmentId: Number(e.target.value) })}
                    className="select-control"
                  >
                    {DEPARTMENTS.map((dept) => (
                      <option key={dept.id} value={dept.id}>
                        {dept.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="acc-role" className="field-label">
                    Vai trò
                  </label>
                  <select
                    id="acc-role"
                    value={formData.role}
                    onChange={(e) => {
                      const nextRole = e.target.value as UserRoleType
                      setFormData({
                        ...formData,
                        role: nextRole,
                        cohort: nextRole === 'STUDENT' ? formData.cohort : '',
                      })
                    }}
                    className="select-control"
                  >
                    {ROLES.map((role) => (
                      <option key={role.value} value={role.value}>
                        {role.label} ({role.value})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="acc-cohort" className="field-label">
                    Khóa (sinh viên)
                  </label>
                  <input
                    id="acc-cohort"
                    type="number"
                    min={1990}
                    max={2100}
                    disabled={formData.role !== 'STUDENT'}
                    placeholder={formData.role === 'STUDENT' ? 'VD: 2023' : 'Chỉ áp dụng cho Sinh viên'}
                    value={formData.cohort}
                    onChange={(e) => setFormData({ ...formData, cohort: e.target.value })}
                    aria-invalid={Boolean(modalError && formData.role === 'STUDENT' && formData.cohort.trim() && (!Number.isInteger(Number(formData.cohort.trim())) || Number(formData.cohort.trim()) < 1990 || Number(formData.cohort.trim()) > 2100)) || undefined}
                    aria-describedby={modalError ? 'acc-form-error' : undefined}
                    className="field-input"
                  />
                </div>
              </div>

              {!isReadOnly && (
                <div className="mt-4">
                  <label htmlFor="acc-password" className="field-label">
                    {dialog.kind === 'edit'
                      ? 'Đặt lại mật khẩu tạm (để trống nếu giữ nguyên)'
                      : 'Mật khẩu tạm ban đầu'}
                  </label>
                  <input
                    id="acc-password"
                    type="password"
                    minLength={formData.password ? 8 : undefined}
                    maxLength={72}
                    autoComplete="new-password"
                    placeholder={
                      dialog.kind === 'edit'
                        ? 'Nhập tối thiểu 8 ký tự nếu muốn đặt lại'
                        : 'Để trống sẽ mặc định là 12345678'
                    }
                    value={formData.password}
                    onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                    className="field-input"
                  />
                  <p className="mt-1.5 text-xs text-muted">
                    Người dùng sẽ được yêu cầu đổi mật khẩu ở lần đăng nhập kế tiếp.
                  </p>
                </div>
              )}
            </fieldset>

            <div className="flex justify-end gap-3 mt-7">
              <button
                type="button"
                disabled={submitting}
                onClick={() => setDialog(null)}
                className="button button--secondary"
              >
                {isReadOnly ? 'Đóng' : 'Huỷ'}
              </button>
              {!isReadOnly && (
                <button type="submit" disabled={submitting} className="button button--primary">
                  {submitting
                    ? 'Đang lưu…'
                    : dialog.kind === 'edit'
                      ? 'Lưu thay đổi'
                      : 'Tạo tài khoản'}
                </button>
              )}
            </div>
          </form>
        </ModalDialog>
      )}

      {/* Dialog: Xác nhận vô hiệu hoá */}
      {dialog?.kind === 'deactivate' && (
        <ModalDialog
          title="Vô hiệu hoá tài khoản?"
          size="sm"
          pending={submitting}
          onClose={() => setDialog(null)}
        >
          {modalError && (
            <div role="alert" className="notice-banner notice-banner--error mb-4">
              {modalError}
            </div>
          )}

          <p className="text-sm text-fg font-medium">
            {dialog.account.username} · {dialog.account.email}
          </p>
          <p className="mt-2 text-sm text-muted leading-relaxed">
            Tài khoản này sẽ không thể đăng nhập và các phiên hiện tại sẽ bị thu hồi. Dữ liệu vẫn được lưu giữ và có thể khôi phục bất kỳ lúc nào.
          </p>

          <div className="flex justify-end gap-3 mt-7">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setDialog(null)}
              className="button button--secondary"
            >
              Huỷ
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleConfirmSoftDelete()}
              className="button !bg-red-600 hover:!bg-red-500 !text-white"
            >
              {submitting ? 'Đang xử lý…' : 'Vô hiệu hoá'}
            </button>
          </div>
        </ModalDialog>
      )}
    </section>
  )
}

import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react'
import type { DocumentItem, OcrStatus } from '@/types'
import {
  changeDocumentStore,
  deleteDocument,
  downloadDocument,
  embedDocument,
  fetchDocuments,
  fetchDocumentText,
  getStoreName,
  retryOcr,
  uploadDocument,
  STORES,
} from '@/services/documentService'
import {
  CopyIcon,
  DownloadIcon,
  EyeIcon,
  RefreshIcon,
  SearchIcon,
  TrashIcon,
  UploadIcon,
} from '@/components/icons'
import { ModalDialog, PaginationBar } from '@/components/ui/Primitives'

export function OcrDemoView() {
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Toolbar & Pagination
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState<'ALL' | OcrStatus>('ALL')
  const [storeFilter, setStoreFilter] = useState<'ALL' | string>('ALL')
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useState(10)

  // Upload Dialog state
  const [uploadOpen, setUploadOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputId = useId()
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Reader Preview Dialog state
  const [previewDocId, setPreviewDocId] = useState<number | null>(null)
  const [previewText, setPreviewText] = useState('')
  const [loadingText, setLoadingText] = useState(false)
  const [copySuccess, setCopySuccess] = useState(false)

  // Delete Dialog state
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [busyDocId, setBusyDocId] = useState<number | null>(null)
  const [uploadStore, setUploadStore] = useState('')

  const showNotice = (msg: string) => {
    setNotice(msg)
    window.setTimeout(() => setNotice(null), 3500)
  }

  const loadDocuments = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchDocuments()
      setDocuments(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được danh sách tài liệu.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadDocuments()
  }, [])

  const handleChangeStore = async (id: number, store: string) => {
    setError(null)
    try {
      await changeDocumentStore(id, store)
      setDocuments((docs) => docs.map((d) => (d.id === id ? { ...d, store } : d)))
      showNotice('Đã chuyển kho, quyền đọc có hiệu lực ngay.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không đổi được kho của tài liệu.')
    }
  }

  const previewDoc = documents.find((d) => d.id === previewDocId) ?? null

  // Tự động nạp văn bản trích xuất khi mở hộp thoại xem tài liệu hoặc trạng thái OCR thay đổi
  useEffect(() => {
    if (previewDocId === null) return
    let cancelled = false
    setLoadingText(true)
    setPreviewText('')

    fetchDocumentText(previewDocId)
      .then((txt) => {
        if (!cancelled) setPreviewText(txt)
      })
      .catch((e) => {
        if (!cancelled) {
          setPreviewText(
            e instanceof Error ? `Không đọc được văn bản OCR: ${e.message}` : 'Không đọc được văn bản OCR.'
          )
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingText(false)
      })

    return () => {
      cancelled = true
    }
  }, [previewDocId, previewDoc?.ocrStatus])

  const filteredDocs = useMemo(() => {
    const keyword = searchTerm.trim().toLowerCase()
    return documents.filter((doc) => {
      const matchSearch =
        !keyword ||
        doc.title.toLowerCase().includes(keyword) ||
        (doc.fileName || '').toLowerCase().includes(keyword)
      const matchStatus = statusFilter === 'ALL' || doc.ocrStatus === statusFilter
      const matchStore = storeFilter === 'ALL' || doc.store === storeFilter
      return matchSearch && matchStatus && matchStore
    })
  }, [documents, searchTerm, statusFilter, storeFilter])

  const totalPages = Math.max(1, Math.ceil(filteredDocs.length / pageSize))
  const safePage = Math.min(page, totalPages - 1)
  const pagedDocs = filteredDocs.slice(safePage * pageSize, (safePage + 1) * pageSize)

  const closeUploadModal = () => {
    if (uploading) return
    setUploadOpen(false)
    setUploadStore('')
    setTitle('')
    setFile(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
    setUploadError(null)
    setDragActive(false)
  }

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0] ?? null
    setFile(picked)
    setUploadError(null)
  }

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragActive(false)
    if (uploading) return
    const dropped = e.dataTransfer?.files?.[0] ?? null
    if (dropped) {
      setFile(dropped)
      setUploadError(null)
    }
  }

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault()
    if (!file) {
      setUploadError('Vui lòng chọn tệp tài liệu cần tải lên.')
      return
    }

    if (!uploadStore) {
      setUploadError('Vui lòng chọn kho tài liệu.')
      return
    }

    setUploading(true)
    setUploadError(null)
    try {
      await uploadDocument(file, title, uploadStore)
      setUploadOpen(false)
      setUploadStore('')
      setTitle('')
      setFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
      showNotice('Đã tải tài liệu lên và đưa vào hàng đợi trích xuất OCR.')
      await loadDocuments()
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Tải tài liệu thất bại.')
    } finally {
      setUploading(false)
    }
  }

  const handleRetry = async (id: number) => {
    if (busyDocId === id) return
    setBusyDocId(id)
    setError(null)
    try {
      await retryOcr(id)
      showNotice('Đã gửi yêu cầu quét OCR lại.')
      await loadDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể chạy lại OCR.')
    } finally {
      setBusyDocId(null)
    }
  }

  const handleEmbed = async (id: number) => {
    if (busyDocId === id) return
    setBusyDocId(id)
    setError(null)
    try {
      await embedDocument(id)
      showNotice('Đã gửi yêu cầu nạp chỉ mục Vector AI.')
      await loadDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể nạp Vector AI.')
    } finally {
      setBusyDocId(null)
    }
  }

  const handleDownload = async (doc: DocumentItem) => {
    if (busyDocId === doc.id) return
    setBusyDocId(doc.id)
    setError(null)
    try {
      await downloadDocument(doc.id, doc.fileName || doc.title || `document-${doc.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể tải tệp gốc.')
    } finally {
      setBusyDocId(null)
    }
  }

  const handleCopyText = () => {
    if (!previewText) return
    void navigator.clipboard.writeText(previewText)
    setCopySuccess(true)
    window.setTimeout(() => setCopySuccess(false), 2000)
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    setDeleteError(null)
    try {
      await deleteDocument(deleteTarget.id)
      if (previewDocId === deleteTarget.id) {
        setPreviewDocId(null)
      }
      showNotice(`Đã xoá tài liệu "${deleteTarget.title}" và yêu cầu xoá vector AI.`)
      setDeleteTarget(null)
      await loadDocuments()
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Không thể xoá tài liệu.')
    } finally {
      setDeleting(false)
    }
  }

  const renderStatusBadge = (status: OcrStatus) => {
    switch (status) {
      case 'COMPLETED':
        return <span className="status-badge status-badge--success">Đã OCR xong</span>
      case 'PROCESSING':
        return <span className="status-badge status-badge--info">Đang quét OCR…</span>
      case 'PENDING':
        return <span className="status-badge status-badge--warning">Hàng đợi</span>
      case 'FAILED':
        return <span className="status-badge status-badge--danger">Lỗi xử lý</span>
    }
  }

  const hasFilters = Boolean(searchTerm.trim()) || statusFilter !== 'ALL' || storeFilter !== 'ALL'

  return (
    <section className="flex-1 overflow-y-auto p-6 sm:p-10 text-fg select-text">
      <div className="max-w-[1440px] mx-auto">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4 mb-8">
          <div>
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight">
              Tài liệu &amp; Trích xuất OCR
            </h1>
            <p className="mt-1 text-sm text-muted">
              Lưu trữ văn bản học vụ, trích xuất nội dung tự động và lập chỉ mục tra cứu AI.
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => void loadDocuments()}
              disabled={loading}
              className="button button--secondary"
            >
              <RefreshIcon className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              <span>Làm mới</span>
            </button>
            <button
              type="button"
              onClick={() => setUploadOpen(true)}
              className="button button--primary"
            >
              <UploadIcon className="w-4 h-4" />
              <span>+ Tải tài liệu</span>
            </button>
          </div>
        </div>

        {/* Toolbar */}
        <div className="flex flex-wrap items-center gap-3 mb-6">
          <div className="relative flex-1 min-w-[220px] max-w-[340px]">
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
              placeholder="Tìm tiêu đề hoặc tên tệp…"
              aria-label="Tìm kiếm tài liệu"
              className="search-pill"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as 'ALL' | OcrStatus)
              setPage(0)
            }}
            aria-label="Lọc theo trạng thái OCR"
            className="select-control filter-pill"
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="COMPLETED">Đã OCR xong</option>
            <option value="PROCESSING">Đang quét OCR</option>
            <option value="PENDING">Hàng đợi</option>
            <option value="FAILED">Lỗi xử lý</option>
          </select>

          <select
            value={storeFilter}
            onChange={(e) => {
              setStoreFilter(e.target.value)
              setPage(0)
            }}
            aria-label="Lọc theo kho tài liệu"
            className="select-control filter-pill"
          >
            <option value="ALL">Tất cả kho</option>
            {STORES.map((store) => (
              <option key={store.code} value={store.code}>
                {store.name}
              </option>
            ))}
          </select>

          {hasFilters && (
            <button
              type="button"
              onClick={() => {
                setSearchTerm('')
                setStatusFilter('ALL')
                setStoreFilter('ALL')
                setPage(0)
              }}
              className="button button--secondary !min-h-[38px] !py-1.5 !px-4 !text-sm"
            >
              Xoá bộ lọc
            </button>
          )}

          <span className="text-sm text-muted ml-1" role="status">
            {filteredDocs.length} tài liệu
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
        {notice && (
          <div role="status" className="notice-banner notice-banner--success mb-5">
            {notice}
          </div>
        )}

        {/* Documents Table */}
        <div aria-busy={loading}>
          <div className="overflow-x-auto rounded-xl border border-stroke bg-elevated">
            <table className="data-table" aria-label="Bảng danh sách tài liệu OCR">
              <thead>
                <tr>
                  <th scope="col">Tài liệu</th>
                  <th scope="col">Dung lượng</th>
                  <th scope="col">Trạng thái OCR</th>
                  <th scope="col">Chỉ mục AI</th>
                  <th scope="col">Kho</th>
                  <th scope="col">Ngày tải lên</th>
                  <th scope="col" className="text-right">
                    Thao tác
                  </th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={7} className="text-center py-12 text-muted">
                      Đang tải danh sách tài liệu…
                    </td>
                  </tr>
                ) : pagedDocs.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="text-center py-12 text-muted">
                      {hasFilters
                        ? 'Không tìm thấy tài liệu khớp với bộ lọc.'
                        : 'Chưa có tài liệu nào được tải lên.'}
                    </td>
                  </tr>
                ) : (
                  pagedDocs.map((doc) => (
                    <tr
                      key={doc.id}
                      className="cursor-pointer transition-colors"
                      onClick={(e) => {
                        if (!(e.target as HTMLElement).closest('button, select')) {
                          setPreviewDocId(doc.id)
                        }
                      }}
                    >
                      <td>
                        <button
                          type="button"
                          onClick={() => setPreviewDocId(doc.id)}
                          className="font-medium text-fg underline-offset-4 hover:underline text-left"
                        >
                          {doc.title}
                        </button>
                        <span className="block text-xs text-muted mt-0.5 break-all">
                          {doc.fileName || 'document.pdf'}
                        </span>
                      </td>
                      <td className="text-muted whitespace-nowrap">{doc.fileSize || '—'}</td>
                      <td>{renderStatusBadge(doc.ocrStatus)}</td>
                      <td>
                        {doc.ocrStatus === 'COMPLETED' ? (
                          <span className="status-badge status-badge--neutral">
                            {doc.isEmbedded ? 'Đã nạp AI' : 'Chưa nạp'}
                          </span>
                        ) : (
                          <span className="text-xs text-muted">—</span>
                        )}
                      </td>
                      <td>
                        <select
                          value={doc.store ?? ''}
                          onChange={(e) => void handleChangeStore(doc.id, e.target.value)}
                          aria-label={`Kho của tài liệu ${doc.title}`}
                          className="select-control filter-pill"
                        >
                          {!doc.store && <option value="">Chưa phân kho</option>}
                          {STORES.map((store) => (
                            <option key={store.code} value={store.code}>
                              {store.name}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="text-muted text-xs whitespace-nowrap">
                        {doc.createdAt || '—'}
                      </td>
                      <td className="text-right">
                        <div className="inline-flex items-center justify-end gap-2">
                          {doc.ocrStatus === 'COMPLETED' && (
                            <button
                              type="button"
                              disabled={busyDocId === doc.id}
                              onClick={() => void handleEmbed(doc.id)}
                              className="button button--secondary !min-h-[32px] !px-3 !py-1 !text-xs"
                            >
                              {doc.isEmbedded ? 'Nạp lại AI' : '+ Nạp Vector AI'}
                            </button>
                          )}

                          {(doc.ocrStatus === 'FAILED' || doc.ocrStatus === 'COMPLETED') && (
                            <button
                              type="button"
                              disabled={busyDocId === doc.id}
                              onClick={() => void handleRetry(doc.id)}
                              className="button button--secondary !min-h-[32px] !px-3 !py-1 !text-xs"
                            >
                              {doc.ocrStatus === 'FAILED' ? 'Thử lại OCR' : 'OCR lại'}
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={busyDocId === doc.id}
                            aria-label={`Tải tệp gốc ${doc.title}`}
                            title="Tải tệp gốc"
                            onClick={() => void handleDownload(doc)}
                            className="button row-action"
                          >
                            <DownloadIcon />
                          </button>

                          <button
                            type="button"
                            aria-label={`Xem văn bản trích xuất ${doc.title}`}
                            title="Xem văn bản trích xuất"
                            onClick={() => setPreviewDocId(doc.id)}
                            className="button row-action"
                          >
                            <EyeIcon />
                          </button>

                          <button
                            type="button"
                            aria-label={`Xoá ${doc.title}`}
                            title="Xoá tài liệu"
                            onClick={() => {
                              setDeleteError(null)
                              setDeleteTarget(doc)
                            }}
                            className="button row-action row-action--danger"
                          >
                            <TrashIcon />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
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

      {/* Dialog 1: Tải tài liệu mới (Drag & Drop) */}
      {uploadOpen && (
        <ModalDialog
          title="Tải tài liệu mới"
          pending={uploading}
          onClose={closeUploadModal}
        >
          <p className="text-sm text-muted mb-5">
            Hỗ trợ định dạng PDF, DOCX, TXT (UTF-8 hoặc UTF-16), PNG, JPG, JPEG. Hệ thống sẽ tự động bóc tách văn bản sau khi tải lên.
          </p>

          {uploadError && (
            <div id="ocr-upload-error" role="alert" className="notice-banner notice-banner--error mb-4">
              {uploadError}
            </div>
          )}

          <form onSubmit={handleUpload} noValidate className="space-y-5">
            <div>
              <label htmlFor="ocr-doc-title" className="field-label">
                Tiêu đề tài liệu (không bắt buộc)
              </label>
              <input
                id="ocr-doc-title"
                type="text"
                disabled={uploading}
                placeholder="VD: Quy chế đào tạo đại học 2026"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="ocr-doc-store" className="field-label required-label">
                Kho tài liệu
              </label>
              <select
                id="ocr-doc-store"
                required
                disabled={uploading}
                value={uploadStore}
                onChange={(e) => setUploadStore(e.target.value)}
                aria-invalid={Boolean(uploadError && !uploadStore) || undefined}
                aria-describedby={uploadError ? 'ocr-upload-error' : undefined}
                className="field-input"
              >
                <option value="">Chọn kho…</option>
                {STORES.map((store) => (
                  <option key={store.code} value={store.code}>
                    {store.name}
                  </option>
                ))}
              </select>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault()
                if (!uploading) setDragActive(true)
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                  setDragActive(false)
                }
              }}
              onDrop={handleDrop}
              className={`rounded-xl border border-dashed p-5 transition-colors ${
                dragActive ? 'border-fg bg-panel' : 'border-stroke-strong bg-surface'
              }`}
            >
              <label htmlFor={fileInputId} className="field-label required-label">
                Tệp đính kèm
              </label>
              <p className="text-xs text-muted mb-3">
                Kéo và thả tệp vào khung này hoặc chọn trực tiếp từ máy tính.
              </p>
              <input
                ref={fileInputRef}
                id={fileInputId}
                type="file"
                accept=".pdf,.docx,.txt,.png,.jpg,.jpeg"
                disabled={uploading}
                onChange={handleFileChange}
                aria-invalid={Boolean(uploadError && !file) || undefined}
                aria-describedby={uploadError ? 'ocr-upload-error' : undefined}
                className="block w-full text-sm text-muted file:mr-3 file:py-2 file:px-4 file:rounded-full file:border file:border-stroke-strong file:text-xs file:font-semibold file:bg-elevated file:text-fg hover:file:bg-hover cursor-pointer"
              />
              {file && (
                <p className="mt-3 text-xs text-fg font-medium break-all">
                  Đã chọn: {file.name} ({(file.size / (1024 * 1024)).toFixed(2)} MB)
                </p>
              )}
            </div>

            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                disabled={uploading}
                onClick={closeUploadModal}
                className="button button--secondary"
              >
                Huỷ
              </button>
              <button
                type="submit"
                disabled={uploading}
                className="button button--primary"
              >
                {uploading ? 'Đang tải lên…' : 'Tải lên & Chạy OCR'}
              </button>
            </div>
          </form>
        </ModalDialog>
      )}

      {/* Dialog 2: Xem văn bản trích xuất OCR (960px) */}
      {previewDoc && (
        <ModalDialog
          title={previewDoc.title}
          size="preview"
          onClose={() => setPreviewDocId(null)}
          headerActions={
            <div className="flex flex-wrap items-center gap-2">
              {renderStatusBadge(previewDoc.ocrStatus)}
              {previewDoc.ocrStatus === 'COMPLETED' && (
                <button
                  type="button"
                  disabled={busyDocId === previewDoc.id}
                  onClick={() => void handleEmbed(previewDoc.id)}
                  className="button button--secondary !min-h-[34px] !px-3.5 !py-1 !text-xs"
                >
                  {previewDoc.isEmbedded ? '✓ Đã nạp AI' : '+ Nạp Vector AI'}
                </button>
              )}
              {(previewDoc.ocrStatus === 'FAILED' || previewDoc.ocrStatus === 'COMPLETED') && (
                <button
                  type="button"
                  disabled={busyDocId === previewDoc.id}
                  onClick={() => void handleRetry(previewDoc.id)}
                  className="button button--secondary !min-h-[34px] !px-3.5 !py-1 !text-xs"
                >
                  {previewDoc.ocrStatus === 'FAILED' ? 'Thử lại OCR' : 'OCR lại'}
                </button>
              )}
              <button
                type="button"
                disabled={busyDocId === previewDoc.id}
                onClick={() => void handleDownload(previewDoc)}
                className="button button--secondary !min-h-[34px] !px-3.5 !py-1 !text-xs"
              >
                <DownloadIcon className="w-3.5 h-3.5" />
                <span>Tải tệp gốc</span>
              </button>
              <button
                type="button"
                disabled={!previewText || loadingText}
                onClick={handleCopyText}
                className="button button--secondary !min-h-[34px] !px-3.5 !py-1 !text-xs"
              >
                <CopyIcon className="w-3.5 h-3.5" />
                <span>{copySuccess ? 'Đã sao chép!' : 'Sao chép chữ'}</span>
              </button>
            </div>
          }
        >
          <p className="text-xs text-muted mb-4">
            Tệp gốc: {previewDoc.fileName || 'document.pdf'} · Kho: {getStoreName(previewDoc.store)} · Dung lượng: {previewDoc.fileSize || '—'} · Ngày tải: {previewDoc.createdAt || '—'}
          </p>

          <div className="max-h-[62dvh] min-h-[260px] overflow-y-auto rounded-xl border border-stroke bg-canvas p-5">
            {loadingText ? (
              <div className="h-[220px] flex items-center justify-center text-muted text-sm">
                Đang tải nội dung văn bản trích xuất…
              </div>
            ) : previewText ? (
              <pre className="whitespace-pre-wrap font-sans text-sm text-fg-secondary leading-relaxed m-0">
                {previewText}
              </pre>
            ) : (
              <div className="h-[220px] flex items-center justify-center text-muted text-sm">
                Chưa có văn bản trích xuất cho tài liệu này.
              </div>
            )}
          </div>
        </ModalDialog>
      )}

      {/* Dialog 3: Xác nhận xoá tài liệu */}
      {deleteTarget && (
        <ModalDialog
          title="Xoá tài liệu?"
          size="sm"
          pending={deleting}
          onClose={() => setDeleteTarget(null)}
        >
          {deleteError && (
            <div role="alert" className="notice-banner notice-banner--error mb-4">
              {deleteError}
            </div>
          )}

          <p className="text-sm text-fg font-medium break-words">
            {deleteTarget.title}
          </p>
          <p className="mt-2 text-sm text-muted leading-relaxed">
            Tệp gốc, văn bản OCR và toàn bộ vector chỉ mục AI của tài liệu này sẽ bị xoá. Thao tác không thể hoàn tác.
          </p>

          <div className="flex justify-end gap-3 mt-7">
            <button
              type="button"
              disabled={deleting}
              onClick={() => setDeleteTarget(null)}
              className="button button--secondary"
            >
              Huỷ
            </button>
            <button
              type="button"
              disabled={deleting}
              onClick={() => void handleConfirmDelete()}
              className="button !bg-red-600 hover:!bg-red-500 !text-white"
            >
              {deleting ? 'Đang xoá…' : 'Xoá tài liệu'}
            </button>
          </div>
        </ModalDialog>
      )}
    </section>
  )
}

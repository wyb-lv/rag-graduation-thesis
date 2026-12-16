import type { DocumentItem } from '@/types'
import { authFetch } from '@/services/authService'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:9090').replace(/\/+$/, '')

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await authFetch(`${API_BASE_URL}/api/documents${path}`, init)
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const msg = body.error || body.message || body.detail
    throw new Error(typeof msg === 'string' && msg.trim() ? msg : `Yêu cầu thất bại (${res.status})`)
  }
  return res
}

// Kho tài liệu: mã trùng bảng document_store của account-service.
// shortcut: danh sách viết cứng như phòng ban; thêm API liệt kê kho khi kho được tạo / sửa lúc chạy.
export const STORES = [
  { code: 'hoc_vu', name: 'Học vụ' },
  { code: 'nghien_cuu', name: 'Nghiên cứu' },
  { code: 'giang_vien_nhan_su', name: 'Giảng viên, nhân sự' },
  { code: 'nghiep_vu_noi_bo', name: 'Nghiệp vụ nội bộ' },
]

function formatFileSize(bytes?: number | string): string {
  if (typeof bytes === 'string') return bytes
  if (typeof bytes !== 'number' || Number.isNaN(bytes)) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function mapBackendDoc(raw: Record<string, unknown>): DocumentItem {
  const status = (raw.ocrStatus as DocumentItem['ocrStatus']) || 'PENDING'
  const uploadDate = raw.uploadDate as string | undefined
  return {
    id: Number(raw.id),
    title: (raw.title as string) || (raw.originalFileName as string) || 'Tài liệu không tên',
    store: (raw.store as string | null) ?? undefined,
    fileName: (raw.originalFileName as string) || (raw.fileName as string) || 'document.pdf',
    fileSize: formatFileSize(raw.fileSize as number | string | undefined),
    ocrStatus: status,
    createdAt: uploadDate
      ? new Date(uploadDate).toLocaleString('vi-VN')
      : (raw.createdAt as string) || '',
    isEmbedded: typeof raw.isEmbedded === 'boolean' ? raw.isEmbedded : status === 'COMPLETED',
    extractedText: raw.extractedText as string | undefined,
  }
}

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const data = await (await request('')).json()
  return Array.isArray(data) ? data.map((item) => mapBackendDoc(item as Record<string, unknown>)) : []
}

export async function uploadDocument(file: File, title: string, store: string): Promise<DocumentItem> {
  const finalTitle = title.trim() || file.name
  const formData = new FormData()
  formData.append('file', file)
  formData.append('title', finalTitle)
  formData.append('store', store)

  const data = await (await request('/upload', { method: 'POST', body: formData })).json()
  return {
    id: Number(data.id),
    title: finalTitle,
    store,
    fileName: file.name,
    fileSize: formatFileSize(file.size),
    ocrStatus: (data.ocrStatus as DocumentItem['ocrStatus']) || 'PENDING',
    createdAt: new Date().toLocaleString('vi-VN'),
    isEmbedded: false,
  }
}

export async function fetchDocumentText(id: number): Promise<string> {
  const data = await (await request(`/${id}/text`)).json()
  if (typeof data === 'string') return data
  if (data.text) return data.text
  if (data.ocrStatus === 'PENDING' || data.ocrStatus === 'PROCESSING') {
    return '⏳ Tài liệu đang trong hàng đợi trích xuất văn bản & OCR. Vui lòng bấm "Làm mới" sau giây lát...'
  }
  if (data.ocrStatus === 'FAILED') {
    return `❌ Quét OCR thất bại: ${data.ocrError || 'Không thể đọc tệp tin'}`
  }
  return 'Tài liệu không có văn bản trích xuất.'
}

export async function changeDocumentStore(id: number, store: string): Promise<void> {
  await request(`/${id}/store?store=${encodeURIComponent(store)}`, { method: 'PUT' })
}

export async function retryOcr(id: number): Promise<void> {
  await request(`/${id}/ocr`, { method: 'POST' })
}

export async function embedDocument(id: number): Promise<void> {
  await request(`/${id}/embed`, { method: 'POST' })
}

export async function deleteDocument(id: number): Promise<void> {
  await request(`/${id}`, { method: 'DELETE' })
}

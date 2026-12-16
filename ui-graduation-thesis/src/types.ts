export interface User {
  name: string
  initials: string
  studentId: string
  avatarColor: string
}

export interface SourceCitation {
  id: string
  type: 'document'
  title: string
  description?: string
  fileType?: string
  text?: string
  score?: number
  documentId?: string | number
  dieu?: string
  chuong?: string
  trang?: string // "Trang 3" / "Trang 3–4"; tệp không phân trang thì không có
  doan?: number // số thứ tự đoạn trong tài liệu, từ 1
  docType?: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp?: string
  sources?: SourceCitation[]
  audioUrl?: string
  audioDuration?: number
  audioFileName?: string
}

export interface Conversation {
  id: string
  title: string
  messages: Message[]
  createdAt?: string
}

export type ActiveView = 'chat' | 'ocr' | 'call' | 'accounts'

export type UserRoleType = 'ADMIN' | 'STAFF' | 'LECTURER' | 'STUDENT'

export interface AccountItem {
  id: number
  username: string
  email: string
  departmentId: number
  departmentName?: string
  position?: string
  role: UserRoleType
  cohort?: number // khóa của sinh viên
  isActive: boolean
  createdAt?: string
  updatedAt?: string
}

export interface CreateAccountInput {
  username: string
  email: string
  password?: string
  departmentId: number
  role: UserRoleType
  cohort?: number
}

export interface UpdateAccountInput {
  cohort?: number
  email?: string
  departmentId?: number
  position?: string
  role?: UserRoleType
  isActive?: boolean
  password?: string
}

export type OcrStatus = 'PENDING' | 'PROCESSING' | 'COMPLETED' | 'FAILED'

export interface DocumentItem {
  id: number
  title: string
  store?: string // kho tài liệu (mã), quyết định ai được đọc
  fileName?: string
  fileSize?: string
  ocrStatus: OcrStatus
  extractedText?: string
  createdAt?: string
  isEmbedded?: boolean
}

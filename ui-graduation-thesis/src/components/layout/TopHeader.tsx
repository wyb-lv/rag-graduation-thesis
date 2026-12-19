import { useEffect, useMemo } from 'react'
import { ThemeToggle } from '@/components/ui/Primitives'
import { useChat } from '@/context/ChatContext'
import { STORES } from '@/services/documentService'

const READABLE_STORES_BY_ROLE: Record<string, string[]> = {
  STUDENT: ['hoc_vu', 'nghien_cuu'],
  LECTURER: ['hoc_vu', 'nghien_cuu', 'giang_vien_nhan_su'],
  STAFF: ['hoc_vu', 'nghien_cuu', 'giang_vien_nhan_su', 'nghiep_vu_noi_bo'],
  ADMIN: ['hoc_vu', 'nghien_cuu', 'giang_vien_nhan_su', 'nghiep_vu_noi_bo'],
}

export function TopHeader() {
  const { activeView, userRole, selectedStore, setSelectedStore } = useChat()
  const showStoreSelector = activeView === 'chat' || activeView === 'call'

  const allowedStores = useMemo(() => {
    const allowedCodes =
      READABLE_STORES_BY_ROLE[userRole ?? 'STUDENT'] ?? READABLE_STORES_BY_ROLE.STUDENT
    return STORES.filter((store) => allowedCodes.includes(store.code))
  }, [userRole])

  useEffect(() => {
    if (selectedStore && !allowedStores.some((s) => s.code === selectedStore)) {
      setSelectedStore('')
    }
  }, [allowedStores, selectedStore, setSelectedStore])

  return (
    <header className="h-14 flex items-center justify-end px-5 gap-3 flex-shrink-0 z-10 border-b border-stroke/60 bg-canvas">
      {showStoreSelector && (
        <select
          value={selectedStore}
          onChange={(e) => setSelectedStore(e.target.value)}
          aria-label="Phạm vi kho tra cứu"
          title="Giới hạn phạm vi tìm kiếm trong một kho tài liệu cụ thể"
          className="select-control filter-pill max-w-[230px]"
        >
          <option value="">Tất cả kho được phép</option>
          {allowedStores.map((store) => (
            <option key={store.code} value={store.code}>
              {store.name}
            </option>
          ))}
        </select>
      )}
      <ThemeToggle />
    </header>
  )
}

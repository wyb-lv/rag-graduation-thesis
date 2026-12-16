package com.example.fileservice.services;

import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.repositories.DocumentRepository;
import com.example.fileservice.repositories.DocumentRepository.StoredFile;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Ràng buộc: file trên SeaweedFS là nguồn gốc, văn bản OCR (cột extracted_text), chunk và vector Qdrant chỉ là dữ liệu dẫn xuất,
 * không được sống lâu hơn file. Xóa qua API đã dọn ngay (DocumentService.deleteDocument); lớp này lo các đường còn lại:
 * file bị xóa thẳng trên SeaweedFS (Filer UI, S3 client), và job DELETE gửi sang ai-service bị mất.
 * Mỗi lượt: tài liệu mất object thì xóa như xóa qua API, rồi gửi PRUNE để ai-service xóa vector không còn tài liệu nào
 * (ai-service cũng nhân đó đọc lại kho của từng tài liệu và sửa payload `kho` nào lệch với DB).
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DocumentReconciler implements ApplicationRunner {

    static final String DEFAULT_STORE = "hoc_vu";

    private final DocumentRepository documents;
    private final FileStorageService storage;
    private final DocumentService documentService;
    private final EmbedJobPublisher embedJobs;

    @Override
    public void run(ApplicationArguments args) {
        int assigned = documents.assignStoreWhereMissing(DEFAULT_STORE);
        if (assigned > 0) log.info("Đã đưa {} tài liệu chưa có kho vào kho {}", assigned, DEFAULT_STORE);
    }

    @Scheduled(initialDelayString = "${reconcile.initial-delay}", fixedDelayString = "${reconcile.interval}")
    public void reconcile() {
        // Đọc DB trước rồi mới liệt kê SeaweedFS: upload ghi object trước, dòng DB sau, nên mọi dòng đã đọc đều có object trong danh sách.
        // Làm ngược lại thì tài liệu vừa upload bị tưởng là mất file và bị xóa.
        List<StoredFile> all = documents.findAllBy();
        if (all.isEmpty()) {
            return;
        }
        Set<String> inStorage;
        try {
            inStorage = storage.listObjectNames();
        } catch (RuntimeException e) {
            log.warn("Bỏ qua lượt đối chiếu vì không liệt kê được SeaweedFS: {}", e.getMessage());
            return;
        }

        List<StoredFile> gone = all.stream().filter(d -> !inStorage.contains(d.getStoredFileName())).toList();
        if (all.size() > 1 && gone.size() == all.size()) {
            // Mất hết cùng lúc là dấu hiệu SeaweedFS bị reset (volume mới, sai bucket), không phải người dùng xóa; xóa theo là mất sạch văn bản.
            log.error("Mọi {} tài liệu đều mất object trên SeaweedFS: nghi SeaweedFS bị reset, không xóa gì cả.", all.size());
            return;
        }

        Set<Long> removed = new HashSet<>();
        for (StoredFile d : gone) {
            try {
                documentService.deleteDocument(d.getId());
                removed.add(d.getId());
                log.info("Tài liệu {} ({}) không còn trên SeaweedFS: đã xóa văn bản OCR và vector theo", d.getId(), d.getStoredFileName());
            } catch (Exception e) {
                log.warn("Chưa xóa được tài liệu {} đã mất file, lượt sau thử lại: {}", d.getId(), e.getMessage());
            }
        }

        // Đọc lại danh sách mới nhất từ DB trước khi prune để không xóa nhầm vector tài liệu vừa upload/embed song song
        List<Long> keepIds = documents.findAllBy().stream()
                .map(StoredFile::getId)
                .filter(id -> !removed.contains(id))
                .toList();
        if (!keepIds.isEmpty()) {
            embedJobs.publishPrune(keepIds);
        }
    }
}

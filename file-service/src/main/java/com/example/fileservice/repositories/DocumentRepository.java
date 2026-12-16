package com.example.fileservice.repositories;

import com.example.fileservice.entities.Document;
import com.example.fileservice.entities.OcrStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;

public interface DocumentRepository extends JpaRepository<Document, Long> {

    /** Chỉ id và tên object, không kéo theo cột văn bản OCR (rất lớn). */
    interface StoredFile {
        Long getId();

        String getStoredFileName();
    }

    List<StoredFile> findAllBy();

    // Tài liệu có từ trước khi phân kho: vào kho mà mọi role đọc được, đúng như trước đây ai cũng hỏi được
    @Transactional
    @Modifying
    @Query("update Document d set d.store = :store where d.store is null")
    int assignStoreWhereMissing(@Param("store") String store);

    @Transactional
    @Modifying
    @Query("update Document d set d.store = :store where d.id = :id")
    int updateStore(@Param("id") Long id, @Param("store") String store);

    @Query("select d.id from Document d where d.ocrStatus = com.example.fileservice.entities.OcrStatus.PENDING and (d.ocrQueuedAt is null or d.ocrQueuedAt < :staleBefore) order by d.id")
    List<Long> findIdsPendingForRecovery(@Param("staleBefore") LocalDateTime staleBefore);

    @Transactional
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("update Document d set d.ocrQueuedAt = null where d.id = :id and d.ocrQueuedAt < :staleBefore")
    int clearStaleQueued(@Param("id") Long id, @Param("staleBefore") LocalDateTime staleBefore);

    // Update đúng một cột, không save cả entity, để không ghi đè trạng thái OCR do OcrResultService đang sửa
    @Transactional
    @Modifying
    @Query("update Document d set d.ocrQueuedAt = :at where d.id = :id and d.ocrQueuedAt is null")
    int markQueued(@Param("id") Long id, @Param("at") LocalDateTime at);

    @Transactional
    @Modifying
    @Query("update Document d set d.ocrQueuedAt = null where d.id = :id")
    int clearQueued(@Param("id") Long id);

    @Transactional
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("update Document d set d.ocrStatus = com.example.fileservice.entities.OcrStatus.PROCESSING, d.ocrError = null where d.id = :id and d.ocrStatus not in (com.example.fileservice.entities.OcrStatus.COMPLETED, com.example.fileservice.entities.OcrStatus.FAILED)")
    int markProcessing(@Param("id") Long id);

    @Transactional
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("update Document d set d.ocrStatus = com.example.fileservice.entities.OcrStatus.COMPLETED, d.extractedText = :text, d.ocrError = null, d.ocrCompletedAt = :at where d.id = :id")
    int markCompleted(@Param("id") Long id, @Param("text") String text, @Param("at") LocalDateTime at);

    @Transactional
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("update Document d set d.ocrStatus = com.example.fileservice.entities.OcrStatus.FAILED, d.ocrError = :reason, d.ocrCompletedAt = :at where d.id = :id and d.ocrStatus <> com.example.fileservice.entities.OcrStatus.COMPLETED")
    int markFailed(@Param("id") Long id, @Param("reason") String reason, @Param("at") LocalDateTime at);

    @Transactional
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("update Document d set d.ocrStatus = com.example.fileservice.entities.OcrStatus.PENDING, d.ocrQueuedAt = null, d.ocrError = null where d.id = :id and (d.ocrStatus in (com.example.fileservice.entities.OcrStatus.COMPLETED, com.example.fileservice.entities.OcrStatus.FAILED) or d.ocrQueuedAt < :staleBefore or (d.ocrQueuedAt is null and d.uploadDate < :staleBefore))")
    int resetForReprocess(@Param("id") Long id, @Param("staleBefore") LocalDateTime staleBefore);
}

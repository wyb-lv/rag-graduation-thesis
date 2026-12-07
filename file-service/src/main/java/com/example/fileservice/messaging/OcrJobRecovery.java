package com.example.fileservice.messaging;

import com.example.fileservice.entities.OcrStatus;
import com.example.fileservice.repositories.DocumentRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** Gửi lại tài liệu PENDING chưa vào hàng đợi OCR (hoặc bị kẹt queued >10 phút do crash trước khi publish). */
@Slf4j
@Component
@EnableScheduling
@RequiredArgsConstructor
public class OcrJobRecovery {

    private final DocumentRepository documentRepository;
    private final OcrJobPublisher publisher;

    @Scheduled(initialDelayString = "${ocr.recovery-initial-delay}", fixedDelayString = "${ocr.recovery-interval}")
    public void republishUnqueued() {
        LocalDateTime staleBefore = LocalDateTime.now().minusMinutes(10);
        List<Long> ids = documentRepository.findIdsPendingForRecovery(staleBefore);
        for (Long id : ids) {
            documentRepository.clearStaleQueued(id, staleBefore);
            // Broker còn lỗi thì dừng, đợi lượt sau
            if (!publisher.publish(id)) return;
            log.info("Đã đưa lại tài liệu {} vào hàng đợi OCR", id);
        }
    }
}

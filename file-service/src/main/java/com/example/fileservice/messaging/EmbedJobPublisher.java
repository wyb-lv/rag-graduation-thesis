package com.example.fileservice.messaging;

import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;

import java.util.List;

import static com.example.fileservice.config.RabbitMQConfig.EMBED_EXCHANGE;
import static com.example.fileservice.config.RabbitMQConfig.EMBED_ROUTING_KEY;

/**
 * Gửi job embed sang ai-service qua RabbitMQ sau khi OCR hoàn tất.
 * <p>
 * Lỗi publish không ảnh hưởng đến trạng thái OCR: văn bản vẫn được lưu trong DB.
 * Admin có thể trigger lại bằng cách gọi POST /api/documents/{id}/embed.
 */
@Slf4j
@Component
public class EmbedJobPublisher {

    private final RabbitTemplate rabbitTemplate;

    public EmbedJobPublisher(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    /**
     * Publish job embed sau khi OCR xong.
     *
     * @param documentId ID tài liệu
     * @param source     Tên tài liệu (title)
     * @param store      Kho của tài liệu, ghi vào payload `kho`
     */
    public void publish(Long documentId, String source, String store) {
        try {
            EmbedJobMessage msg = new EmbedJobMessage(documentId, source, store, null, null);
            rabbitTemplate.convertAndSend(EMBED_EXCHANGE, EMBED_ROUTING_KEY, msg);
            log.info("Đã gửi embed job cho tài liệu {}", documentId);
        } catch (Exception e) {
            log.warn("Không gửi được embed job cho tài liệu {}: {}. Có thể embed thủ công qua POST /api/documents/{}/embed",
                    documentId, e.getMessage(), documentId);
        }
    }

    /**
     * Publish thông báo xóa vector tài liệu sang ai-service khi tài liệu bị xóa.
     *
     * @param documentId ID tài liệu cần xóa vector
     */
    public void publishDelete(Long documentId) {
        try {
            EmbedJobMessage msg = new EmbedJobMessage(documentId, null, null, null, null, "DELETE", null);
            rabbitTemplate.convertAndSend(EMBED_EXCHANGE, EMBED_ROUTING_KEY, msg);
            log.info("Đã gửi delete embed job cho tài liệu {}", documentId);
        } catch (Exception e) {
            log.warn("Không gửi được delete embed job cho tài liệu {} (lượt đối chiếu sau sẽ dọn): {}", documentId, e.getMessage());
        }
    }

    /**
     * Bảo ai-service xóa vector của mọi tài liệu không nằm trong danh sách. Job DELETE chỉ gửi một lần nên có thể mất;
     * lệnh này gửi định kỳ nên vector mồ côi nào cũng bị dọn.
     */
    public void publishPrune(List<Long> keepIds) {
        try {
            rabbitTemplate.convertAndSend(EMBED_EXCHANGE, EMBED_ROUTING_KEY,
                    new EmbedJobMessage(null, null, null, null, null, "PRUNE", keepIds));
        } catch (Exception e) {
            log.warn("Không gửi được prune embed job: {}", e.getMessage());
        }
    }
}

package com.example.fileservice.services;

import com.example.fileservice.config.Audit;
import com.example.fileservice.entities.Document;
import com.example.fileservice.entities.OcrStatus;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.messaging.OcrJobPublisher;
import com.example.fileservice.repositories.DocumentRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.io.InputStreamResource;
import org.springframework.core.io.Resource;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;

import java.io.InputStream;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

@Slf4j
@Service
public class DocumentService {

    // Định dạng ai-service OCR / đọc được (xem ai-service app/ocr/extract.py)
    private static final Set<String> SUPPORTED_EXTENSIONS = Set.of("pdf", "docx", "txt", "png", "jpg", "jpeg", "tif", "tiff", "bmp");

    private final DocumentRepository documentRepository;
    private final OcrJobPublisher ocrJobPublisher;
    private final FileStorageService fileStorage;
    private final EmbedJobPublisher embedJobPublisher;
    private final AiIndexClient aiIndex;

    public DocumentService(DocumentRepository documentRepository, OcrJobPublisher ocrJobPublisher,
                           FileStorageService fileStorage, EmbedJobPublisher embedJobPublisher, AiIndexClient aiIndex) {
        this.documentRepository = documentRepository;
        this.ocrJobPublisher = ocrJobPublisher;
        this.fileStorage = fileStorage;
        this.embedJobPublisher = embedJobPublisher;
        this.aiIndex = aiIndex;
    }

    public Document storeFile(MultipartFile file, String title, String store) throws Exception {
        if (file == null || file.isEmpty()) {
            throw new Exception("Tệp tài liệu rỗng!");
        }
        String originalFileName = sanitizeFileName(file.getOriginalFilename());

        if (!isSupported(originalFileName)) {
            throw new Exception("Chỉ hỗ trợ định dạng PDF, DOCX, TXT và ảnh (PNG, JPG, TIFF, BMP)!");
        }

        String storedFileName = UUID.randomUUID().toString() + "_" + originalFileName;
        try (InputStream in = file.getInputStream()) {
            fileStorage.store(storedFileName, in, file.getSize(), file.getContentType());
        }

        Document doc = new Document();
        doc.setTitle(title.isEmpty() ? originalFileName : (title.length() > 255 ? title.substring(0, 255) : title));
        doc.setStore(store);
        doc.setOriginalFileName(originalFileName);
        doc.setStoredFileName(storedFileName);
        doc.setContentType(file.getContentType());
        doc.setFileSize(file.getSize());
        doc.setUploadDate(LocalDateTime.now());
        doc.setOcrStatus(OcrStatus.PENDING);
        try {
            documentRepository.save(doc);
        } catch (RuntimeException e) {
            // Tránh object mồ côi trên SeaweedFS
            try {
                fileStorage.delete(storedFileName);
            } catch (RuntimeException cleanupError) {
                log.warn("Không dọn được object mồ côi {}", storedFileName, cleanupError);
            }
            throw e;
        }

        Audit.log("document.upload", "document:" + doc.getId(), "store=" + store + " file=" + originalFileName + " size=" + file.getSize());

        // RabbitMQ lỗi thì tài liệu vẫn PENDING và OcrJobRecovery gửi lại sau, upload vẫn thành công
        ocrJobPublisher.publish(doc.getId());
        return doc;
    }

    static String sanitizeFileName(String rawName) throws Exception {
        String cleaned = StringUtils.cleanPath(Objects.requireNonNull(rawName, "Thiếu tên tệp"));
        int slash = Math.max(cleaned.lastIndexOf('/'), cleaned.lastIndexOf('\\'));
        String base = slash >= 0 ? cleaned.substring(slash + 1) : cleaned;
        base = base.replaceAll("[\\p{Cntrl};]+", "_").trim();
        if (base.isEmpty() || base.equals(".") || base.equals("..")) {
            throw new Exception("Tên tệp không hợp lệ!");
        }
        // Giữ phần mở rộng và giới hạn <= 200 ký tự để UUID + "_" + tên <= 255 ký tự (VARCHAR(255))
        if (base.length() > 200) {
            int dot = base.lastIndexOf('.');
            String ext = dot > 0 ? base.substring(dot) : "";
            String stem = base.substring(0, Math.max(1, 200 - ext.length()));
            base = stem + ext;
        }
        return base;
    }

    private static boolean isSupported(String fileName) {
        int dot = fileName.lastIndexOf('.');
        return dot >= 0 && SUPPORTED_EXTENSIONS.contains(fileName.substring(dot + 1).toLowerCase(Locale.ROOT));
    }

    public void reprocessOcr(Long id) throws Exception {
        Document doc = getDocumentById(id);
        LocalDateTime staleBefore = LocalDateTime.now().minusMinutes(30);
        if (documentRepository.resetForReprocess(doc.getId(), staleBefore) == 0) {
            throw new Exception("Tài liệu đang được xử lý OCR");
        }
        Audit.log("document.reprocess-ocr", "document:" + doc.getId(), "file=" + doc.getOriginalFileName());
        ocrJobPublisher.publish(doc.getId());
    }

    /** Chuyển kho: đổi chỉ mục trước (lỗi thì không đổi gì), rồi mới ghi DB. DB là nguồn gốc, DocumentReconciler đối chiếu lại định kỳ. */
    public void changeStore(Document doc, String store) throws Exception {
        try {
            aiIndex.setStore(doc.getId(), store);
        } catch (RuntimeException e) {
            log.warn("Không đổi được kho của tài liệu {} trong chỉ mục", doc.getId(), e);
            throw new Exception("Không cập nhật được chỉ mục tìm kiếm, kho của tài liệu giữ nguyên. Thử lại sau.");
        }
        documentRepository.updateStore(doc.getId(), store);
        Audit.log("document.change-store", "document:" + doc.getId(), "store=" + doc.getStore() + "->" + store);
    }

    public List<Document> getAllDocuments() {
        return documentRepository.findAll();
    }

    public Resource loadFileAsResource(String storedFileName) throws Exception {
        return new InputStreamResource(fileStorage.open(storedFileName));
    }

    public void deleteDocument(Long id) throws Exception {
        Document doc = documentRepository.findById(id).orElseThrow(() -> new Exception("Tài liệu không tồn tại"));
        // Xóa object trước: xóa lặp lại an toàn nên bước sau lỗi thì gọi lại được
        fileStorage.delete(doc.getStoredFileName());
        documentRepository.delete(doc);
        Audit.log("document.delete", "document:" + id, "file=" + doc.getOriginalFileName());
        // Báo cho ai-service xóa vector tương ứng trong Qdrant
        embedJobPublisher.publishDelete(id);
    }

    public Document getDocumentById(Long id) throws Exception {
        return documentRepository.findById(id).orElseThrow(() -> new Exception("Tài liệu không tồn tại"));
    }
}

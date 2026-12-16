package com.example.fileservice.controllers;

import com.example.fileservice.config.Audit;
import com.example.fileservice.config.StoreAccess;
import com.example.fileservice.entities.Document;
import com.example.fileservice.entities.OcrStatus;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.services.DocumentService;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

@RestController
@RequiredArgsConstructor
public class DocumentController {

    private final DocumentService documentService;
    private final EmbedJobPublisher embedJobPublisher;

    private static Map<String, String> success(String message) {
        Map<String, String> response = new LinkedHashMap<>();
        response.put("status", "success");
        response.put("message", message);
        return response;
    }

    private static ResponseEntity<Map<String, String>> failure(String error) {
        Map<String, String> response = new LinkedHashMap<>();
        response.put("status", "error");
        response.put("error", error);
        return ResponseEntity.badRequest().body(response);
    }

    private static ResponseEntity<Map<String, String>> failure(Exception e) {
        return failure("Lỗi: " + e.getMessage());
    }

    /** Không được đọc thì báo y như không tồn tại, để không lộ là có tài liệu đó. */
    private Document readable(Long id, StoreAccess access) throws Exception {
        Document doc = documentService.getDocumentById(id);
        if (!access.canRead(doc.getStore())) throw new Exception("Tài liệu không tồn tại");
        return doc;
    }

    private Document manageable(Long id, StoreAccess access) throws Exception {
        Document doc = documentService.getDocumentById(id);
        if (!access.canManage(doc.getStore())) throw new Exception("Tài liệu không tồn tại");
        return doc;
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "ok");
    }

    @GetMapping("/api/documents")
    public ResponseEntity<List<Document>> getAllDocuments(@RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        return ResponseEntity.ok(documentService.getAllDocuments().stream().filter(d -> access.canRead(d.getStore())).toList());
    }

    @PostMapping("/api/documents/upload")
    public ResponseEntity<Map<String, String>> uploadFile(@RequestParam("file") MultipartFile file,
                                                          @RequestParam("title") String title,
                                                          @RequestParam("store") String store,
                                                          @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            if (!access.canManage(store)) return failure("Bạn không có quyền quản lý kho này");
            Document doc = documentService.storeFile(file, title, store);
            Map<String, String> response = success("Upload file thành công!");
            response.put("id", String.valueOf(doc.getId()));
            response.put("ocrStatus", doc.getOcrStatus().name());
            return ResponseEntity.ok(response);
        } catch (Exception e) {
            return failure(e);
        }
    }

    @PutMapping("/api/documents/{id}/store")
    public ResponseEntity<Map<String, String>> changeStore(@PathVariable Long id, @RequestParam("store") String store,
                                                           @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            Document doc = manageable(id, access);
            // phải quản lý cả kho đang chứa lẫn kho đích
            if (!access.canManage(store)) return failure("Bạn không có quyền quản lý kho này");
            documentService.changeStore(doc, store);
            return ResponseEntity.ok(success("Đã chuyển kho"));
        } catch (Exception e) {
            return failure(e);
        }
    }

    @DeleteMapping("/api/documents/{id}")
    public ResponseEntity<Map<String, String>> deleteFile(@PathVariable Long id,
                                                          @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            manageable(id, access);
            documentService.deleteDocument(id);
            return ResponseEntity.ok(success("Xóa file thành công!"));
        } catch (Exception e) {
            return failure(e);
        }
    }

    // Cũng là "link" để ai-service tải file về OCR
    @GetMapping("/api/documents/download/{id}")
    public ResponseEntity<Resource> downloadFile(@PathVariable Long id,
                                                 @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            Document doc = readable(id, access);
            // Tên có dấu tiếng Việt phải mã hóa (RFC 5987), nếu không Tomcat bỏ mất cả header; content_type NULL/lỗi dùng octet-stream
            MediaType type = parseMediaType(doc.getContentType());
            String disposition = ContentDisposition.attachment()
                    .filename(doc.getOriginalFileName(), StandardCharsets.UTF_8)
                    .build()
                    .toString();
            long fileSize = Objects.requireNonNull(doc.getFileSize(), "fileSize");
            Resource resource = documentService.loadFileAsResource(doc.getStoredFileName());
            return ResponseEntity.ok()
                    .contentType(type)
                    .contentLength(fileSize)
                    .header(HttpHeaders.CONTENT_DISPOSITION, disposition)
                    .body(resource);
        } catch (Exception e) {
            return ResponseEntity.notFound().build();
        }
    }

    private static MediaType parseMediaType(String raw) {
        if (raw == null || raw.isBlank()) return MediaType.APPLICATION_OCTET_STREAM;
        try {
            return MediaType.parseMediaType(raw);
        } catch (IllegalArgumentException e) {
            return MediaType.APPLICATION_OCTET_STREAM;
        }
    }

    @GetMapping("/api/documents/{id}/text")
    public ResponseEntity<Map<String, Object>> getDocumentText(@PathVariable Long id,
                                                              @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            Document doc = readable(id, access);
            Map<String, Object> response = new LinkedHashMap<>();
            response.put("id", doc.getId());
            response.put("ocrStatus", doc.getOcrStatus());
            response.put("ocrError", doc.getOcrError());
            response.put("ocrCompletedAt", doc.getOcrCompletedAt());
            response.put("text", doc.getExtractedText());
            return ResponseEntity.ok(response);
        } catch (Exception e) {
            return ResponseEntity.notFound().build();
        }
    }

    @PostMapping("/api/documents/{id}/ocr")
    public ResponseEntity<Map<String, String>> reprocessOcr(@PathVariable Long id,
                                                            @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            manageable(id, access);
            documentService.reprocessOcr(id);
            return ResponseEntity.accepted().body(success("Đã đưa tài liệu vào hàng chờ OCR"));
        } catch (Exception e) {
            return failure(e);
        }
    }

    /**
     * Trigger embed thủ công cho một tài liệu đã OCR xong.
     * Dùng khi cần re-index vào Qdrant mà không cần chạy lại OCR.
     */
    @PostMapping("/api/documents/{id}/embed")
    public ResponseEntity<Map<String, String>> triggerEmbed(@PathVariable Long id,
                                                            @RequestAttribute(StoreAccess.ATTRIBUTE) StoreAccess access) {
        try {
            Document doc = manageable(id, access);
            if (doc.getOcrStatus() != OcrStatus.COMPLETED) {
                return failure("Tài liệu chưa hoàn thành OCR (trạng thái: " + doc.getOcrStatus() + ")");
            }
            embedJobPublisher.publish(doc.getId(), doc.getTitle(), doc.getStore());
            Audit.log("document.reembed", "document:" + doc.getId(), "file=" + doc.getOriginalFileName());
            return ResponseEntity.accepted().body(success("Đã gửi yêu cầu embed tài liệu vào hàng chờ."));
        } catch (Exception e) {
            return failure(e);
        }
    }
}

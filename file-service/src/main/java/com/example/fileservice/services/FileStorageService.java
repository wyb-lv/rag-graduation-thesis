package com.example.fileservice.services;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Service;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.BucketAlreadyExistsException;
import software.amazon.awssdk.services.s3.model.BucketAlreadyOwnedByYouException;
import software.amazon.awssdk.services.s3.model.NoSuchKeyException;
import software.amazon.awssdk.services.s3.model.S3Object;

import java.io.InputStream;
import java.nio.file.NoSuchFileException;
import java.util.Set;
import java.util.stream.Collectors;

/** Lưu file upload trên SeaweedFS (qua S3 API); tên object là Document.storedFileName. */
@Slf4j
@Service
public class FileStorageService {

    private final S3Client s3;
    private final String bucket;
    private volatile boolean bucketReady;

    public FileStorageService(S3Client s3, @Value("${seaweedfs.bucket}") String bucket) {
        this.s3 = s3;
        this.bucket = bucket;
    }

    // Không bắt buộc SeaweedFS phải sẵn sàng lúc khởi động; store() sẽ thử lại việc tạo bucket
    @EventListener(ApplicationReadyEvent.class)
    public void prepareBucketOnStartup() {
        try {
            ensureBucket();
        } catch (Exception e) {
            log.warn("Chưa kết nối được SeaweedFS để chuẩn bị bucket '{}', sẽ thử lại khi upload: {}", bucket, e.toString());
        }
    }

    public void store(String objectName, InputStream in, long size, String contentType) {
        try {
            ensureBucket();
            s3.putObject(b -> b.bucket(bucket).key(objectName)
                            .contentType(contentType == null || contentType.isBlank() ? "application/octet-stream" : contentType),
                    RequestBody.fromInputStream(in, size));
        } catch (Exception e) {
            throw new StorageException("Không lưu được file lên SeaweedFS: " + objectName, e);
        }
    }

    public InputStream open(String objectName) throws NoSuchFileException {
        try {
            return s3.getObject(b -> b.bucket(bucket).key(objectName));
        } catch (NoSuchKeyException e) {
            throw new NoSuchFileException(objectName, null, "không còn trên SeaweedFS");
        } catch (Exception e) {
            throw new StorageException("Không đọc được file từ SeaweedFS: " + objectName, e);
        }
    }

    // Object không tồn tại vẫn coi là thành công
    public void delete(String objectName) {
        try {
            s3.deleteObject(b -> b.bucket(bucket).key(objectName));
        } catch (Exception e) {
            throw new StorageException("Không xóa được file trên SeaweedFS: " + objectName, e);
        }
    }

    /** Tên mọi object trong bucket. Lỗi (SeaweedFS chưa lên...) thì ném StorageException để người gọi không nhầm là bucket rỗng. */
    public Set<String> listObjectNames() {
        try {
            return s3.listObjectsV2Paginator(b -> b.bucket(bucket)).contents().stream()
                    .map(S3Object::key)
                    .collect(Collectors.toSet());
        } catch (Exception e) {
            throw new StorageException("Không liệt kê được object trên SeaweedFS", e);
        }
    }

    private void ensureBucket() {
        if (bucketReady) return;
        synchronized (this) {
            if (bucketReady) return;
            // Không dùng headBucket: SeaweedFS trả 403 (không phải 404) cho bucket chưa có
            try {
                s3.createBucket(b -> b.bucket(bucket));
                log.info("Đã tạo bucket SeaweedFS '{}'", bucket);
            } catch (BucketAlreadyOwnedByYouException | BucketAlreadyExistsException e) {
                // bucket đã có: bình thường
            }
            bucketReady = true;
        }
    }
}

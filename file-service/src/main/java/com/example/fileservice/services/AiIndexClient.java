package com.example.fileservice.services;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.Map;

/** Gọi ai-service đồng bộ khi đổi kho của tài liệu: quyền đọc nằm trong payload `kho` của Qdrant nên phải đổi ngay, không qua hàng đợi. */
@Component
public class AiIndexClient {

    private final RestClient http;
    private final String token;

    public AiIndexClient(@Value("${ai.service-url}") String url, @Value("${internal.token:}") String token) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        factory.setReadTimeout(Duration.ofSeconds(15));
        this.http = RestClient.builder().baseUrl(url).requestFactory(factory).build();
        this.token = token;
    }

    /** Ném RestClientException nếu ai-service không cập nhật được. */
    public void setStore(long documentId, String store) {
        http.put().uri("/embed/{id}/kho", documentId).header("X-Internal-Token", token)
                .body(Map.of("kho", store)).retrieve().toBodilessEntity();
    }
}

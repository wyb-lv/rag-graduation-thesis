package com.example.fileservice.config;

import jakarta.servlet.http.HttpServletRequest;

import java.util.Arrays;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * Kho người gọi được đọc / quản lý, lấy từ header đã kiểm chữ ký (DocumentAccessInterceptor đặt vào request).
 * `internal` = ai-service gọi bằng X-Internal-Token (chỉ GET), không giới hạn theo kho.
 */
public record StoreAccess(Set<String> read, Set<String> manage, boolean internal) {

    public static final String ATTRIBUTE = "storeAccess";
    static final StoreAccess INTERNAL = new StoreAccess(Set.of(), Set.of(), true);

    static StoreAccess from(HttpServletRequest request) {
        return new StoreAccess(codes(request.getHeader("X-User-Stores")), codes(request.getHeader("X-User-Manage-Stores")), false);
    }

    private static Set<String> codes(String header) {
        return header == null ? Set.of() : Arrays.stream(header.split(",")).filter(s -> !s.isBlank()).collect(Collectors.toSet());
    }

    public boolean canRead(String store) {
        return internal || canManage(store) || (store != null && read.contains(store));
    }

    public boolean canManage(String store) {
        return internal || (store != null && manage.contains(store));
    }
}

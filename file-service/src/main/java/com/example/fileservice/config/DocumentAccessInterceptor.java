package com.example.fileservice.config;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.HandlerInterceptor;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

/**
 * /api/documents/** chỉ nhận hai loại người gọi: (1) người dùng qua api-gateway, mang danh tính có chữ ký hợp lệ (GatewayIdentity),
 * (2) ai-service tải tệp / văn bản OCR (chỉ GET) bằng X-Internal-Token. Còn lại 401, kể cả khi tự đặt header X-User-*.
 * Gateway chỉ cho ADMIN hoặc người có quyền MANAGE vào đây (RoleAccessPolicy); quyền theo từng kho do DocumentController kiểm bằng StoreAccess. Sau khi qua, người gọi được đưa vào MDC để Audit ghi đúng người thực hiện.
 * Không dùng Spring Security: theo ranh giới của hệ thống, chỉ auth-service có nó.
 */
public class DocumentAccessInterceptor implements HandlerInterceptor {

    private static final String[] MDC_KEYS = {"requestUser", "requestUserId", "requestId"};

    private final GatewayIdentity identity;
    private final byte[] internalToken;

    public DocumentAccessInterceptor(GatewayIdentity identity, String internalToken) {
        this.identity = identity;
        this.internalToken = internalToken == null ? new byte[0] : internalToken.getBytes(StandardCharsets.UTF_8);
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if (identity.verify(request)) {
            request.setAttribute(StoreAccess.ATTRIBUTE, StoreAccess.from(request));
            MDC.put("requestUser", GatewayIdentity.userName(request));
            MDC.put("requestUserId", request.getHeader("X-User-Id"));
            String requestId = request.getHeader("X-Request-Id");
            if (requestId != null) MDC.put("requestId", requestId);
            return true;
        }
        if ("GET".equals(request.getMethod()) && internalTokenMatches(request.getHeader(InternalAccessInterceptor.HEADER))) {
            request.setAttribute(StoreAccess.ATTRIBUTE, StoreAccess.INTERNAL);
            MDC.put("requestUser", "internal");
            return true;
        }
        throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Missing or invalid identity (call through the gateway)");
    }

    private boolean internalTokenMatches(String given) {
        return internalToken.length > 0 && given != null
                && MessageDigest.isEqual(internalToken, given.getBytes(StandardCharsets.UTF_8));
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response, Object handler, Exception ex) {
        for (String key : MDC_KEYS) MDC.remove(key);
    }
}

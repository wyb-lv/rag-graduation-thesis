package com.example.accountservice.config;

import com.example.accountservice.controller.SelfService;
import com.example.accountservice.entity.UserRole;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * /api/accounts/** chỉ cho ADMIN, trừ các API đánh dấu @SelfService (mọi người dùng đã đăng nhập).
 * Danh tính lấy từ header X-User-* do api-gateway gắn sau khi auth-service xác thực token (đúng is_active + token_version) và
 * phải kèm chữ ký hợp lệ (xem GatewayIdentity), nên gọi thẳng vào dịch vụ với header tự đặt sẽ bị 401. auth-service không đi qua đây mà gọi gRPC.
 * Quyết định theo handler Spring đã khớp (không tự so khớp URL nên không lệch với routing); đường dẫn lạ (404) không có
 * @SelfService nên cũng bị chặn mặc định. Sau khi qua, người gọi được đưa vào MDC để Audit ghi đúng người thực hiện.
 */
public class AccountAccessInterceptor implements HandlerInterceptor {

    private static final String[] MDC_KEYS = {"requestUser", "requestUserId", "requestId"};

    private final GatewayIdentity identity;

    public AccountAccessInterceptor(GatewayIdentity identity) {
        this.identity = identity;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if (!identity.verify(request)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Missing or invalid identity (call through the gateway)");
        }
        String role = request.getHeader("X-User-Role");
        boolean selfService = handler instanceof HandlerMethod method && method.hasMethodAnnotation(SelfService.class);
        if (!selfService && !UserRole.ADMIN.name().equals(role)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Admin only");
        }
        MDC.put("requestUser", GatewayIdentity.userName(request));
        MDC.put("requestUserId", request.getHeader("X-User-Id"));
        String requestId = request.getHeader("X-Request-Id");
        if (requestId != null) MDC.put("requestId", requestId);
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response, Object handler, Exception ex) {
        for (String key : MDC_KEYS) MDC.remove(key);
    }
}

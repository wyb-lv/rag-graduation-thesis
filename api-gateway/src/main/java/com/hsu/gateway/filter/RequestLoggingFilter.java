package com.hsu.gateway.filter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

/**
 * Gán request ID và ghi access log để dễ trace lỗi qua nhiều service.
 */
@Slf4j
@Component
@Order(2)
public class RequestLoggingFilter extends OncePerRequestFilter {

    static final String REQUEST_ID_ATTRIBUTE = "gateway.requestId";

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        String requestId = UUID.randomUUID().toString().substring(0, 8).toUpperCase();
        long start = System.currentTimeMillis();

        // Gắn request ID vào header để downstream service có thể log theo
        response.setHeader("X-Request-Id", requestId);
        request.setAttribute(REQUEST_ID_ATTRIBUTE, requestId);

        try {
            chain.doFilter(request, response);
        } finally {
            long ms = System.currentTimeMillis() - start;
            // JwtAuthFilter (chạy sau) đặt tên người dùng vào request gốc; yêu cầu công khai hoặc bị từ chối ở bước token thì không có
            Object user = request.getAttribute(JwtAuthFilter.USER_ATTRIBUTE);
            log.info("[{}] {} {} → {} ({}ms) user={}",
                    requestId,
                    request.getMethod(),
                    request.getRequestURI(),
                    response.getStatus(),
                    ms,
                    user != null ? user : "-");
        }
    }
}

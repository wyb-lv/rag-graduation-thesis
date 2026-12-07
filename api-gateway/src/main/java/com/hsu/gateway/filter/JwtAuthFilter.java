package com.hsu.gateway.filter;

import com.example.authservice.grpc.TokenValidationRequest;
import com.example.authservice.grpc.TokenValidationResponse;
import com.example.authservice.grpc.TokenValidationServiceGrpc.TokenValidationServiceBlockingStub;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import net.devh.boot.grpc.client.inject.GrpcClient;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.*;
import java.util.concurrent.TimeUnit;

@Slf4j
@Component
@Order(3) // Chạy sau RequestLoggingFilter (@Order(2))
public class JwtAuthFilter extends OncePerRequestFilter {

    @GrpcClient("auth-service")
    private TokenValidationServiceBlockingStub tokenValidationStub;

    private static final long GRPC_DEADLINE_SECONDS = 3L;
    private static final Set<String> IDENTITY_HEADERS = Set.of(
            "x-user-id", "x-user-name", "x-user-role", "x-department-id"
    );

    // Danh sách các URL công khai không cần kiểm tra Token
    private static final List<String> PUBLIC_PATHS = List.of(
            "/api/auth/login",
            "/api/auth/refresh",
            "/api/auth/logout",
            "/api/ai/health",
            "/health",
            "/actuator/health",
            // Swagger UI của gateway (trang, webjar và tài liệu OpenAPI), xem com.hsu.gateway.docs
            "/swagger-ui",
            "/swagger-ui.html",
            "/webjars",
            "/v3/api-docs"
    );

    /** Đường dẫn không cần token (khớp chính xác hoặc theo ranh giới segment '/'). */
    public static boolean isPublic(String path) {
        if (path == null) return false;
        return PUBLIC_PATHS.stream().anyMatch(p -> path.equals(p) || path.startsWith(p + "/"));
    }

    private static boolean isCorsPreflight(HttpServletRequest request) {
        return "OPTIONS".equalsIgnoreCase(request.getMethod())
                && request.getHeader("Origin") != null
                && request.getHeader("Access-Control-Request-Method") != null;
    }

    private static boolean isIdentityHeader(String name) {
        return name != null && IDENTITY_HEADERS.contains(name.toLowerCase(Locale.ROOT));
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        String path = request.getRequestURI();

        // Chỉ bỏ qua các path công khai hoặc preflight CORS hợp lệ; luôn gỡ bỏ header X-User-* giả từ client
        if (isCorsPreflight(request) || isPublic(path)) {
            chain.doFilter(new HeaderMapRequestWrapper(request), response);
            return;
        }

        // Kiểm tra Header Authorization
        String authHeader = request.getHeader("Authorization");
        if (authHeader == null || !authHeader.startsWith("Bearer ")) {
            rejectUnauthorized(response, "Miss or wrong Authorization Header (Bearer <token>) Header format");
            return;
        }

        String token = authHeader.substring(7).trim();

        // Gọi gRPC sang auth-service (kèm deadline tránh treo vô hạn nếu auth-service đơ)
        try {
            var stub = tokenValidationStub.withDeadlineAfter(GRPC_DEADLINE_SECONDS, TimeUnit.SECONDS);
            TokenValidationResponse validationResponse = (stub != null ? stub : tokenValidationStub).validateToken(
                    TokenValidationRequest.newBuilder().setToken(token).build()
            );

            if (!validationResponse.getIsValid()) {
                rejectUnauthorized(response, validationResponse.getErrorMessage());
                return;
            }

            // Phân quyền theo role: ADMIN dùng mọi API, role khác chỉ hỏi đáp AI (xem RoleAccessPolicy)
            if (!RoleAccessPolicy.permits(validationResponse.getRole(), path)) {
                log.warn("RBAC: '{}' (role '{}') bị chặn {} {}", validationResponse.getUsername(), validationResponse.getRole(), request.getMethod(), path);
                reject(response, HttpServletResponse.SC_FORBIDDEN, "Forbidden", "Tài khoản của bạn không có quyền sử dụng chức năng này.");
                return;
            }

            // Token hợp lệ -> Chèn thêm Header danh tính (X-User-*) để các service phía sau sử dụng
            HeaderMapRequestWrapper requestWrapper = new HeaderMapRequestWrapper(request);
            requestWrapper.addHeader("X-User-Id", String.valueOf(validationResponse.getUserId()));
            requestWrapper.addHeader("X-User-Name", validationResponse.getUsername());
            requestWrapper.addHeader("X-User-Role", validationResponse.getRole());
            requestWrapper.addHeader("X-Department-Id", String.valueOf(validationResponse.getDepartmentId()));

            chain.doFilter(requestWrapper, response);

        } catch (Exception e) {
            log.error("Lỗi khi kết nối gRPC tới auth-service: {}", e.getMessage());
            response.setStatus(HttpServletResponse.SC_SERVICE_UNAVAILABLE);
            response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"error\":\"Service Unavailable\",\"message\":\"Dịch vụ xác thực không khả dụng, vui lòng thử lại sau.\"}");
        }
    }

    private void rejectUnauthorized(HttpServletResponse response, String message) throws IOException {
        reject(response, HttpServletResponse.SC_UNAUTHORIZED, "Unauthorized", message != null ? message : "Unauthorized");
    }

    private void reject(HttpServletResponse response, int status, String error, String message) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write(String.format("{\"error\":\"%s\",\"message\":\"%s\"}", error, escapeJson(message)));
    }

    private static String escapeJson(String input) {
        if (input == null) return "";
        StringBuilder sb = new StringBuilder();
        for (char c : input.toCharArray()) {
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\b' -> sb.append("\\b");
                case '\f' -> sb.append("\\f");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> {
                    if (c < ' ') {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
                }
            }
        }
        return sb.toString();
    }

    // Lớp bọc request để thêm Header tùy biến chuyển tiếp cho downstream service
    private static class HeaderMapRequestWrapper extends HttpServletRequestWrapper {
        // Dùng CASE_INSENSITIVE_ORDER để không phân biệt hoa/thường và chống client giả mạo header X-User-*
        private final Map<String, String> customHeaders = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
        public HeaderMapRequestWrapper(HttpServletRequest request) {
            super(request);
        }
        public void addHeader(String name, String value) {
            customHeaders.put(name, value);
        }
        @Override
        public String getHeader(String name) {
            if (customHeaders.containsKey(name)) return customHeaders.get(name);
            return isIdentityHeader(name) ? null : super.getHeader(name);
        }
        @Override
        public Enumeration<String> getHeaders(String name) {
            if (customHeaders.containsKey(name)) {
                return Collections.enumeration(List.of(customHeaders.get(name)));
            }
            return isIdentityHeader(name) ? Collections.emptyEnumeration() : super.getHeaders(name);
        }
        @Override
        public Enumeration<String> getHeaderNames() {
            Set<String> set = new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
            Enumeration<String> e = super.getHeaderNames();
            while (e.hasMoreElements()) {
                String h = e.nextElement();
                if (!isIdentityHeader(h)) {
                    set.add(h);
                }
            }
            set.addAll(customHeaders.keySet());
            return Collections.enumeration(set);
        }
    }
}
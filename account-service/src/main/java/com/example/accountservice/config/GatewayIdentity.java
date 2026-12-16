package com.example.accountservice.config;

import jakarta.servlet.http.HttpServletRequest;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.HexFormat;

/**
 * Kiểm chữ ký danh tính do api-gateway gắn (X-User-Id/Name/Role, X-Department-Id, X-User-Stores, X-User-Manage-Stores, X-User-Cohort,
 * X-User-Ts, X-User-Sig; X-User-Name là percent-encoding UTF-8; danh sách kho phân cách bằng dấu phẩy).
 * Chữ ký là HMAC-SHA256 với khóa IDENTITY_SIGNING_KEY dùng chung với gateway, trên
 * "id \n username \n role \n departmentId \n stores \n manageStores \n cohort \n ts" (header vắng = chuỗi rỗng).
 * Nhờ vậy header X-User-* do ai đó tự đặt khi gọi thẳng vào dịch vụ bị từ chối. Chưa cấu hình khóa thì từ chối tất cả (đóng mặc định).
 * Giới hạn: khóa đối xứng nên dịch vụ nào có khóa cũng ký được; chữ ký chưa gắn với đường dẫn nên bắt được thì phát lại được trong MAX_SKEW_SECONDS.
 */
public final class GatewayIdentity {

    public static final long MAX_SKEW_SECONDS = 30;

    private final byte[] key;

    public GatewayIdentity(String key) {
        this.key = key == null ? new byte[0] : key.getBytes(StandardCharsets.UTF_8);
    }

    public boolean verify(HttpServletRequest request) {
        return verify(request, System.currentTimeMillis() / 1000);
    }

    boolean verify(HttpServletRequest request, long nowSeconds) {
        String id = request.getHeader("X-User-Id");
        String name = request.getHeader("X-User-Name");
        String role = request.getHeader("X-User-Role");
        String dept = request.getHeader("X-Department-Id");
        String tsHeader = request.getHeader("X-User-Ts");
        String sig = request.getHeader("X-User-Sig");
        if (key.length == 0 || id == null || name == null || role == null || dept == null || tsHeader == null || sig == null) {
            return false;
        }
        long ts;
        try {
            ts = Long.parseLong(tsHeader);
        } catch (NumberFormatException e) {
            return false;
        }
        if (Math.abs(nowSeconds - ts) > MAX_SKEW_SECONDS) return false;
        String expected = sign(key, id, name, role, dept, header(request, "X-User-Stores"),
                header(request, "X-User-Manage-Stores"), header(request, "X-User-Cohort"), ts);
        return MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8),
                sig.getBytes(StandardCharsets.UTF_8));
    }

    private static String header(HttpServletRequest request, String name) {
        String value = request.getHeader(name);
        return value == null ? "" : value;
    }

    /** Tên người dùng đọc từ header X-User-Name (gateway gửi dạng percent-encoding UTF-8 vì header chỉ an toàn với ASCII). */
    public static String userName(HttpServletRequest request) {
        return URLDecoder.decode(request.getHeader("X-User-Name"), StandardCharsets.UTF_8);
    }

    /** Dùng trong test để dựng header giống gateway. */
    public static String sign(String key, String id, String name, String role, String dept, long ts) {
        return sign(key, id, name, role, dept, "", "", "", ts);
    }

    public static String sign(String key, String id, String name, String role, String dept,
                              String stores, String manageStores, String cohort, long ts) {
        return sign(key.getBytes(StandardCharsets.UTF_8), id, name, role, dept, stores, manageStores, cohort, ts);
    }

    private static String sign(byte[] key, String id, String name, String role, String dept,
                               String stores, String manageStores, String cohort, long ts) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            String payload = String.join("\n", id, name, role, dept, stores, manageStores, cohort, Long.toString(ts));
            return HexFormat.of().formatHex(mac.doFinal(payload.getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Không ký được danh tính", e);
        }
    }
}

package com.hsu.gateway.filter;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.HexFormat;

/**
 * Chữ ký HMAC-SHA256 trên danh tính gateway gắn vào header (X-User-Id/Name/Role, X-Department-Id, X-User-Stores,
 * X-User-Manage-Stores, X-User-Cohort) cùng thời điểm ký.
 * Dịch vụ phía sau (account-service, file-service, ai-service) dùng chung khóa IDENTITY_SIGNING_KEY để kiểm:
 * ai gọi thẳng vào dịch vụ mà tự đặt header X-User-* thì không có chữ ký đúng. Định dạng chuỗi ký phải khớp ba bên kiểm:
 * id \n username \n role \n departmentId \n stores \n manageStores \n cohort \n ts (ts = giây Unix, header X-User-Ts), chữ ký là hex thường trong X-User-Sig.
 */
final class IdentitySignature {

    private IdentitySignature() {}

    static String sign(String key, String userId, String username, String role, String departmentId,
                       String stores, String manageStores, String cohort, long ts) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            String payload = String.join("\n", userId, username, role, departmentId, stores, manageStores, cohort, Long.toString(ts));
            return HexFormat.of().formatHex(mac.doFinal(payload.getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Không ký được danh tính", e);
        }
    }
}

package com.example.accountservice.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;

/**
 * Nhật ký thao tác quan trọng: một dòng cho mỗi thao tác đã thành công, ghi bằng logger tên "AUDIT".
 * Người thực hiện lấy từ MDC (interceptor đặt từ danh tính đã kiểm chữ ký; khóa MDC KHÔNG được trùng tên key-value actor/actorId, nếu không JSON log bỏ cả dòng); ngoài yêu cầu HTTP thì là "system".
 * KHÔNG đưa mật khẩu, hash hay token vào `detail`.
 */
public final class Audit {

    private static final Logger LOG = LoggerFactory.getLogger("AUDIT");

    private Audit() {}

    public static void log(String action, String target, String detail) {
        String actor = MDC.get("requestUser");
        LOG.atInfo()
                .addKeyValue("action", action)
                .addKeyValue("actor", actor != null ? actor : "system")
                .addKeyValue("actorId", MDC.get("requestUserId"))
                .addKeyValue("target", target)
                .addKeyValue("detail", detail)
                .log("{} {} {} by {}", action, target, detail, actor != null ? actor : "system");
    }
}

package com.example.authservice.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Nhật ký sự kiện xác thực: một dòng cho mỗi sự kiện, ghi bằng logger tên "AUDIT".
 * Các đường /api/auth/** là công khai nên chưa có danh tính đã kiểm; người thực hiện là username khách gõ vào (đã làm sạch và cắt ngắn)
 * hoặc id tài khoản. KHÔNG đưa mật khẩu hay token vào `detail`.
 */
final class Audit {

    private static final Logger LOG = LoggerFactory.getLogger("AUDIT");
    private static final int MAX_ACTOR = 64;

    private Audit() {}

    static void log(String action, String actor, String detail) {
        String who = clean(actor);
        LOG.atInfo()
                .addKeyValue("action", action)
                .addKeyValue("actor", who)
                .addKeyValue("detail", detail)
                .log("{} {} {}", action, who, detail);
    }

    // Username do client gửi nên không tin: bỏ ký tự điều khiển (chống chèn dòng log giả) và cắt ngắn
    private static String clean(String actor) {
        if (actor == null) return "-";
        String s = actor.replaceAll("\\p{Cntrl}", "_");
        return s.length() > MAX_ACTOR ? s.substring(0, MAX_ACTOR) : s;
    }
}

package com.hsu.gateway.filter;

import java.util.List;
import java.util.regex.Pattern;

/**
 * Phân quyền (RBAC) tại gateway, dựng theo quan hệ kế thừa của tác nhân ở Hình 3.1 trong báo cáo: User là lớp trừu tượng giữ các ca sử dụng
 * chung, Staff, Lecturer, Student và Admin kế thừa nó. Role khác ADMIN chỉ được hỏi đáp AI (chat, giọng nói, lịch sử hội thoại) và tự xem /
 * đổi thông tin, mật khẩu của chính mình; mọi đường dẫn khác bị từ chối mặc định. Ngoại lệ: người có quyền MANAGE ít nhất một kho được vào
 * /api/documents/**, còn kho nào được làm gì do file-service kiểm theo từng tài liệu.
 * Chỉ nhận ký tự [A-Za-z0-9_/-] trong đường dẫn nên không lách được bằng "..", "%2e", ";"...
 * Thêm endpoint hỏi đáp mới ở ai-service thì phải thêm vào User.PATHS, nếu không sẽ nhận 403.
 */
final class RoleAccessPolicy {

    /** Tác nhân trừu tượng User: Log in, Change Password, Log out, Chat with AI, Manage Conversations. Không ứng với role nào. */
    abstract static class User {
        private static final List<Pattern> PATHS = List.of(
                Pattern.compile("/api/ai/(ask|ask/stream|ask/voice/stream|stt|tts|conversations)"),
                Pattern.compile("/api/ai/conversations/[A-Za-z0-9_-]+"),
                Pattern.compile("/api/ai/call/[a-z]+"),
                // account-service tự khóa các endpoint này về đúng tài khoản trong token
                Pattern.compile("/api/accounts/me(/[a-z-]+)?")
        );

        private static final Pattern DOCUMENT_PATHS = Pattern.compile("/api/documents(/[A-Za-z0-9_-]+)*");

        boolean permits(String path, boolean managesStore) {
            if (path == null) return false;
            if (managesStore && DOCUMENT_PATHS.matcher(path).matches()) return true;
            return PATHS.stream().anyMatch(p -> p.matcher(path).matches());
        }
    }

    /** Chỉ có các ca của User; khác nhau ở kho được đọc, nằm trong bảng role_store_grant của account-service. */
    static final class Staff extends User {
    }

    static final class Lecturer extends User {
    }

    static final class Student extends User {
    }

    /** Có thêm File Management và Account Management, nên dùng mọi API. */
    static final class Admin extends User {
        @Override
        boolean permits(String path, boolean managesStore) {
            return true;
        }
    }

    private static final User ADMIN = new Admin();
    private static final User STAFF = new Staff();
    private static final User LECTURER = new Lecturer();
    private static final User STUDENT = new Student();

    private RoleAccessPolicy() {
    }

    static boolean permits(String role, String path, boolean managesStore) {
        return of(role).permits(path, managesStore);
    }

    /** Role lạ hoặc thiếu bị xử lý như Student (ít quyền nhất), không bao giờ như Admin. */
    private static User of(String role) {
        if (role == null) return STUDENT;
        return switch (role) {
            case "ADMIN" -> ADMIN;
            case "STAFF" -> STAFF;
            case "LECTURER" -> LECTURER;
            default -> STUDENT;
        };
    }
}

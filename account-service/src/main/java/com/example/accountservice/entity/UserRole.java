package com.example.accountservice.entity;

/** ADMIN dùng mọi API và mọi kho; ba role còn lại chỉ hỏi đáp, đọc những kho được cấp trong bảng role_store_grant.
 * Quan hệ kế thừa từ tác nhân trừu tượng User ở Hình 3.1 của báo cáo nằm ở RoleAccessPolicy của api-gateway. */
public enum UserRole {
    ADMIN,
    STAFF,
    LECTURER,
    STUDENT
}

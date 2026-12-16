package com.example.accountservice.entity;

/** ADMIN dùng mọi API và mọi kho; ba role còn lại chỉ hỏi đáp, đọc những kho được cấp trong bảng role_store_grant. */
public enum UserRole {
    ADMIN,
    STAFF,
    LECTURER,
    STUDENT
}

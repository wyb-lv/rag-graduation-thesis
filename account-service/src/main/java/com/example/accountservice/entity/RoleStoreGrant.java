package com.example.accountservice.entity;

import jakarta.persistence.*;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.io.Serializable;

/** Một dòng = role được READ (hỏi đáp) hoặc MANAGE (upload, xóa, embed lại) một kho. Đổi quyền: sửa bảng này, có hiệu lực ngay. */
@Entity
@Table(name = "role_store_grant")
@Getter
@NoArgsConstructor
@AllArgsConstructor
public class RoleStoreGrant {

    public enum Permission { READ, MANAGE }

    @Embeddable
    public record Key(@Enumerated(EnumType.STRING) @Column(length = 20) UserRole role,
                      @Column(length = 50) String store,
                      @Enumerated(EnumType.STRING) @Column(length = 10) Permission permission) implements Serializable {
    }

    @EmbeddedId
    private Key key;
}

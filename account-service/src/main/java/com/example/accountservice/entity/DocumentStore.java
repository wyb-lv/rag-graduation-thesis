package com.example.accountservice.entity;

import jakarta.persistence.*;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Kho tài liệu. Mỗi tài liệu (file-service) thuộc đúng một kho; `code` là giá trị payload `kho` trong Qdrant. */
@Entity
@Table(name = "document_store")
@Getter
@NoArgsConstructor
@AllArgsConstructor
public class DocumentStore {
    @Id
    @Column(length = 50)
    private String code;

    @Column(nullable = false, length = 100)
    private String name;
}

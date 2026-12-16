package com.example.accountservice.repository;

import com.example.accountservice.entity.DocumentStore;
import org.springframework.data.jpa.repository.JpaRepository;

public interface DocumentStoreRepository extends JpaRepository<DocumentStore, String> {
}

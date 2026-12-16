package com.example.accountservice.repository;

import com.example.accountservice.entity.RoleStoreGrant;
import com.example.accountservice.entity.UserRole;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface RoleStoreGrantRepository extends JpaRepository<RoleStoreGrant, RoleStoreGrant.Key> {
    List<RoleStoreGrant> findByKeyRole(UserRole role);
}

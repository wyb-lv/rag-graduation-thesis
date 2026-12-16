package com.example.accountservice.config;

import com.example.accountservice.entity.DocumentStore;
import com.example.accountservice.entity.RoleStoreGrant;
import com.example.accountservice.entity.RoleStoreGrant.Permission;
import com.example.accountservice.entity.UserRole;
import com.example.accountservice.repository.DocumentStoreRepository;
import com.example.accountservice.repository.RoleStoreGrantRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.CommandLineRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

/**
 * Chạy mỗi lần khởi động, trước DataSeeder: (1) đổi role USER của bản cũ thành STUDENT (ít quyền nhất), bỏ check constraint cũ vì
 * ddl-auto=update không sửa constraint; (2) tạo 4 kho; (3) bảng quyền còn trống thì ghi quyền mặc định (đã sửa thì giữ nguyên).
 */
@Slf4j
@Component
@Order(0)
@RequiredArgsConstructor
public class RoleStoreSetup implements CommandLineRunner {

    private static final List<DocumentStore> STORES = List.of(
            new DocumentStore("hoc_vu", "Học vụ"),
            new DocumentStore("nghien_cuu", "Nghiên cứu"),
            new DocumentStore("giang_vien_nhan_su", "Giảng viên, nhân sự"),
            new DocumentStore("nghiep_vu_noi_bo", "Nghiệp vụ nội bộ"));

    private final JdbcTemplate jdbc;
    private final DocumentStoreRepository stores;
    private final RoleStoreGrantRepository grants;

    @Override
    public void run(String... args) {
        jdbc.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check");
        int migrated = jdbc.update("UPDATE users SET role = 'STUDENT' WHERE CAST(role AS VARCHAR(20)) = 'USER'");
        if (migrated > 0) log.info("Đã đổi {} tài khoản role USER sang STUDENT, ADMIN đổi lại role đúng nếu cần", migrated);
        stores.saveAll(STORES);
        if (grants.count() == 0) grants.saveAll(defaultGrants());
    }

    static List<RoleStoreGrant> defaultGrants() {
        List<RoleStoreGrant> all = new ArrayList<>();
        read(all, UserRole.STUDENT, "hoc_vu", "nghien_cuu");
        read(all, UserRole.LECTURER, "hoc_vu", "nghien_cuu", "giang_vien_nhan_su");
        read(all, UserRole.STAFF, "hoc_vu", "nghien_cuu", "giang_vien_nhan_su", "nghiep_vu_noi_bo");
        for (DocumentStore store : STORES) {
            read(all, UserRole.ADMIN, store.getCode());
            all.add(new RoleStoreGrant(new RoleStoreGrant.Key(UserRole.ADMIN, store.getCode(), Permission.MANAGE)));
        }
        return all;
    }

    private static void read(List<RoleStoreGrant> out, UserRole role, String... codes) {
        for (String code : codes) out.add(new RoleStoreGrant(new RoleStoreGrant.Key(role, code, Permission.READ)));
    }
}

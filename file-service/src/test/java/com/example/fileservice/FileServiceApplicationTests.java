package com.example.fileservice;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;

// Cần Postgres của compose; mật khẩu nằm trong .env ở gốc repo nên tự đọc (không có .env thì dùng mặc định trong application.yaml)
@SpringBootTest(properties = {
        "spring.config.import=optional:file:../.env[.properties]",
        "spring.datasource.username=${POSTGRES_USER:file_service}",
        "spring.datasource.password=${POSTGRES_PASSWORD:secret}"
})
class FileServiceApplicationTests {

    @Test
    void contextLoads() {
    }

}

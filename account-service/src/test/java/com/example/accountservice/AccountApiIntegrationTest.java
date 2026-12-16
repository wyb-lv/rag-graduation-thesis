package com.example.accountservice;

import com.example.accountservice.client.PasswordClient;
import com.example.accountservice.config.GatewayIdentity;
import com.example.accountservice.entity.User;
import com.example.accountservice.entity.UserRole;
import com.example.accountservice.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** Chạy toàn bộ stack (filter Admin → controller → service → JPA/H2). Header X-User-* và chữ ký giả lập những gì gateway gắn. */
@SpringBootTest
@AutoConfigureMockMvc
class AccountApiIntegrationTest {
    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    // auth-service (băm mật khẩu) được giả: "enc(x)" là hash của mật khẩu x
    @MockitoBean PasswordClient passwords;

    long adminId;

    @BeforeEach
    void seed() {
        when(passwords.encode(anyString())).thenAnswer(i -> "enc(" + i.getArgument(0) + ")");
        when(passwords.matches(anyString(), anyString())).thenAnswer(i -> ("enc(" + i.getArgument(0) + ")").equals(i.getArgument(1)));
        users.deleteAll();
        adminId = users.save(user("admin", "admin@hsu.edu.vn", 1L, UserRole.ADMIN, true)).getId();
    }

    private User user(String username, String email, long dept, UserRole role, boolean active) {
        return User.builder().username(username).email(email).passwordHash("enc(Old@12345)")
                .departmentId(dept).role(role).isActive(active).build();
    }

    static final String KEY = "test-signing-key";

    /** Gắn danh tính như gateway sau khi xác thực token, kèm chữ ký. */
    private static MockHttpServletRequestBuilder as(String role, long userId, MockHttpServletRequestBuilder b) {
        return signed(role, userId, System.currentTimeMillis() / 1000, KEY, b);
    }

    private static MockHttpServletRequestBuilder signed(String role, long userId, long ts, String key, MockHttpServletRequestBuilder b) {
        String name = role.toLowerCase() + userId;
        return b.header("X-User-Id", userId).header("X-User-Name", name).header("X-User-Role", role).header("X-Department-Id", "1")
                .header("X-User-Ts", ts).header("X-User-Sig", GatewayIdentity.sign(key, Long.toString(userId), name, role, "1", ts))
                .contentType(MediaType.APPLICATION_JSON);
    }

    private MockHttpServletRequestBuilder asAdmin(MockHttpServletRequestBuilder b) {
        return as("ADMIN", adminId, b);
    }

    private static String createBody(String username, String email) {
        return """
                {"username":"%s","email":"%s","departmentId":2,"position":"Giảng viên","role":"STUDENT","tempPassword":"Temp@1234"}
                """.formatted(username, email);
    }

    @Test
    void openApi_documentsEveryAccountOperation() throws Exception {
        mvc.perform(get("/v3/api-docs"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.paths['/api/accounts'].get").exists())
                .andExpect(jsonPath("$.paths['/api/accounts'].post").exists())
                .andExpect(jsonPath("$.paths['/api/accounts/{id}'].put").exists())
                .andExpect(jsonPath("$.paths['/api/accounts/{id}/status'].patch").exists())
                .andExpect(jsonPath("$.paths['/api/accounts/{id}/reset-password'].post").exists());
    }

    // ── Chỉ Admin ──────────────────────────────────────────────────────────────

    @Test
    void withoutIdentity_401() throws Exception {
        mvc.perform(get("/api/accounts")).andExpect(status().isUnauthorized());
    }

    @Test
    void nonAdminRoles_403_onEveryEndpoint() throws Exception {
        for (String role : new String[]{"STUDENT"}) {
            for (var req : new MockHttpServletRequestBuilder[]{
                    get("/api/accounts"),
                    post("/api/accounts").content(createBody("x", "x@hsu.edu.vn")),
                    put("/api/accounts/1").content("{}"),
                    patch("/api/accounts/1/status").content("{\"active\":false}"),
                    post("/api/accounts/1/reset-password").content("{\"tempPassword\":\"Temp@1234\"}")}) {
                mvc.perform(as(role, 5, req))
                        .andExpect(status().isForbidden());
            }
        }
    }

    @Test
    void pathVariantsWithoutIdentityNeverReachTheControllers() throws Exception {
        for (String path : new String[]{"/api/accounts/", "/api/accounts;x=1", "//api/accounts", "/api/accounts/me/", "/api/accounts/nope/deeper"}) {
            mvc.perform(get(path)).andExpect(status().is4xxClientError());
        }
        mvc.perform(as("STUDENT", 5, get("/api/accounts/nope/deeper"))).andExpect(status().isForbidden());
    }

    // ── Chữ ký danh tính: header tự đặt khi gọi thẳng vào dịch vụ không có tác dụng ──────────────

    @Test
    void forgedIdentityWithoutValidSignature_401() throws Exception {
        long now = System.currentTimeMillis() / 1000;
        // chỉ có header, không chữ ký
        mvc.perform(get("/api/accounts").header("X-User-Id", adminId).header("X-User-Name", "admin").header("X-User-Role", "ADMIN"))
                .andExpect(status().isUnauthorized());
        // ký bằng khóa khác
        mvc.perform(signed("ADMIN", adminId, now, "another-key", get("/api/accounts"))).andExpect(status().isUnauthorized());
        // chữ ký cũ nhưng đổi role thành ADMIN
        mvc.perform(get("/api/accounts").header("X-User-Id", 5).header("X-User-Name", "user5").header("X-User-Role", "ADMIN")
                        .header("X-Department-Id", "1").header("X-User-Ts", now)
                        .header("X-User-Sig", GatewayIdentity.sign(KEY, "5", "user5", "STUDENT", "1", now)))
                .andExpect(status().isUnauthorized());
        // chữ ký hết hạn (bắt được rồi phát lại sau đó)
        mvc.perform(signed("ADMIN", adminId, now - 120, KEY, get("/api/accounts"))).andExpect(status().isUnauthorized());
        mvc.perform(asAdmin(get("/api/accounts"))).andExpect(status().isOk());
    }

    // ── Nhật ký thao tác ───────────────────────────────────────────────────────

    @Test
    void auditLineNamesTheSignedActorAndNeverTheTempPassword() throws Exception {
        ch.qos.logback.classic.Logger audit = (ch.qos.logback.classic.Logger) org.slf4j.LoggerFactory.getLogger("AUDIT");
        var appender = new ch.qos.logback.core.read.ListAppender<ch.qos.logback.classic.spi.ILoggingEvent>();
        appender.start();
        audit.addAppender(appender);
        try {
            mvc.perform(asAdmin(post("/api/accounts")).content(createBody("alice", "alice@hsu.edu.vn"))).andExpect(status().isCreated());
        } finally {
            audit.detachAppender(appender);
        }

        assertThat(appender.list).hasSize(1);
        var event = appender.list.get(0);
        var fields = new java.util.HashMap<String, Object>();
        event.getKeyValuePairs().forEach(kv -> fields.put(kv.key, kv.value));
        assertThat(fields).containsEntry("action", "account.create").containsEntry("actor", "admin" + adminId);
        assertThat(event.getFormattedMessage()).contains("username=alice").doesNotContain("Temp@1234");
    }

    // ── Tạo tài khoản ──────────────────────────────────────────────────────────

    @Test
    void create_returns201_hidesPassword_andStoresBcryptTempPassword() throws Exception {
        mvc.perform(asAdmin(post("/api/accounts")).content(createBody("alice", "alice@hsu.edu.vn")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.username").value("alice"))
                .andExpect(jsonPath("$.position").value("Giảng viên"))
                .andExpect(jsonPath("$.role").value("STUDENT"))
                .andExpect(jsonPath("$.active").value(true))
                .andExpect(jsonPath("$.mustChangePassword").value(true))
                .andExpect(jsonPath("$.passwordHash").doesNotExist())
                .andExpect(jsonPath("$.tempPassword").doesNotExist());

        User saved = users.findAll().stream().filter(u -> u.getUsername().equals("alice")).findFirst().orElseThrow();
        assertThat(saved.getPasswordHash()).isEqualTo("enc(Temp@1234)");
        assertThat(saved.isMustChangePassword()).isTrue();
    }

    @Test
    void create_duplicateUsername_409() throws Exception {
        mvc.perform(asAdmin(post("/api/accounts")).content(createBody("admin", "other@hsu.edu.vn")))
                .andExpect(status().isConflict());
    }

    @Test
    void create_duplicateEmail_409_evenWithDifferentCase() throws Exception {
        mvc.perform(asAdmin(post("/api/accounts")).content(createBody("other", "ADMIN@hsu.edu.vn")))
                .andExpect(status().isConflict());
    }

    @Test
    void create_invalidBody_400() throws Exception {
        mvc.perform(asAdmin(post("/api/accounts")).content("""
                {"username":"a b","email":"not-an-email","departmentId":2,"role":"STUDENT","tempPassword":"short"}"""))
                .andExpect(status().isBadRequest());
        mvc.perform(asAdmin(post("/api/accounts")).content("""
                {"username":"bad_role","email":"r@hsu.edu.vn","departmentId":2,"role":"ROOT","tempPassword":"Temp@1234"}"""))
                .andExpect(status().isBadRequest());
    }

    // ── Danh sách ──────────────────────────────────────────────────────────────

    private void seedMany() {
        users.save(user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true));
        users.save(user("emp2", "emp2@hsu.edu.vn", 2L, UserRole.STUDENT, true));
        users.save(user("emp3", "emp3@hsu.edu.vn", 2L, UserRole.STUDENT, false));
    }

    @Test
    void list_paginates() throws Exception {
        seedMany(); // + admin = 4 tài khoản
        mvc.perform(asAdmin(get("/api/accounts")).param("size", "2").param("page", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.content.length()").value(2))
                .andExpect(jsonPath("$.page").value(1))
                .andExpect(jsonPath("$.size").value(2))
                .andExpect(jsonPath("$.totalElements").value(4))
                .andExpect(jsonPath("$.totalPages").value(2))
                .andExpect(jsonPath("$.content[0].passwordHash").doesNotExist());
    }

    @Test
    void list_filtersByDepartmentRoleAndStatus() throws Exception {
        seedMany();
        mvc.perform(asAdmin(get("/api/accounts")).param("departmentId", "2"))
                .andExpect(jsonPath("$.totalElements").value(2));
        mvc.perform(asAdmin(get("/api/accounts")).param("role", "ADMIN"))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.content[0].username").value("admin"));
        mvc.perform(asAdmin(get("/api/accounts")).param("active", "false"))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.content[0].username").value("emp3"));
        mvc.perform(asAdmin(get("/api/accounts")).param("departmentId", "2").param("role", "STUDENT").param("active", "true"))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.content[0].username").value("emp2"));
    }

    @Test
    void list_rejectsBadPaging_400() throws Exception {
        mvc.perform(asAdmin(get("/api/accounts")).param("size", "101")).andExpect(status().isBadRequest());
        mvc.perform(asAdmin(get("/api/accounts")).param("page", "-1")).andExpect(status().isBadRequest());
    }

    // ── Sửa ────────────────────────────────────────────────────────────────────

    @Test
    void update_changesEditableFields() throws Exception {
        long id = users.save(user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true)).getId();

        mvc.perform(asAdmin(put("/api/accounts/" + id)).content("""
                {"email":"new@hsu.edu.vn","departmentId":7,"position":"Trưởng khoa","role":"ADMIN"}"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.username").value("emp1"))
                .andExpect(jsonPath("$.email").value("new@hsu.edu.vn"))
                .andExpect(jsonPath("$.departmentId").value(7))
                .andExpect(jsonPath("$.position").value("Trưởng khoa"))
                .andExpect(jsonPath("$.role").value("ADMIN"));
    }

    @Test
    void update_keepingOwnEmail_isNotConflict() throws Exception {
        long id = users.save(user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true)).getId();

        mvc.perform(asAdmin(put("/api/accounts/" + id)).content("""
                {"email":"emp1@hsu.edu.vn","departmentId":3,"role":"STUDENT"}""")).andExpect(status().isOk());
    }

    @Test
    void update_emailOfAnotherUser_409() throws Exception {
        long id = users.save(user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true)).getId();

        mvc.perform(asAdmin(put("/api/accounts/" + id)).content("""
                {"email":"admin@hsu.edu.vn","departmentId":1,"role":"STUDENT"}""")).andExpect(status().isConflict());
    }

    @Test
    void update_unknownId_404() throws Exception {
        mvc.perform(asAdmin(put("/api/accounts/99999")).content("""
                {"email":"a@hsu.edu.vn","departmentId":1,"role":"STUDENT"}""")).andExpect(status().isNotFound());
    }

    // ── Vô hiệu hóa / kích hoạt ────────────────────────────────────────────────

    private long newEmployee() {
        return users.save(user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true)).getId();
    }

    @Test
    void deactivate_setsInactive_andBumpsTokenVersion() throws Exception {
        long id = newEmployee();

        mvc.perform(asAdmin(patch("/api/accounts/" + id + "/status")).content("{\"active\":false}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.active").value(false));

        User u = users.findById(id).orElseThrow();
        assertThat(u.isActive()).isFalse();
        assertThat(u.getTokenVersion()).isEqualTo(1);
    }

    @Test
    void reactivate_setsActive_andBumpsTokenVersionAgain() throws Exception {
        long id = newEmployee();
        mvc.perform(asAdmin(patch("/api/accounts/" + id + "/status")).content("{\"active\":false}")).andExpect(status().isOk());

        mvc.perform(asAdmin(patch("/api/accounts/" + id + "/status")).content("{\"active\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.active").value(true));

        assertThat(users.findById(id).orElseThrow().getTokenVersion()).isEqualTo(2);
    }

    @Test
    void deactivate_doesNotTouchOtherUsers() throws Exception {
        long id = newEmployee();
        long otherId = users.save(user("emp2", "emp2@hsu.edu.vn", 1L, UserRole.STUDENT, true)).getId();

        mvc.perform(asAdmin(patch("/api/accounts/" + id + "/status")).content("{\"active\":false}")).andExpect(status().isOk());

        User other = users.findById(otherId).orElseThrow();
        assertThat(other.getTokenVersion()).isZero();
        assertThat(other.isActive()).isTrue();
    }

    @Test
    void deactivate_ownAccount_400_andStaysActive() throws Exception {
        mvc.perform(asAdmin(patch("/api/accounts/" + adminId + "/status")).content("{\"active\":false}"))
                .andExpect(status().isBadRequest());

        assertThat(users.findById(adminId).orElseThrow().isActive()).isTrue();
    }

    @Test
    void status_unknownId_404_andMissingBody_400() throws Exception {
        mvc.perform(asAdmin(patch("/api/accounts/99999/status")).content("{\"active\":false}")).andExpect(status().isNotFound());
        mvc.perform(asAdmin(patch("/api/accounts/" + adminId + "/status")).content("{}")).andExpect(status().isBadRequest());
    }

    // ── Đặt lại mật khẩu ───────────────────────────────────────────────────────

    @Test
    void resetPassword_changesPassword_forcesChange_bumpsTokenVersion() throws Exception {
        long id = newEmployee();

        mvc.perform(asAdmin(post("/api/accounts/" + id + "/reset-password")).content("{\"tempPassword\":\"NewTemp@99\"}"))
                .andExpect(status().isNoContent());

        User u = users.findById(id).orElseThrow();
        assertThat(u.getPasswordHash()).isEqualTo("enc(NewTemp@99)");
        assertThat(u.isMustChangePassword()).isTrue();
        assertThat(u.getTokenVersion()).isEqualTo(1);
    }

    @Test
    void resetPassword_weakOrUnknown() throws Exception {
        mvc.perform(asAdmin(post("/api/accounts/" + adminId + "/reset-password")).content("{\"tempPassword\":\"short\"}"))
                .andExpect(status().isBadRequest());
        mvc.perform(asAdmin(post("/api/accounts/99999/reset-password")).content("{\"tempPassword\":\"NewTemp@99\"}"))
                .andExpect(status().isNotFound());
    }

    // ── Tự phục vụ (mọi role) ──────────────────────────────────────────────────

    private MockHttpServletRequestBuilder asEmployee(MockHttpServletRequestBuilder b, long id) {
        return as("STUDENT", id, b);
    }

    @Test
    void me_isAvailableToNonAdmin_andHidesPassword() throws Exception {
        long id = newEmployee();

        mvc.perform(asEmployee(get("/api/accounts/me"), id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.username").value("emp1"))
                .andExpect(jsonPath("$.passwordHash").doesNotExist());
    }

    @Test
    void me_butOtherAccountEndpointsStayAdminOnly() throws Exception {
        long id = newEmployee();

        mvc.perform(asEmployee(put("/api/accounts/me"), id).content("{}")).andExpect(status().isForbidden());
        mvc.perform(asEmployee(get("/api/accounts/me/"), id)).andExpect(status().isForbidden());
    }

    @Test
    void changePassword_byNonAdmin_updatesHashAndClearsMustChange() throws Exception {
        User u = user("emp1", "emp1@hsu.edu.vn", 1L, UserRole.STUDENT, true);
        u.setMustChangePassword(true);
        long id = users.save(u).getId();

        mvc.perform(asEmployee(post("/api/accounts/me/change-password"), id)
                        .content("{\"currentPassword\":\"Old@12345\",\"newPassword\":\"Brand@New1\"}"))
                .andExpect(status().isNoContent());

        User saved = users.findById(id).orElseThrow();
        assertThat(saved.getPasswordHash()).isEqualTo("enc(Brand@New1)");
        assertThat(saved.isMustChangePassword()).isFalse();
    }

    @Test
    void changePassword_wrongCurrent_400_weakNew_400() throws Exception {
        long id = newEmployee();

        mvc.perform(asEmployee(post("/api/accounts/me/change-password"), id)
                        .content("{\"currentPassword\":\"wrong\",\"newPassword\":\"Brand@New1\"}"))
                .andExpect(status().isBadRequest());
        mvc.perform(asEmployee(post("/api/accounts/me/change-password"), id)
                        .content("{\"currentPassword\":\"Old@12345\",\"newPassword\":\"short\"}"))
                .andExpect(status().isBadRequest());
        assertThat(users.findById(id).orElseThrow().getPasswordHash()).isEqualTo("enc(Old@12345)");
    }

    // ── auth-service không trả lời ─────────────────────────────────────────────

    private void authServiceDown() {
        var down = new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "Auth service unavailable");
        when(passwords.encode(anyString())).thenThrow(down);
        when(passwords.matches(anyString(), anyString())).thenThrow(down);
    }

    @Test
    void create_authServiceDown_503_andNoAccountCreated() throws Exception {
        authServiceDown();

        mvc.perform(asAdmin(post("/api/accounts")).content(createBody("alice", "alice@hsu.edu.vn")))
                .andExpect(status().isServiceUnavailable());

        assertThat(users.existsByUsername("alice")).isFalse();
    }

    @Test
    void resetAndChangePassword_authServiceDown_503_andHashUnchanged() throws Exception {
        long id = newEmployee();
        authServiceDown();

        mvc.perform(asAdmin(post("/api/accounts/" + id + "/reset-password")).content("{\"tempPassword\":\"NewTemp@99\"}"))
                .andExpect(status().isServiceUnavailable());
        mvc.perform(asEmployee(post("/api/accounts/me/change-password"), id)
                        .content("{\"currentPassword\":\"Old@12345\",\"newPassword\":\"Brand@New1\"}"))
                .andExpect(status().isServiceUnavailable());

        User u = users.findById(id).orElseThrow();
        assertThat(u.getPasswordHash()).isEqualTo("enc(Old@12345)");
        assertThat(u.getTokenVersion()).isZero();
    }

    @Test
    void signatureMatchesTheVectorSharedWithGatewayAndFileService() {
        assertThat(GatewayIdentity.sign("test-signing-key", "7", "bob", "ADMIN", "1", "hoc_vu,nghien_cuu", "hoc_vu", "2023", 1700000000L))
                .isEqualTo("3c4aa15d46a9077222dbbe256333966645375a0f4dd8c6e0d27b9559458d0522");
    }
}

package com.hsu.gateway.filter;

import com.example.authservice.grpc.TokenValidationRequest;
import com.example.authservice.grpc.TokenValidationResponse;
import com.example.authservice.grpc.TokenValidationServiceGrpc.TokenValidationServiceBlockingStub;
import jakarta.servlet.http.HttpServletRequest;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.util.ReflectionTestUtils;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class JwtAuthFilterRbacTest {

    final TokenValidationServiceBlockingStub stub = mock(TokenValidationServiceBlockingStub.class);
    final JwtAuthFilter filter = new JwtAuthFilter();
    static final String KEY = "test-signing-key";

    @BeforeEach
    void wireStub() {
        ReflectionTestUtils.setField(filter, "tokenValidationStub", stub);
        ReflectionTestUtils.setField(filter, "signingKey", KEY);
    }

    private void tokenOf(String role) {
        when(stub.validateToken(any(TokenValidationRequest.class))).thenReturn(TokenValidationResponse.newBuilder()
                .setIsValid(true).setUserId(7).setUsername("bob").setRole(role).setDepartmentId(1).build());
    }

    private MockHttpServletResponse call(String method, String path, MockFilterChain chain) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest(method, path);
        request.addHeader("Authorization", "Bearer t");
        MockHttpServletResponse response = new MockHttpServletResponse();
        filter.doFilter(request, response, chain);
        return response;
    }

    @Test
    void userAskingTheAssistantPassesWithIdentityHeaders() throws Exception {
        tokenOf("STUDENT");
        MockFilterChain chain = new MockFilterChain();

        MockHttpServletResponse res = call("POST", "/api/ai/ask/stream", chain);

        assertEquals(200, res.getStatus());
        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        assertNotNull(forwarded);
        assertEquals("STUDENT", forwarded.getHeader("X-User-Role"));
        assertEquals("7", forwarded.getHeader("X-User-Id"));
    }

    @Test
    void storeAndCohortHeadersComeFromTheProfileNeverFromTheClient() throws Exception {
        when(stub.validateToken(any(TokenValidationRequest.class))).thenReturn(TokenValidationResponse.newBuilder()
                .setIsValid(true).setUserId(7).setUsername("bob").setRole("STUDENT").setDepartmentId(1)
                .addReadStores("hoc_vu").addReadStores("nghien_cuu").setCohort(2023).build());
        MockHttpServletRequest request = new MockHttpServletRequest("POST", "/api/ai/ask");
        request.addHeader("Authorization", "Bearer t");
        request.addHeader("X-User-Stores", "nghiep_vu_noi_bo");
        request.addHeader("X-User-Manage-Stores", "nghiep_vu_noi_bo");
        request.addHeader("X-User-Cohort", "1999");
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(request, new MockHttpServletResponse(), chain);

        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        assertEquals("hoc_vu,nghien_cuu", forwarded.getHeader("X-User-Stores"));
        assertEquals("", forwarded.getHeader("X-User-Manage-Stores"));
        assertEquals("2023", forwarded.getHeader("X-User-Cohort"));
        long ts = Long.parseLong(forwarded.getHeader("X-User-Ts"));
        assertEquals(IdentitySignature.sign(KEY, "7", "bob", "STUDENT", "1", "hoc_vu,nghien_cuu", "", "2023", ts),
                forwarded.getHeader("X-User-Sig"));
    }

    @Test
    void userOnDocumentsGets403AndNeverReachesTheService() throws Exception {
        tokenOf("STUDENT");
        MockFilterChain chain = new MockFilterChain();

        MockHttpServletResponse res = call("POST", "/api/documents/upload", chain);

        assertEquals(403, res.getStatus());
        assertNull(chain.getRequest());
        assertEquals("{\"error\":\"Forbidden\",\"message\":\"Tài khoản của bạn không có quyền sử dụng chức năng này.\"}", res.getContentAsString());
    }

    @Test
    void userCannotEmbedOrManageOtherAccounts() throws Exception {
        tokenOf("STUDENT");
        for (String path : new String[]{"/api/ai/embed", "/api/ai/embed/7", "/api/accounts", "/api/accounts/7/status"}) {
            MockFilterChain chain = new MockFilterChain();
            assertEquals(403, call("POST", path, chain).getStatus(), path);
            assertNull(chain.getRequest(), path);
        }
    }

    @Test
    void adminReachesEverything() throws Exception {
        tokenOf("ADMIN");
        for (String path : new String[]{"/api/documents/upload", "/api/ai/embed", "/api/accounts", "/api/ai/ask/stream"}) {
            MockFilterChain chain = new MockFilterChain();
            assertEquals(200, call("POST", path, chain).getStatus(), path);
            assertNotNull(chain.getRequest(), path);
        }
    }

    @Test
    void invalidTokenIsStill401() throws Exception {
        when(stub.validateToken(any(TokenValidationRequest.class))).thenReturn(TokenValidationResponse.newBuilder()
                .setIsValid(false).setErrorMessage("expired").build());
        MockFilterChain chain = new MockFilterChain();

        assertEquals(401, call("POST", "/api/ai/ask", chain).getStatus());
        assertNull(chain.getRequest());
    }

    @Test
    void nonCorsOptionsIsRejectedAndPublicPathsStripSpoofedIdentityHeaders() throws Exception {
        MockFilterChain blockedChain = new MockFilterChain();
        MockHttpServletRequest plainOptions = new MockHttpServletRequest("OPTIONS", "/api/accounts");
        plainOptions.addHeader("X-User-Role", "ADMIN");
        MockHttpServletResponse optionsRes = new MockHttpServletResponse();
        filter.doFilter(plainOptions, optionsRes, blockedChain);
        assertEquals(401, optionsRes.getStatus());
        assertNull(blockedChain.getRequest());

        org.junit.jupiter.api.Assertions.assertFalse(JwtAuthFilter.isPublic("/actuator/env"));
        org.junit.jupiter.api.Assertions.assertFalse(JwtAuthFilter.isPublic("/healthcheck"));
        org.junit.jupiter.api.Assertions.assertTrue(JwtAuthFilter.isPublic("/actuator/health"));

        MockFilterChain pubChain = new MockFilterChain();
        MockHttpServletRequest pubReq = new MockHttpServletRequest("GET", "/api/ai/health");
        pubReq.addHeader("X-User-Role", "ADMIN");
        pubReq.addHeader("X-User-Id", "999");
        MockHttpServletResponse pubRes = new MockHttpServletResponse();
        filter.doFilter(pubReq, pubRes, pubChain);
        assertEquals(200, pubRes.getStatus());
        HttpServletRequest forwarded = (HttpServletRequest) pubChain.getRequest();
        assertNull(forwarded.getHeader("X-User-Role"));
        assertNull(forwarded.getHeader("X-User-Id"));
    }

    @Test
    void forwardedIdentityIsSignedAndTheSignatureCoversEveryField() throws Exception {
        tokenOf("ADMIN");
        MockFilterChain chain = new MockFilterChain();

        call("DELETE", "/api/documents/12", chain);

        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        long ts = Long.parseLong(forwarded.getHeader("X-User-Ts"));
        assertEquals(IdentitySignature.sign(KEY, "7", "bob", "ADMIN", "1", "", "", "", ts), forwarded.getHeader("X-User-Sig"));
        // đổi role (hay bất kỳ trường nào) thì chữ ký cũ không còn khớp
        org.junit.jupiter.api.Assertions.assertNotEquals(
                IdentitySignature.sign(KEY, "7", "bob", "STUDENT", "1", "", "", "", ts), forwarded.getHeader("X-User-Sig"));
    }

    @Test
    void withoutSigningKeyAuthenticatedRequestsAreRefusedNotForwardedUnsigned() throws Exception {
        tokenOf("ADMIN");
        ReflectionTestUtils.setField(filter, "signingKey", "");
        MockFilterChain chain = new MockFilterChain();

        assertEquals(503, call("POST", "/api/ai/ask", chain).getStatus());
        assertNull(chain.getRequest());
    }

    @Test
    void clientCannotSupplyItsOwnSignatureOrRequestIdOnPublicPaths() throws Exception {
        MockFilterChain chain = new MockFilterChain();
        MockHttpServletRequest request = new MockHttpServletRequest("POST", "/api/auth/login");
        request.addHeader("X-User-Sig", "forged");
        request.addHeader("X-User-Ts", "1");
        request.addHeader("X-Request-Id", "FORGED");

        filter.doFilter(request, new MockHttpServletResponse(), chain);

        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        assertNull(forwarded.getHeader("X-User-Sig"));
        assertNull(forwarded.getHeader("X-User-Ts"));
        assertNull(forwarded.getHeader("X-Request-Id"));
    }

    @Test
    void requestIdIsForwardedAndUsernameIsAvailableToTheAccessLog() throws Exception {
        tokenOf("ADMIN");
        MockFilterChain chain = new MockFilterChain();
        MockHttpServletRequest request = new MockHttpServletRequest("DELETE", "/api/documents/12");
        request.addHeader("Authorization", "Bearer t");
        MockHttpServletResponse response = new MockHttpServletResponse();

        new RequestLoggingFilter().doFilter(request, response, (rq, rs) -> filter.doFilter(rq, rs, chain));

        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        assertEquals(response.getHeader("X-Request-Id"), forwarded.getHeader("X-Request-Id"));
        assertEquals("bob", request.getAttribute(JwtAuthFilter.USER_ATTRIBUTE));
    }

    /** Vector chung với account-service, file-service và ai-service: lệch định dạng chuỗi ký ở một bên là hỏng toàn bộ chuỗi tin cậy. */
    @Test
    void signatureMatchesTheVectorSharedWithEveryVerifier() {
        assertEquals("3c4aa15d46a9077222dbbe256333966645375a0f4dd8c6e0d27b9559458d0522",
                IdentitySignature.sign("test-signing-key", "7", "bob", "ADMIN", "1", "hoc_vu,nghien_cuu", "hoc_vu", "2023", 1700000000L));
    }

    @Test
    void usernameWithDiacriticsIsSentAsAsciiAndSignedAsSent() throws Exception {
        when(stub.validateToken(any(TokenValidationRequest.class))).thenReturn(TokenValidationResponse.newBuilder()
                .setIsValid(true).setUserId(9).setUsername("nguyễn.văn").setRole("ADMIN").setDepartmentId(1).build());
        MockFilterChain chain = new MockFilterChain();

        call("GET", "/api/documents", chain);

        HttpServletRequest forwarded = (HttpServletRequest) chain.getRequest();
        assertEquals("nguy%E1%BB%85n.v%C4%83n", forwarded.getHeader("X-User-Name"));
        long ts = Long.parseLong(forwarded.getHeader("X-User-Ts"));
        assertEquals(IdentitySignature.sign(KEY, "9", "nguy%E1%BB%85n.v%C4%83n", "ADMIN", "1", "", "", "", ts), forwarded.getHeader("X-User-Sig"));
    }
}

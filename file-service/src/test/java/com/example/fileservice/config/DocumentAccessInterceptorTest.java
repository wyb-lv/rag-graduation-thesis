package com.example.fileservice.config;

import com.example.fileservice.controllers.DocumentController;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.services.DocumentService;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class DocumentAccessInterceptorTest {

    private static final String KEY = "test-signing-key";
    private static final String INTERNAL = "s3cret";

    private final DocumentService service = mock(DocumentService.class);

    private MockMvc mvc(String key) {
        return MockMvcBuilders.standaloneSetup(new DocumentController(service, mock(EmbedJobPublisher.class)))
                .addMappedInterceptors(new String[]{"/api/documents/**"},
                        new DocumentAccessInterceptor(new GatewayIdentity(key), INTERNAL))
                .build();
    }

    private static MockHttpServletRequestBuilder signed(MockHttpServletRequestBuilder b, String key, String role, long ts) {
        return b.header("X-User-Id", "7").header("X-User-Name", "bob").header("X-User-Role", role).header("X-Department-Id", "1")
                .header("X-User-Ts", ts).header("X-User-Sig", GatewayIdentity.sign(key, "7", "bob", role, "1", ts));
    }

    private static long now() {
        return System.currentTimeMillis() / 1000;
    }

    @Test
    void gatewaySignedIdentityIsAccepted() throws Exception {
        mvc(KEY).perform(signed(delete("/api/documents/12"), KEY, "ADMIN", now())).andExpect(status().isOk());
        verify(service).deleteDocument(12L);
    }

    @Test
    void selfAssignedIdentityHeadersAreRejectedAndNothingIsDeleted() throws Exception {
        MockMvc mvc = mvc(KEY);
        mvc.perform(delete("/api/documents/12").header("X-User-Id", "7").header("X-User-Name", "bob").header("X-User-Role", "ADMIN"))
                .andExpect(status().isUnauthorized());
        mvc.perform(signed(delete("/api/documents/12"), "another-key", "ADMIN", now())).andExpect(status().isUnauthorized());
        mvc.perform(signed(delete("/api/documents/12"), KEY, "ADMIN", now() - 120)).andExpect(status().isUnauthorized());
        mvc.perform(delete("/api/documents/12")).andExpect(status().isUnauthorized());
        verify(service, never()).deleteDocument(anyLong());
    }

    @Test
    void withoutSigningKeyEvenAValidLookingSignatureIsRejected() throws Exception {
        mvc("").perform(signed(delete("/api/documents/12"), KEY, "ADMIN", now())).andExpect(status().isUnauthorized());
        verify(service, never()).deleteDocument(anyLong());
    }

    @Test
    void internalTokenOnlyReadsDocuments() throws Exception {
        MockMvc mvc = mvc(KEY);
        mvc.perform(get("/api/documents/12/text").header(InternalAccessInterceptor.HEADER, INTERNAL)).andExpect(status().isNotFound());
        mvc.perform(get("/api/documents/12/text").header(InternalAccessInterceptor.HEADER, "wrong")).andExpect(status().isUnauthorized());
        mvc.perform(delete("/api/documents/12").header(InternalAccessInterceptor.HEADER, INTERNAL)).andExpect(status().isUnauthorized());
        verify(service, never()).deleteDocument(anyLong());
    }

    @Test
    void signatureMatchesTheVectorSharedWithGatewayAndAccountService() {
        org.junit.jupiter.api.Assertions.assertEquals("9a3fb5b3fda3f30317e5d33e917f288044df15ea27ed6ce3363ec4f544ec7a45",
                GatewayIdentity.sign("test-signing-key", "7", "bob", "ADMIN", "1", 1700000000L));
    }
}

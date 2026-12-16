package com.example.fileservice.config;

import com.example.fileservice.controllers.DocumentController;
import com.example.fileservice.entities.Document;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.services.DocumentService;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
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

    /** Danh tính kèm danh sách kho, ký đúng như gateway. */
    private static MockHttpServletRequestBuilder withStores(MockHttpServletRequestBuilder b, String role, String read, String manage) {
        long ts = now();
        return b.header("X-User-Id", "7").header("X-User-Name", "bob").header("X-User-Role", role).header("X-Department-Id", "1")
                .header("X-User-Stores", read).header("X-User-Manage-Stores", manage).header("X-User-Ts", ts)
                .header("X-User-Sig", GatewayIdentity.sign(KEY, "7", "bob", role, "1", read, manage, "", ts));
    }

    private static Document document(long id, String store) {
        Document doc = new Document();
        doc.setId(id);
        doc.setStore(store);
        doc.setExtractedText("noi dung");
        return doc;
    }

    private static long now() {
        return System.currentTimeMillis() / 1000;
    }

    @Test
    void textAndOriginalFileAreOnlyServedForReadableStores() throws Exception {
        when(service.getDocumentById(12L)).thenReturn(document(12, "nghiep_vu_noi_bo"));
        MockMvc mvc = mvc(KEY);
        for (String path : new String[]{"/api/documents/12/text", "/api/documents/download/12"}) {
            mvc.perform(withStores(get(path), "STAFF", "hoc_vu", "")).andExpect(status().isNotFound());
        }
        mvc.perform(withStores(get("/api/documents/12/text"), "STAFF", "hoc_vu,nghiep_vu_noi_bo", "")).andExpect(status().isOk());
        mvc.perform(get("/api/documents/12/text").header(InternalAccessInterceptor.HEADER, INTERNAL)).andExpect(status().isOk());
    }

    @Test
    void readingAStoreDoesNotAllowChangingItAndForgedStoreHeadersAreRejected() throws Exception {
        when(service.getDocumentById(12L)).thenReturn(document(12, "hoc_vu"));
        MockMvc mvc = mvc(KEY);
        mvc.perform(withStores(delete("/api/documents/12"), "STAFF", "hoc_vu", "nghien_cuu")).andExpect(status().isBadRequest());
        mvc.perform(withStores(post("/api/documents/12/ocr"), "STAFF", "hoc_vu", "")).andExpect(status().isBadRequest());
        mvc.perform(withStores(post("/api/documents/12/embed"), "STAFF", "hoc_vu", "")).andExpect(status().isBadRequest());
        // quản lý kho đang chứa nhưng không quản lý kho đích thì không chuyển được
        mvc.perform(withStores(put("/api/documents/12/store").param("store", "nghien_cuu"), "STAFF", "", "hoc_vu")).andExpect(status().isBadRequest());
        // thêm header kho sau khi ký: chữ ký không còn khớp
        mvc.perform(signed(delete("/api/documents/12"), KEY, "STAFF", now()).header("X-User-Manage-Stores", "hoc_vu"))
                .andExpect(status().isUnauthorized());
        verify(service, never()).deleteDocument(anyLong());
        verify(service, never()).changeStore(any(), any());
    }

    @Test
    void gatewaySignedIdentityIsAccepted() throws Exception {
        when(service.getDocumentById(12L)).thenReturn(document(12, "hoc_vu"));
        mvc(KEY).perform(withStores(delete("/api/documents/12"), "ADMIN", "hoc_vu", "hoc_vu")).andExpect(status().isOk());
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
        org.junit.jupiter.api.Assertions.assertEquals("3c4aa15d46a9077222dbbe256333966645375a0f4dd8c6e0d27b9559458d0522",
                GatewayIdentity.sign("test-signing-key", "7", "bob", "ADMIN", "1", "hoc_vu,nghien_cuu", "hoc_vu", "2023", 1700000000L));
    }
}

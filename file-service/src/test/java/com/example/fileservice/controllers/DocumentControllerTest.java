package com.example.fileservice.controllers;

import com.example.fileservice.config.StoreAccess;
import com.example.fileservice.entities.Document;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.services.DocumentService;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.MediaType;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class DocumentControllerTest {

    private static final StoreAccess READER = new StoreAccess(java.util.Set.of("hoc_vu"), java.util.Set.of(), false);

    @Test
    void downloadFileFallsBackToOctetStreamOnInvalidContentType() throws Exception {
        DocumentService docService = mock(DocumentService.class);
        EmbedJobPublisher embedPublisher = mock(EmbedJobPublisher.class);
        DocumentController controller = new DocumentController(docService, embedPublisher);

        Document doc = new Document();
        doc.setId(7L);
        doc.setStore("hoc_vu");
        doc.setOriginalFileName("sample.pdf");
        doc.setStoredFileName("uuid_sample.pdf");
        doc.setContentType("not/a valid;type==");
        doc.setFileSize(3L);

        when(docService.getDocumentById(7L)).thenReturn(doc);
        when(docService.loadFileAsResource("uuid_sample.pdf")).thenReturn(new ByteArrayResource(new byte[]{1, 2, 3}));

        var response = controller.downloadFile(7L, READER);
        assertEquals(200, response.getStatusCode().value());
        assertEquals(MediaType.APPLICATION_OCTET_STREAM, response.getHeaders().getContentType());
    }

    @Test
    void healthEndpointReturnsOk() {
        DocumentController controller = new DocumentController(mock(DocumentService.class), mock(EmbedJobPublisher.class));
        assertEquals("ok", controller.health().get("status"));
    }

    @Test
    void downloadFileWithNullFileSizeNeverOpensStorageStream() throws Exception {
        DocumentService docService = mock(DocumentService.class);
        DocumentController controller = new DocumentController(docService, mock(EmbedJobPublisher.class));
        Document doc = new Document();
        doc.setId(8L);
        doc.setStore("hoc_vu");
        doc.setOriginalFileName("x.pdf");
        doc.setStoredFileName("uuid_x.pdf");
        doc.setFileSize(null);
        when(docService.getDocumentById(8L)).thenReturn(doc);

        var response = controller.downloadFile(8L, READER);
        assertEquals(404, response.getStatusCode().value());
        org.mockito.Mockito.verify(docService, org.mockito.Mockito.never()).loadFileAsResource(org.mockito.ArgumentMatchers.any());
    }
}

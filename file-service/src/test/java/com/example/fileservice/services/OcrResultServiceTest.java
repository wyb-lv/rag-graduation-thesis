package com.example.fileservice.services;

import com.example.fileservice.entities.Document;
import com.example.fileservice.entities.OcrStatus;
import com.example.fileservice.messaging.EmbedJobPublisher;
import com.example.fileservice.repositories.DocumentRepository;
import com.example.fileservice.services.OcrResultService.Outcome;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class OcrResultServiceTest {

    private final DocumentRepository repository = mock(DocumentRepository.class);
    private final EmbedJobPublisher embed = mock(EmbedJobPublisher.class);
    private final OcrResultService service = new OcrResultService(repository, embed);

    private Document document(OcrStatus status) {
        Document doc = new Document();
        doc.setId(7L);
        doc.setTitle("Quy chế");
        doc.setStore("hoc_vu");
        doc.setOcrStatus(status);
        doc.setOcrError("lỗi cũ");
        when(repository.findById(7L)).thenReturn(Optional.of(doc));
        return doc;
    }

    @Test
    void startMarksProcessingAndClearsOldError() {
        document(OcrStatus.PENDING);
        when(repository.markProcessing(7L)).thenReturn(1);
        assertEquals(Outcome.RECORDED, service.start(7L));
        verify(repository).markProcessing(7L);
    }

    @Test
    void startOfAFinishedDocumentIsADuplicateJob() {
        for (OcrStatus done : new OcrStatus[]{OcrStatus.COMPLETED, OcrStatus.FAILED}) {
            document(done);
            when(repository.markProcessing(7L)).thenReturn(0);
            assertEquals(Outcome.DUPLICATE, service.start(7L));
        }
        verify(repository, never()).save(any());
    }

    @Test
    void unknownDocumentIsNotFoundForEveryResult() {
        when(repository.markProcessing(anyLong())).thenReturn(0);
        when(repository.existsById(anyLong())).thenReturn(false);
        when(repository.findById(anyLong())).thenReturn(Optional.empty());
        assertEquals(Outcome.NOT_FOUND, service.start(1L));
        assertEquals(Outcome.NOT_FOUND, service.complete(1L, "x"));
        assertEquals(Outcome.NOT_FOUND, service.fail(1L, "x"));
    }

    @Test
    void completeStoresTextAndQueuesEmbedOnlyWhenThereIsText() {
        document(OcrStatus.PROCESSING);
        when(repository.markCompleted(eq(7L), eq("Điều 1. Phạm vi"), any())).thenReturn(1);
        assertEquals(Outcome.RECORDED, service.complete(7L, "Điều 1. Phạm vi"));
        verify(embed).publish(7L, "Quy chế", "hoc_vu");

        when(repository.markCompleted(eq(7L), eq("  "), any())).thenReturn(1);
        service.complete(7L, "  ");
        verify(embed, times(1)).publish(eq(7L), any(), any());
    }

    @Test
    void completeDoesNotPublishEmbedWhenDocumentDeletedConcurrently() {
        document(OcrStatus.PROCESSING);
        when(repository.markCompleted(eq(7L), eq("text"), any())).thenReturn(0);
        assertEquals(Outcome.NOT_FOUND, service.complete(7L, "text"));
        verify(embed, never()).publish(anyLong(), any(), any());
    }

    @Test
    void failRecordsReasonButNeverOverwritesACompletedDocument() {
        document(OcrStatus.PROCESSING);
        when(repository.markFailed(eq(7L), eq("File hỏng"), any())).thenReturn(1);
        assertEquals(Outcome.RECORDED, service.fail(7L, "File hỏng"));

        document(OcrStatus.COMPLETED);
        when(repository.markFailed(eq(7L), eq("job trễ"), any())).thenReturn(0);
        when(repository.existsById(7L)).thenReturn(true);
        assertEquals(Outcome.RECORDED, service.fail(7L, "job trễ"));
    }
}

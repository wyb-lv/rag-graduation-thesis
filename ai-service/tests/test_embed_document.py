import pytest
from conftest import internal_token

from app.ingest import embed_service

TEXT = "Điều 1. Sinh viên phải nộp hồ sơ trước ngày 15 hằng tháng.\nĐiều 2. Hồ sơ nộp muộn không được xem xét."


@pytest.fixture
def calls(monkeypatch):
    log = []
    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: object())
    monkeypatch.setattr(embed_service, "_ensure_collection", lambda client: None)
    monkeypatch.setattr(embed_service, "delete_document_vectors", lambda document_id: log.append(("delete", document_id)))
    return log


def test_a_failing_encode_keeps_the_old_vectors(calls, monkeypatch):
    def boom(texts):
        raise RuntimeError("CUDA error: unknown error")

    monkeypatch.setattr(embed_service.encoders, "encode_texts", boom)
    with pytest.raises(RuntimeError):
        embed_service.embed_document(document_id=7, text=TEXT, source="Quy chế thử")
    assert calls == []  # không xóa gì trước khi có vector mới


def test_delete_document_vectors_raises_on_qdrant_error(monkeypatch):
    class BoomQdrant:
        def delete(self, **kwargs):
            raise RuntimeError("qdrant unavailable")

    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: BoomQdrant())
    with pytest.raises(RuntimeError):
        embed_service.delete_document_vectors(7)


def test_embed_document_aborts_before_upsert_when_delete_fails(monkeypatch):
    import numpy as np

    upsert_calls = 0

    class DeleteFailQdrant:
        def delete(self, **kwargs):
            raise RuntimeError("qdrant delete error")

        def upsert(self, **kwargs):
            nonlocal upsert_calls
            upsert_calls += 1

    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: DeleteFailQdrant())
    monkeypatch.setattr(embed_service, "_ensure_collection", lambda client: None)
    monkeypatch.setattr(embed_service.encoders, "encode_texts", lambda texts: np.ones((len(texts), 4), dtype=np.float32))

    with pytest.raises(RuntimeError):
        embed_service.embed_document(document_id=7, text=TEXT, source="Quy chế thử")
    assert upsert_calls == 0


def test_delete_embed_endpoint_returns_500_when_qdrant_fails(monkeypatch):
    from fastapi.testclient import TestClient
    import app.api as api

    class BoomQdrant:
        def delete(self, **kwargs):
            raise RuntimeError("qdrant down")

    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: BoomQdrant())
    resp = TestClient(api.app).delete("/embed/7", headers=internal_token(monkeypatch))
    assert resp.status_code == 500


def test_delete_document_vectors_skips_when_collection_missing(monkeypatch):
    called = False

    class MissingCollectionQdrant:
        def collection_exists(self, name):
            return False

        def delete(self, **kwargs):
            nonlocal called
            called = True

    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: MissingCollectionQdrant())
    assert embed_service.delete_document_vectors(7) == 0
    assert called is False


def test_embed_consumer_fetch_raises_on_5xx_and_returns_none_on_404(monkeypatch):
    import httpx
    from app.ingest import embed_consumer

    monkeypatch.setattr(
        embed_consumer.httpx,
        "get",
        lambda url, timeout=30, headers=None: httpx.Response(404, request=httpx.Request("GET", url)),
    )
    assert embed_consumer._fetch_document_text(7) is None

    monkeypatch.setattr(
        embed_consumer.httpx,
        "get",
        lambda url, timeout=30, headers=None: httpx.Response(503, request=httpx.Request("GET", url)),
    )
    with pytest.raises(httpx.HTTPStatusError):
        embed_consumer._fetch_document_text(7)


def test_embed_consumer_work_requeues_on_transient_error_and_acks_bad_json(monkeypatch):
    from app.ingest import embed_consumer

    monkeypatch.setattr(embed_consumer.time, "sleep", lambda s: None)
    actions = []

    class FakeConn:
        def add_callback_threadsafe(self, fn):
            fn()

    class FakeCh:
        def basic_ack(self, delivery_tag):
            actions.append(("ack", delivery_tag))

        def basic_nack(self, delivery_tag, requeue):
            actions.append(("nack", delivery_tag, requeue))

    embed_consumer._work(FakeConn(), FakeCh(), 11, b"{not-json")
    assert actions == [("ack", 11)]

    monkeypatch.setattr(embed_consumer, "_process_job", lambda body: (_ for _ in ()).throw(RuntimeError("qdrant down")))
    actions.clear()
    embed_consumer._work(FakeConn(), FakeCh(), 12, b'{"documentId": 7, "action": "DELETE"}')
    assert actions == [("nack", 12, True)]

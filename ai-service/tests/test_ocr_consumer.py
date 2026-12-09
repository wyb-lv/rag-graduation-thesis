"""OCR consumer bao ket qua ve file-service: /internal/** chi nhan request mang INTERNAL_TOKEN dung."""
import httpx

from app import config as cfg
from app.ocr import consumer


def test_report_sends_the_internal_token_header(monkeypatch):
    monkeypatch.setattr(cfg, "INTERNAL_TOKEN", "s3cret")
    seen = {}

    def fake_put(url, **kwargs):
        seen["url"], seen["headers"], seen["json"] = url, kwargs["headers"], kwargs["json"]
        return httpx.Response(204)

    monkeypatch.setattr(consumer.httpx, "put", fake_put)
    assert consumer._report(42, "PROCESSING") == 204
    assert seen["url"].endswith("/internal/documents/42/ocr")
    assert seen["headers"] == {"X-Internal-Token": "s3cret"}
    assert seen["json"]["status"] == "PROCESSING"


def test_process_raises_when_failed_report_fails_with_5xx(monkeypatch):
    import pytest
    from app.ocr import extract

    statuses = []

    def fake_report(document_id, status, text=None, error=None):
        statuses.append(status)
        return 200 if status == "PROCESSING" else 503

    monkeypatch.setattr(consumer, "_report", fake_report)
    monkeypatch.setattr(consumer.cfg, "INTERNAL_TOKEN", "s3cret")

    def fake_download(url, timeout=None, headers=None):
        assert headers == {"X-Internal-Token": "s3cret"}  # file-service chi cho ai-service tai tep bang token noi bo
        return httpx.Response(
            200,
            content=b"bad",
            headers={"content-disposition": 'filename="x.pdf"'},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(consumer.httpx, "get", fake_download)
    monkeypatch.setattr(consumer.extract, "extract", lambda data, name: (_ for _ in ()).throw(extract.UnreadableFile("corrupt")))

    with pytest.raises(RuntimeError, match="503"):
        consumer.process(7)
    assert statuses == ["PROCESSING", "FAILED"]

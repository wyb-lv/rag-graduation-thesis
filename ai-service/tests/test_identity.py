"""Danh tinh do api-gateway ky (app/identity.py): header X-User-* tu dat khi goi thang vao ai-service khong co tac dung."""
import httpx
import pytest
from conftest import FIXED_NOW, signed
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import api, identity
from app import config as cfg
from app.ingest import embed_consumer


def test_signature_matches_the_vector_shared_with_gateway_and_java_services():
    assert identity.sign("test-signing-key", "7", "bob", "ADMIN", "1", 1700000000, "hoc_vu,nghien_cuu", "hoc_vu", "2023") == \
        "3c4aa15d46a9077222dbbe256333966645375a0f4dd8c6e0d27b9559458d0522"


def test_no_identity_headers_means_anonymous():
    assert identity.verified_user_id({}) is None
    assert identity.verified_user_id({"X-Department-Id": "1"}) is None


def test_valid_signature_returns_the_user_id():
    assert identity.verified_user_id(signed("u1")) == "u1"


def _headers(**override):
    headers = signed("u1")
    headers.update(override)
    return headers


@pytest.mark.parametrize("headers", [
    {"X-User-Id": "u1"},                                                    # chi tu dat id
    {k: v for k, v in signed("u1").items() if k != "X-User-Sig"},           # thieu chu ky
    _headers(**{"X-User-Id": "u2"}),                                        # doi nguoi sau khi ky
    _headers(**{"X-User-Role": "ADMIN"}),                                   # doi role sau khi ky
    signed("u1", key="another-key"),                                        # ky bang khoa khac
    signed("u1", ts=FIXED_NOW - identity.MAX_SKEW_S - 1),                   # het han
    signed("u1", ts=FIXED_NOW + identity.MAX_SKEW_S + 1),                   # dong ho lech tuong lai
    _headers(**{"X-User-Ts": "abc"}),                                       # ts khong phai so
    _headers(**{"X-User-Sig": "chữ-ký-không-ascii"}),                       # khong duoc lam hong so sanh
])
def test_forged_or_stale_identity_is_401(headers):
    with pytest.raises(HTTPException) as e:
        identity.verified_user_id(headers)
    assert e.value.status_code == 401


def test_without_a_configured_key_identity_headers_are_never_trusted(monkeypatch):
    monkeypatch.setattr(cfg, "IDENTITY_SIGNING_KEY", "")
    with pytest.raises(HTTPException):
        identity.verified_user_id(signed("u1"))
    assert identity.verified_user_id({}) is None


def test_spoofed_user_id_cannot_read_another_users_conversations():
    client = TestClient(api.app)
    assert client.get("/conversations", headers={"X-User-Id": "victim"}).status_code == 401
    assert client.get("/conversations", headers=signed("victim", key="not-the-gateway-key")).status_code == 401


def test_file_service_calls_carry_the_internal_token(monkeypatch):
    monkeypatch.setattr(cfg, "INTERNAL_TOKEN", "s3cret")
    sent = []

    def fake_get(url, timeout=None, headers=None):
        sent.append(headers)
        return httpx.Response(200, json={"text": "x"}, request=httpx.Request("GET", url))

    monkeypatch.setattr(embed_consumer.httpx, "get", fake_get)
    assert embed_consumer._fetch_document_text(7) == "x"
    assert sent == [{"X-Internal-Token": "s3cret"}]

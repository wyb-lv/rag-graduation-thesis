"""Phân quyền theo kho: kho được đọc chỉ lấy từ danh tính đã ký, client chỉ thu hẹp được (effective = allowed ∩ requested),
filter `kho` nằm trong TỪNG nhánh prefetch. Qdrant ở đây là bản chạy trong bộ nhớ của qdrant-client (lọc thật, không cần server)."""
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import internal_token, signed
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient, models

from app import api, identity
from app import config as cfg
from app.ingest import embed_service
from app.models import encoders
from app.rag import query_model as qm

COLLECTION = "test_store_access"


def _vec(*components):
    v = np.zeros(cfg.EMBED_DIM, dtype="float32")
    for i, w in components:
        v[i] = w
    return v / np.linalg.norm(v)


def _point(i, store, dense, weight):
    payload = {"document_id": i, "source": f"d{i}", "text": f"doan {i}", **({"kho": store} if store else {})}
    vector = {"dense": dense.tolist(), "bm25": models.SparseVector(indices=[10], values=[weight])}
    return models.PointStruct(id=i, vector=vector, payload=payload)


@pytest.fixture
def qdrant(monkeypatch):
    """Đoạn 1 (kho nội bộ) khớp câu hỏi TỐT NHẤT ở cả hai nhánh; đoạn 2 (học vụ) kém hơn; đoạn 3 chưa có kho."""
    client = QdrantClient(":memory:")
    client.create_collection(
        COLLECTION,
        vectors_config={"dense": models.VectorParams(size=cfg.EMBED_DIM, distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams()},
    )
    client.upsert(COLLECTION, points=[
        _point(1, "nghiep_vu_noi_bo", _vec((0, 1)), 9.0),
        _point(2, "hoc_vu", _vec((0, 1), (1, 1)), 1.0),
        _point(3, None, _vec((0, 1)), 9.0),
    ])
    monkeypatch.setattr(cfg, "QDRANT_COLLECTION", COLLECTION)
    monkeypatch.setattr(qm, "get_qdrant", lambda: client)
    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: client)
    monkeypatch.setattr(encoders, "encode_texts", lambda texts, batch_size=None: np.stack([_vec((0, 1))] * len(texts)))
    monkeypatch.setattr(qm.bm25, "bm25_query_vector", lambda text: models.SparseVector(indices=[10], values=[1.0]))
    return client


def _ids(stores, **kw):
    return {h["id"] for h in qm.retrieve("q", stores=stores, reference_date=date(2025, 6, 1), **kw)}


@pytest.mark.parametrize("legs", [("dense", "bm25"), ("dense",), ("bm25",)], ids="+".join)
def test_a_restricted_passage_never_comes_back_even_when_it_is_the_best_match(qdrant, monkeypatch, legs):
    monkeypatch.setattr(cfg, "HYBRID_LEGS", legs)
    assert _ids(["hoc_vu", "nghien_cuu"]) == {2}
    assert _ids(["hoc_vu", "nghiep_vu_noi_bo"], alt_question="cau viet lai") == {1, 2}
    assert _ids([]) == set()  # không có kho nào thì không đọc được gì, kể cả đoạn chưa gán kho


def test_store_filter_is_set_on_every_prefetch_leg(monkeypatch):
    calls = []
    monkeypatch.setattr(qm, "get_qdrant", lambda: SimpleNamespace(query_points=lambda c, **kw: calls.append(kw) or SimpleNamespace(points=[])))
    monkeypatch.setattr(encoders, "encode_texts", lambda texts, batch_size=None: np.stack([_vec((0, 1))] * len(texts)))
    monkeypatch.setattr(qm.bm25, "bm25_query_vector", lambda text: models.SparseVector(indices=[10], values=[1.0]))

    qm.retrieve("q", stores=["hoc_vu"], alt_question="cau viet lai")

    prefetch = calls[0]["prefetch"]
    assert sorted(p.using for p in prefetch) == ["bm25", "bm25", "dense", "dense"]
    for leg in prefetch:
        assert [c.match.any for c in leg.filter.must if getattr(c, "key", None) == "kho"] == [["hoc_vu"]]


def test_sync_moves_passages_to_the_store_recorded_by_file_service(qdrant):
    embed_service.sync_stores({1: "hoc_vu", "3": "nghien_cuu"})  # id từ JSON có thể là chuỗi
    assert _ids(["hoc_vu"]) == {1, 2} and _ids(["nghien_cuu"]) == {3} and _ids(["nghiep_vu_noi_bo"]) == set()


@pytest.fixture
def asked(monkeypatch):
    """Ghi lại tham số truy vấn mà API truyền xuống pipeline."""
    seen = []
    monkeypatch.setattr(api.qm, "ask", lambda question, **kw: seen.append(kw) or ("a", [], False))
    return seen


def _ask(headers=None, **body):
    response = TestClient(api.app).post("/ask", json={"question": "q", **body}, headers=headers or {})
    assert response.status_code == 200, response.text


def test_the_client_can_only_narrow_the_stores_of_its_identity(asked):
    student = signed("7", stores="hoc_vu,nghien_cuu")
    _ask(student)
    _ask(student, kho="nghien_cuu")
    _ask(student, kho="nghiep_vu_noi_bo")  # xin thêm kho không được cấp: không còn gì
    _ask(kho="hoc_vu")  # gọi thẳng không qua gateway: body không cấp quyền
    assert [kw["stores"] for kw in asked] == [["hoc_vu", "nghien_cuu"], ["nghien_cuu"], [], []]


def test_cohort_comes_from_the_profile_not_the_body(asked):
    _ask(signed("7", stores="hoc_vu", cohort="2023"), khoa=2019)
    _ask(signed("8", stores="hoc_vu"), khoa=2019)  # hồ sơ không có khóa: giá trị gửi lên chỉ làm hẹp phạm vi
    assert [kw["khoa"] for kw in asked] == [2023, 2019]


def test_self_made_store_headers_are_rejected(asked):
    forged = {**signed("7", stores="hoc_vu"), "X-User-Stores": "nghiep_vu_noi_bo"}
    assert TestClient(api.app).post("/ask", json={"question": "q"}, headers=forged).status_code == 401
    assert identity.profile({}) == ([], None) and asked == []


def test_index_writes_need_the_internal_token_or_a_signed_admin(qdrant, monkeypatch):
    token = internal_token(monkeypatch)
    client = TestClient(api.app)
    for headers in ({}, signed("7"), {"X-Internal-Token": "sai"}):
        assert client.delete("/embed/2", headers=headers).status_code == 401
        assert client.post("/embed", headers=headers, json={"document_id": 9, "text": "t", "source": "s"}).status_code == 401
        assert client.put("/embed/2/kho", headers=headers, json={"kho": "nghien_cuu"}).status_code == 401
    # đổi kho chỉ dành cho file-service: admin gọi thẳng sẽ làm Qdrant lệch DB
    assert client.put("/embed/2/kho", headers=signed("1", role="ADMIN"), json={"kho": "nghien_cuu"}).status_code == 401
    assert client.put("/embed/2/kho", headers=token, json={"kho": "nghien_cuu"}).status_code == 200
    assert _ids(["nghien_cuu"]) == {2}
    assert client.delete("/embed/2", headers=signed("1", role="ADMIN")).status_code == 200
    assert _ids(["nghien_cuu"]) == set()

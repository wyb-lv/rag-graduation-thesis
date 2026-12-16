"""Dựng lại chỉ mục bằng alias: truy vấn luôn thấy trọn collection cũ hoặc trọn collection mới. Chạy trên Qdrant trong bộ nhớ."""
import threading
import time

import numpy as np
import pytest
from conftest import internal_token
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient, models

from app import api
from app import config as cfg
from app import qdrant_setup
from app.ingest import embed_service

UNIT_0 = [1.0] + [0.0] * (cfg.EMBED_DIM - 1)
TEXTS = ["Sinh viên phải nộp hồ sơ trước ngày 15.", "Học phí được đóng theo từng học kỳ.", "Điểm rèn luyện xét vào cuối năm."]


def vectors(axis):
    """Model giả: mọi câu ra vector đơn vị trên một trục, nên `axis` cho biết model nào đã tạo vector (cosine chuẩn hóa độ dài)."""
    def encode(texts, batch_size=None):
        out = np.zeros((len(texts), cfg.EMBED_DIM), dtype="float32")
        out[:, axis] = 1
        return out
    return encode


@pytest.fixture
def qdrant(monkeypatch):
    client = QdrantClient(":memory:")
    monkeypatch.setattr(embed_service, "_get_qdrant", lambda: client)
    monkeypatch.setattr(embed_service.encoders, "encode_texts", vectors(0))
    return client


@pytest.fixture
def seeded(qdrant):
    """Collection thật đầu tiên có sẵn 3 đoạn, alias trỏ vào."""
    embed_service._ensure_collection(qdrant)
    qdrant.upsert(cfg.QDRANT_COLLECTION, points=[
        models.PointStruct(id=i + 1, vector={cfg.DENSE_VECTOR_NAME: UNIT_0}, payload={"document_id": 7, "text": t, "paragraph_index": i})
        for i, t in enumerate(TEXTS)
    ])
    return qdrant


def dense_of(client, collection, point_id):
    return int(np.argmax(client.retrieve(collection, [point_id], with_vectors=True)[0].vector[cfg.DENSE_VECTOR_NAME]))


def test_first_embed_creates_the_collection_and_the_alias(qdrant):
    embed_service._ensure_collection(qdrant)
    assert qdrant_setup.alias_target(qdrant) == cfg.QDRANT_INITIAL_COLLECTION
    assert qdrant.collection_exists(cfg.QDRANT_INITIAL_COLLECTION)


def test_a_collection_that_predates_the_alias_is_adopted_with_its_data(qdrant):
    qdrant_setup.create_collection(qdrant, cfg.QDRANT_INITIAL_COLLECTION)
    qdrant.upsert(cfg.QDRANT_INITIAL_COLLECTION, points=[models.PointStruct(id=1, vector={cfg.DENSE_VECTOR_NAME: UNIT_0}, payload={"text": "cu"})])
    qdrant_setup.ensure_alias(qdrant)
    assert qdrant_setup.alias_target(qdrant) == cfg.QDRANT_INITIAL_COLLECTION
    assert qdrant.count(cfg.QDRANT_COLLECTION).count == 1


def test_reindex_copies_every_point_re_embeds_it_and_moves_the_alias(seeded, monkeypatch):
    monkeypatch.setattr(embed_service.encoders, "encode_texts", vectors(1))  # model mới
    result = embed_service.reindex("quy_dinh_moi")
    assert result == {"old": cfg.QDRANT_INITIAL_COLLECTION, "new": "quy_dinh_moi", "points": 3}
    assert qdrant_setup.alias_target(seeded) == "quy_dinh_moi"
    assert seeded.count(cfg.QDRANT_COLLECTION).count == 3
    assert [p.payload["text"] for p in seeded.retrieve("quy_dinh_moi", [1, 2, 3])] == TEXTS  # giữ id và payload
    assert dense_of(seeded, "quy_dinh_moi", 1) == 1
    assert dense_of(seeded, cfg.QDRANT_INITIAL_COLLECTION, 1) == 0  # bản cũ còn nguyên để quay lại
    assert seeded.retrieve("quy_dinh_moi", [1], with_vectors=True)[0].vector.get(cfg.BM25_VECTOR_NAME) is not None


def test_a_failed_reindex_leaves_the_old_collection_serving_and_removes_the_half_built_one(seeded, monkeypatch):
    def boom(texts, batch_size=None):
        raise RuntimeError("CUDA error: unknown error")

    monkeypatch.setattr(embed_service.encoders, "encode_texts", boom)
    with pytest.raises(RuntimeError):
        embed_service.reindex("quy_dinh_moi")
    assert qdrant_setup.alias_target(seeded) == cfg.QDRANT_INITIAL_COLLECTION
    assert not seeded.collection_exists("quy_dinh_moi")


def test_the_alias_does_not_move_when_the_new_collection_lost_points(seeded, monkeypatch):
    real_upsert = seeded.upsert
    monkeypatch.setattr(seeded, "upsert", lambda collection_name, points, **kw: real_upsert(collection_name, points=points[:-1], **kw))
    with pytest.raises(RuntimeError, match="không đổi alias"):
        embed_service.reindex("quy_dinh_moi")
    assert qdrant_setup.alias_target(seeded) == cfg.QDRANT_INITIAL_COLLECTION
    assert not seeded.collection_exists("quy_dinh_moi")


def test_a_clash_with_an_existing_collection_does_not_delete_it(seeded):
    qdrant_setup.create_collection(seeded, "da_co")
    with pytest.raises(Exception):
        embed_service.reindex("da_co")
    assert seeded.collection_exists("da_co")


def test_writes_wait_until_the_reindex_has_finished(seeded, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(texts, batch_size=None):
        started.set()
        assert release.wait(5)
        return vectors(1)(texts)

    monkeypatch.setattr(embed_service.encoders, "encode_texts", slow)
    worker = threading.Thread(target=embed_service.reindex, args=("quy_dinh_moi",))
    worker.start()
    assert started.wait(5)
    deleted = threading.Thread(target=embed_service.delete_document_vectors, args=(7,))
    deleted.start()
    time.sleep(0.3)
    assert deleted.is_alive()  # đang chờ khóa: chưa xóa gì ở collection cũ
    assert seeded.count(cfg.QDRANT_COLLECTION).count == 3  # truy vấn vẫn đọc trọn collection cũ
    release.set()
    worker.join(5)
    deleted.join(5)
    assert seeded.count(cfg.QDRANT_COLLECTION).count == 0  # xóa chạy sau khi đổi alias nên trúng collection mới
    assert seeded.count("quy_dinh_moi").count == 0


def test_reindex_without_any_collection_is_an_error(qdrant):
    with pytest.raises(RuntimeError, match="Chưa có collection"):
        embed_service.reindex("quy_dinh_moi")


def test_reindex_endpoint_reports_the_swap_or_a_500(monkeypatch):
    INTERNAL = internal_token(monkeypatch)
    client = TestClient(api.app)
    monkeypatch.setattr(embed_service, "reindex", lambda: {"old": "a", "new": "b", "points": 3})
    assert client.post("/reindex", headers=INTERNAL).json() == {"old": "a", "new": "b", "points": 3}

    def boom():
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(embed_service, "reindex", boom)
    assert client.post("/reindex", headers=INTERNAL).status_code == 500

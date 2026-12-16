"""Module upsert (embed + index) đoạn văn bản vào Qdrant.

Được gọi từ:
  - API endpoint POST /embed  (FE hoặc admin trigger thủ công)
  - RabbitMQ consumer: nhận job từ file-service sau khi OCR xong

Mỗi tài liệu được làm sạch và chia chunk theo Chương/Điều/khoản (xem chunker.py), encode bằng model embedding (EMBED_MODEL, dense, sentence-transformers) và tính vector BM25 (bm25.py),
rồi upsert vào collection mà alias `cfg.QDRANT_COLLECTION` đang trỏ tới (`reindex` đổi collection đó nguyên tử).
"""
import logging
import threading
import time
import uuid
from typing import Optional

from qdrant_client import QdrantClient, models

from .. import bm25
from .. import config as cfg
from .. import qdrant_setup
from ..models import encoders
from . import chunker

log = logging.getLogger("uvicorn.error")

# Qdrant client dùng chung (lazy init)
_qdrant: Optional[QdrantClient] = None


def _get_qdrant() -> QdrantClient:
    global _qdrant
    if _qdrant is None:
        _qdrant = QdrantClient(url=cfg.QDRANT_URL)
    return _qdrant


# Ghi (embed, xóa, prune) và dựng lại chỉ mục loại trừ nhau: tài liệu vào collection cũ giữa lúc đang sao chép sẽ mất khi đổi alias.
# shortcut: khóa trong một tiến trình; chạy nhiều bản sao ai-service thì cần khóa ngoài tiến trình (vd. một job reindex đứng riêng).
_write_lock = threading.RLock()


def _ensure_collection(client: QdrantClient):
    """Tạo collection thật và alias nếu chưa có."""
    qdrant_setup.ensure_alias(client)
    if qdrant_setup.alias_target(client) is not None:
        for field in (cfg.FIELD_KHOA_TU, cfg.FIELD_KHOA_DEN):  # idempotent; bổ sung cho collection tạo trước đây
            client.create_payload_index(cfg.QDRANT_COLLECTION, field_name=field, field_schema=models.PayloadSchemaType.INTEGER)
        qdrant_setup.ensure_store_index(client, cfg.QDRANT_COLLECTION)
        return
    log.info("Tạo collection '%s' (alias '%s')...", cfg.QDRANT_INITIAL_COLLECTION, cfg.QDRANT_COLLECTION)
    qdrant_setup.create_collection(client, cfg.QDRANT_INITIAL_COLLECTION)
    qdrant_setup.point_alias(client, cfg.QDRANT_INITIAL_COLLECTION)


def reindex(new_collection: Optional[str] = None) -> dict:
    """Dựng lại chỉ mục vào một collection mới rồi trỏ alias sang nó trong một yêu cầu.

    Truy vấn đọc qua alias nên luôn thấy trọn collection cũ hoặc trọn collection mới, không thấy bản dựng dở. Ghi (embed, xóa, prune)
    chờ đến khi xong, nên không tài liệu nào vào collection cũ rồi mất ở collection mới. Lỗi giữa chừng hoặc số điểm không khớp thì xóa
    collection dở dang và collection cũ vẫn phục vụ. Vector tính lại từ `text` trong payload (đổi model embedding, tham số HNSW,
    cách tách từ BM25); đổi cách chia chunk thì phải embed lại từ văn bản gốc. Collection cũ được giữ để quay lại.
    """
    client = _get_qdrant()
    qdrant_setup.ensure_alias(client)
    old = qdrant_setup.alias_target(client)
    if old is None:
        raise RuntimeError("Chưa có collection nào để dựng lại")
    new = new_collection or f"{cfg.QDRANT_INITIAL_COLLECTION}_{time.strftime('%Y%m%d%H%M%S')}"
    copied, created = 0, False
    with _write_lock:
        try:
            qdrant_setup.create_collection(client, new)
            created = True  # chỉ dọn collection do chính lượt này tạo, không đụng collection trùng tên có sẵn
            offset = None
            while True:
                points, offset = client.scroll(old, limit=cfg.UPSERT_BATCH_SIZE, offset=offset, with_payload=True, with_vectors=False)
                if points:
                    texts = [p.payload["text"] for p in points]
                    dense = encoders.encode_texts(texts)
                    client.upsert(new, points=[
                        models.PointStruct(id=p.id, vector={cfg.DENSE_VECTOR_NAME: d.tolist(), **bm25.doc_vectors(t)}, payload=p.payload)
                        for p, t, d in zip(points, texts, dense, strict=True)
                    ])
                    copied += len(points)
                if offset is None:
                    break
            expected = client.count(old, exact=True).count
            got = client.count(new, exact=True).count
            if got != expected:
                raise RuntimeError(f"Collection mới có {got} điểm, collection cũ có {expected}: không đổi alias")
            qdrant_setup.point_alias(client, new)
        except Exception:
            if created:
                client.delete_collection(new)
            raise
    log.info("Reindex xong: alias '%s' trỏ từ '%s' sang '%s' (%d điểm)", cfg.QDRANT_COLLECTION, old, new, copied)
    return {"old": old, "new": new, "points": copied}


def embed_document(
    *,
    document_id: int,
    text: str,
    source: str,
    kho: Optional[str] = None,
    hieu_luc_tu: Optional[str] = None,
    hieu_luc_den: Optional[str] = None,
    managed: bool = False,
) -> dict:
    """Embed toàn bộ văn bản của một tài liệu và upsert vào Qdrant.

    Args:
        document_id: ID tài liệu trong file-service (dùng để idempotent delete-then-insert).
        text: Toàn bộ văn bản đã trích xuất (từ OCR hoặc parse).
        source: Tên tài liệu hiển thị cho người dùng (VD: "Quy chế đào tạo 2024").
        kho: Nhãn kho (VD: "tuyen_sinh", "dao_tao").
        hieu_luc_tu / hieu_luc_den: Ngày hiệu lực ISO-8601 (VD: "2024-01-01T00:00:00").
        managed: True nếu tài liệu do file-service quản lý (cho phép PRUNE tự dọn).

    Returns:
        {"upserted": <số đoạn đã index>, "paragraphs": <tổng số đoạn>}
    """
    if not text or not text.strip():
        log.warning("embed_document: tài liệu %d không có văn bản, bỏ qua.", document_id)
        return {"upserted": 0, "paragraphs": 0}

    chunks = chunker.chunk_document(text, source)
    paragraphs = [c.text for c in chunks]
    meta = chunker.infer_metadata(source)
    if not paragraphs:
        return {"upserted": 0, "paragraphs": 0}

    log.info("Bắt đầu embed tài liệu id=%d source='%s' (%d đoạn)", document_id, source, len(paragraphs))

    client = _get_qdrant()
    _ensure_collection(client)
    # Encode trước khi xóa: encode lỗi (CUDA...) thì vector cũ còn nguyên, không mất cả tài liệu
    all_dense = encoders.encode_texts(paragraphs)
    total_upserted = 0
    with _write_lock:
        # Embed lại (sau OCR lại) phải thay vector cũ, không được chồng lên
        delete_document_vectors(document_id)
        for batch_start in range(0, len(paragraphs), cfg.UPSERT_BATCH_SIZE):
            batch = paragraphs[batch_start: batch_start + cfg.UPSERT_BATCH_SIZE]
            dense_vecs = all_dense[batch_start: batch_start + len(batch)]

            points = []
            for i, (para, dvec) in enumerate(zip(batch, dense_vecs, strict=True)):
                payload = {
                    "document_id": document_id,
                    "source": source,
                    "text": para,
                    "paragraph_index": batch_start + i,
                    **meta,
                }
                if chunks[batch_start + i].dieu:
                    payload["dieu"] = chunks[batch_start + i].dieu
                if chunks[batch_start + i].chuong:
                    payload["chuong"] = chunks[batch_start + i].chuong
                if chunks[batch_start + i].trang:
                    payload["trang"] = chunks[batch_start + i].trang
                    payload["trang_cuoi"] = chunks[batch_start + i].trang_cuoi
                if kho:
                    payload[cfg.FIELD_KHO] = kho
                if hieu_luc_tu:
                    payload[cfg.FIELD_HIEU_LUC_TU] = hieu_luc_tu
                if hieu_luc_den:
                    payload[cfg.FIELD_HIEU_LUC_DEN] = hieu_luc_den
                if managed:
                    payload["managed"] = True

                vector = {cfg.DENSE_VECTOR_NAME: dvec.tolist(), **bm25.doc_vectors(para)}

                points.append(models.PointStruct(id=str(uuid.uuid4()), vector=vector, payload=payload))

            client.upsert(collection_name=cfg.QDRANT_COLLECTION, points=points)
            total_upserted += len(points)
            log.info("  Upsert batch %d-%d xong (%d/%d đoạn)",
                     batch_start, batch_start + len(batch) - 1, total_upserted, len(paragraphs))

    log.info("Embed tài liệu %d hoàn tất: %d/%d đoạn đã index.", document_id, total_upserted, len(paragraphs))
    return {"upserted": total_upserted, "paragraphs": len(paragraphs)}


def prune_vectors(keep_ids: set[int]) -> list[int]:
    """Xóa vector của mọi tài liệu không còn trong `keep_ids` (job DELETE bị mất, hoặc file bị xóa thẳng khỏi SeaweedFS).
    Trả về các document_id đã dọn."""
    if not keep_ids:
        # file-service báo không còn tài liệu nào nhiều khả năng là DB bị reset, không phải xóa sạch; vector có thể là bản duy nhất còn lại
        log.warning("Bỏ qua prune: danh sách tài liệu còn tồn tại rỗng.")
        return []
    client = _get_qdrant()
    if not client.collection_exists(cfg.QDRANT_COLLECTION):
        return []  # collection mới (đổi model/tên), chưa embed tài liệu nào nên không có gì để dọn
    in_qdrant, offset = set(), None
    while True:
        # shortcut: quét hết payload mỗi lượt (document_id chưa có payload index để facet); hàng chục nghìn điểm thì tạo index rồi dùng facet
        points, offset = client.scroll(cfg.QDRANT_COLLECTION, limit=1000, offset=offset, with_payload=["document_id", "managed"], with_vectors=False)
        in_qdrant |= {
            p.payload["document_id"]
            for p in points
            if p.payload and p.payload.get("managed") is True and "document_id" in p.payload
        }
        if offset is None:
            break
    stale = sorted(in_qdrant - set(keep_ids))
    pruned = []
    for document_id in stale:
        try:
            delete_document_vectors(document_id)
            pruned.append(document_id)
        except Exception as e:
            log.warning("Prune: lỗi khi xóa vector tài liệu %d: %s", document_id, e)
    if pruned:
        log.info("Prune: đã xóa vector mồ côi của các tài liệu %s", pruned)
    return pruned


def sync_stores(stores: dict) -> None:
    """Ghi payload `kho` theo file-service (`{document_id: mã kho}`); chỉ đụng điểm đang lệch nên chạy lặp lại được."""
    client = _get_qdrant()
    if not stores or not client.collection_exists(cfg.QDRANT_COLLECTION):
        return
    by_store = {}
    for document_id, store in stores.items():
        by_store.setdefault(store, []).append(int(document_id))
    with _write_lock:
        for store, ids in by_store.items():
            client.set_payload(
                cfg.QDRANT_COLLECTION,
                payload={cfg.FIELD_KHO: store},
                points=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchAny(any=ids))],
                    must_not=[models.FieldCondition(key=cfg.FIELD_KHO, match=models.MatchValue(value=store))],
                ),
            )


def delete_document_vectors(document_id: int) -> int:
    """Xóa toàn bộ vector của tài liệu khỏi Qdrant. Trả về 1 nếu thành công (hoặc 0 nếu collection chưa có), ném lỗi nếu Qdrant thất bại."""
    client = _get_qdrant()
    if hasattr(client, "collection_exists") and not client.collection_exists(cfg.QDRANT_COLLECTION):
        return 0
    try:
        with _write_lock:
            result = client.delete(
                collection_name=cfg.QDRANT_COLLECTION,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
                    )
                ),
            )
        log.info("Đã xóa vector tài liệu %d khỏi Qdrant (status=%s)", document_id, result.status)
        return 1
    except Exception as e:
        log.error("Lỗi khi xóa vector tài liệu %d: %s", document_id, e)
        raise

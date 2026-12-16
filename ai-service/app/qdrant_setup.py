"""Tạo collection Qdrant và kiểm tra các nhánh hybrid có trong collection.

Chỉ cần qdrant_client + config (không nạp model).
"""
import logging
from typing import Iterable, Optional

from qdrant_client import QdrantClient, models

from . import config as cfg

log = logging.getLogger("uvicorn.error")


def create_collection(client: QdrantClient, name: str):
    """Tạo collection mới đủ dense + bm25 và payload index. Gọi khi collection chưa tồn tại."""
    client.create_collection(
        collection_name=name,
        vectors_config={
            cfg.DENSE_VECTOR_NAME: models.VectorParams(
                size=cfg.EMBED_DIM,
                distance=models.Distance.COSINE,
                hnsw_config=models.HnswConfigDiff(m=cfg.HNSW_M, ef_construct=cfg.HNSW_EF_CONSTRUCT),
                on_disk=False,
            )
        },
        sparse_vectors_config={
            # BM25: Qdrant nhân IDF lúc truy vấn, bm25.py chỉ tạo phần tf
            cfg.BM25_VECTOR_NAME: models.SparseVectorParams(
                index=models.SparseIndexParams(on_disk=False), modifier=models.Modifier.IDF
            ),
        },
        optimizers_config=models.OptimizersConfigDiff(indexing_threshold=cfg.INDEXING_THRESHOLD),
    )
    # Tạo payload index để filter nhanh
    ensure_store_index(client, name)
    for field in (cfg.FIELD_DOI_TUONG, cfg.FIELD_LOAI_VAN_BAN):
        client.create_payload_index(name, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD)
    for field in (cfg.FIELD_HIEU_LUC_TU, cfg.FIELD_HIEU_LUC_DEN):
        client.create_payload_index(name, field_name=field, field_schema=models.PayloadSchemaType.DATETIME)
    for field in (cfg.FIELD_KHOA_TU, cfg.FIELD_KHOA_DEN):
        client.create_payload_index(name, field_name=field, field_schema=models.PayloadSchemaType.INTEGER)


def ensure_store_index(client: QdrantClient, name: str):
    """Index của `kho` (mọi truy vấn của người dùng đều lọc theo nó). `is_tenant`: Qdrant xếp điểm cùng kho cạnh nhau trên đĩa."""
    client.create_payload_index(name, field_name=cfg.FIELD_KHO,
                                field_schema=models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True))


def alias_target(client: QdrantClient, alias: Optional[str] = None) -> Optional[str]:
    """Collection thật mà alias đang trỏ tới; None nếu alias chưa có."""
    alias = alias or cfg.QDRANT_COLLECTION
    return next((a.collection_name for a in client.get_aliases().aliases if a.alias_name == alias), None)


def point_alias(client: QdrantClient, collection: str, alias: Optional[str] = None):
    """Trỏ alias sang `collection` trong MỘT yêu cầu (xóa alias cũ và tạo alias mới cùng lúc), nên truy vấn không bao giờ gặp lúc alias vắng."""
    alias = alias or cfg.QDRANT_COLLECTION
    ops = [models.CreateAliasOperation(create_alias=models.CreateAlias(collection_name=collection, alias_name=alias))]
    if alias_target(client, alias) is not None:
        ops.insert(0, models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias)))
    client.update_collection_aliases(change_aliases_operations=ops)


def ensure_alias(client: QdrantClient):
    """Collection tạo trước khi có alias: gắn alias vào nó để truy vấn qua alias vẫn đọc đúng dữ liệu cũ."""
    if alias_target(client) is None and client.collection_exists(cfg.QDRANT_INITIAL_COLLECTION):
        point_alias(client, cfg.QDRANT_INITIAL_COLLECTION)
        log.info("Gắn alias '%s' vào collection có sẵn '%s'", cfg.QDRANT_COLLECTION, cfg.QDRANT_INITIAL_COLLECTION)


def vector_names(client: QdrantClient, name: str) -> set[str]:
    """Tên các vector (dense và bm25) mà collection khai báo."""
    params = client.get_collection(name).config.params
    dense = set(params.vectors) if isinstance(params.vectors, dict) else set()  # vector không tên thì không có khóa
    return dense | set(params.sparse_vectors or {})


def missing_legs(client: QdrantClient, name: str, legs: Iterable[str]) -> list[str]:
    present = vector_names(client, name)
    return [leg for leg in legs if cfg.HYBRID_LEG_VECTORS[leg] not in present]


def validate_legs(client: QdrantClient, name: Optional[str] = None, legs: Optional[Iterable[str]] = None):
    """Lúc khởi động: mọi nhánh trong HYBRID_LEGS phải có vector tương ứng trong collection, nếu không thì báo lỗi.

    Qdrant chưa sẵn sàng hoặc collection chưa tồn tại thì chỉ cảnh báo/ghi log, không chặn khởi động
    (collection sẽ được tạo đủ dense/bm25 ở lần embed đầu tiên).
    """
    name = name or cfg.QDRANT_COLLECTION
    legs = tuple(legs or cfg.HYBRID_LEGS)
    try:
        if not client.collection_exists(name):
            log.info("Collection '%s' chưa tồn tại, sẽ tạo ở lần embed đầu tiên. Nhánh hybrid: %s", name, ", ".join(legs))
            return
        missing = missing_legs(client, name, legs)
    except Exception as e:
        log.warning("Không kiểm tra được nhánh hybrid của collection '%s' (Qdrant %s): %s", name, cfg.QDRANT_URL, e)
        return
    if missing:
        raise RuntimeError(
            f"Collection '{name}' thiếu vector cho nhánh {', '.join(missing)} "
            f"(HYBRID_LEGS={','.join(legs)}). Embed lại tài liệu vào collection tạo bằng "
            f"qdrant_setup.create_collection, hoặc bỏ nhánh đó khỏi HYBRID_LEGS."
        )
    log.info("Nhánh hybrid đang dùng: %s (collection '%s')", ", ".join(legs), name)

"""RabbitMQ consumer chạy trong background thread, nhận job embed từ file-service.

Khi file-service hoàn thành OCR, nó publish một message vào exchange `file-service.embed`
với routing key `embed.jobs`. Consumer này lắng nghe queue `ai-service.embed.jobs`,
tải văn bản từ file-service qua HTTP, rồi gọi embed_service.embed_document().

Biến môi trường:
    RABBITMQ_URL     amqp://user:pass@host:5672/   (mặc định amqp://guest:guest@localhost:5672/)
    FILE_SERVICE_URL http://file-service:8080        (để tải văn bản)

Broker chưa lên hoặc mất kết nối thì consumer tự thử lại sau RETRY_DELAY giây.
"""
import json
import logging
import os
import threading
import time
from functools import partial
from typing import Optional

import httpx

from .. import config as cfg
from . import embed_service

log = logging.getLogger("uvicorn.error")

RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
FILE_SERVICE_URL = os.environ.get("FILE_SERVICE_URL", "http://localhost:8080")

EMBED_EXCHANGE = "file-service.embed"
EMBED_QUEUE = "ai-service.embed.jobs"
EMBED_ROUTING_KEY = "embed.jobs"
EMBED_DEAD_QUEUE = "ai-service.embed.jobs.dead"

MAX_RETRIES = 3
RETRY_DELAY = 5  # giây


def _fetch_document_text(document_id: int) -> Optional[str]:
    """Gọi file-service GET /api/documents/{id}/text để lấy văn bản đã OCR."""
    url = f"{FILE_SERVICE_URL}/api/documents/{document_id}/text"
    resp = httpx.get(url, timeout=30, headers={"X-Internal-Token": cfg.INTERNAL_TOKEN})
    if resp.status_code == 404:
        log.info("Tài liệu %d không còn tồn tại (404), bỏ qua job embed.", document_id)
        return None
    resp.raise_for_status()
    return resp.json().get("text")


def _sync_stores():
    """Đưa payload `kho` trong Qdrant về đúng file-service. Đọc lúc chạy chứ không lấy từ message, để job cũ nằm chờ trong
    hàng đợi không ghi lại quyền cũ. Lỗi thì chỉ ghi log: lượt PRUNE sau (mỗi 60s) làm lại."""
    try:
        resp = httpx.get(f"{FILE_SERVICE_URL}/api/documents", timeout=30, headers={"X-Internal-Token": cfg.INTERNAL_TOKEN})
        resp.raise_for_status()
        embed_service.sync_stores({d["id"]: d["store"] for d in resp.json() if d.get("store")})
    except Exception as e:
        log.warning("Chưa đồng bộ được kho của tài liệu (%s)", type(e).__name__)


def _process_job(body: dict):
    """Xử lý một job embed (UPSERT, DELETE hoặc PRUNE)."""
    document_id = body.get("documentId")
    action = body.get("action", "UPSERT")

    if action == "PRUNE":
        embed_service.prune_vectors(set(body.get("keepIds") or []))
        _sync_stores()
        return

    if action == "DELETE":
        log.info("Nhận yêu cầu xóa vector Qdrant cho tài liệu %s", document_id)
        embed_service.delete_document_vectors(document_id)
        return

    source = body.get("source", f"Tài liệu #{document_id}")
    kho = body.get("kho")
    hieu_luc_tu = body.get("hieuLucTu")
    hieu_luc_den = body.get("hieuLucDen")
    text = body.get("text")

    # Nếu message không kèm text thì lấy từ file-service
    if not text:
        text = _fetch_document_text(document_id)

    if not text:
        log.warning("Không có văn bản cho tài liệu %d, bỏ qua job embed.", document_id)
        return

    embed_service.embed_document(
        document_id=document_id,
        text=text,
        source=source,
        kho=kho,
        hieu_luc_tu=hieu_luc_tu,
        hieu_luc_den=hieu_luc_den,
        managed=True,
    )
    _sync_stores()  # kho có thể đã đổi trong lúc embed


def _work(connection, channel, delivery_tag, body_bytes):
    """Chạy trong worker thread riêng để thread pika vẫn trả lời AMQP heartbeat khi embed lâu."""
    try:
        body = json.loads(body_bytes)
    except (ValueError, TypeError):
        log.error("Embed: bỏ message JSON không hợp lệ")
        verdict = partial(channel.basic_ack, delivery_tag=delivery_tag)
    else:
        try:
            log.info("Nhận embed job: %s", {**body, "keepIds": len(body["keepIds"])} if body.get("keepIds") else body)
            _process_job(body)
            verdict = partial(channel.basic_ack, delivery_tag=delivery_tag)
        except Exception as e:
            log.error("Lỗi xử lý embed job: %s. Trả job về hàng đợi sau %ds...", e, RETRY_DELAY, exc_info=True)
            time.sleep(RETRY_DELAY)
            verdict = partial(channel.basic_nack, delivery_tag=delivery_tag, requeue=True)
    try:
        connection.add_callback_threadsafe(verdict)
    except Exception as e:
        log.error("Embed: không gửi được ack/nack (%s)", type(e).__name__)


def _run_consumer():
    """Vòng lặp consumer với reconnect tự động."""
    try:
        import pika
    except ImportError:
        log.warning("pika chưa được cài, RabbitMQ consumer không khởi động. Cài bằng: pip install pika")
        return

    while True:
        connection = None
        try:
            log.info("RabbitMQ embed consumer: đang kết nối đến %s...", RABBITMQ_URL)
            params = pika.URLParameters(RABBITMQ_URL)
            params.heartbeat = 60
            connection = pika.BlockingConnection(params)
            channel = connection.channel()

            # Khai báo exchange và queue (idempotent)
            channel.exchange_declare(exchange=EMBED_EXCHANGE, exchange_type="direct", durable=True)
            channel.exchange_declare(exchange=f"{EMBED_EXCHANGE}.dead", exchange_type="direct", durable=True)
            channel.queue_declare(
                queue=EMBED_DEAD_QUEUE,
                durable=True,
            )
            channel.queue_bind(exchange=f"{EMBED_EXCHANGE}.dead", queue=EMBED_DEAD_QUEUE, routing_key=EMBED_ROUTING_KEY)
            channel.queue_declare(
                queue=EMBED_QUEUE,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": f"{EMBED_EXCHANGE}.dead",
                    "x-dead-letter-routing-key": EMBED_ROUTING_KEY,
                    "x-delivery-limit": MAX_RETRIES,
                    "x-queue-type": "quorum",
                },
            )
            channel.queue_bind(exchange=EMBED_EXCHANGE, queue=EMBED_QUEUE, routing_key=EMBED_ROUTING_KEY)
            channel.basic_qos(prefetch_count=1)

            log.info("RabbitMQ embed consumer sẵn sàng, đang lắng nghe queue '%s'.", EMBED_QUEUE)

            def on_message(ch, method, properties, body_bytes):
                threading.Thread(
                    target=_work,
                    args=(connection, ch, method.delivery_tag, body_bytes),
                    name="embed-job",
                    daemon=True,
                ).start()

            channel.basic_consume(queue=EMBED_QUEUE, on_message_callback=on_message)
            channel.start_consuming()

        except Exception as e:
            log.error("RabbitMQ embed consumer lỗi: %s. Thử lại sau %ds...", e, RETRY_DELAY)
            time.sleep(RETRY_DELAY)
        finally:
            if connection is not None and getattr(connection, "is_open", False):
                try:
                    connection.close()
                except Exception:
                    pass


def start_consumer():
    """Khởi động consumer trong daemon thread."""
    t = threading.Thread(target=_run_consumer, name="embed-consumer", daemon=True)
    t.start()
    log.info("RabbitMQ embed consumer thread đã khởi động.")

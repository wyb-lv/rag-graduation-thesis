"""Module TTS (Text-to-Speech): chuẩn hóa văn bản học vụ HSU, phân đoạn câu thông minh,
Circuit Breaker chống nghẽn Edge-TTS, prefetch song song và cache LRU trên server
để giảm độ trễ phát âm thanh đầu tiên (TTFB ~0.2–0.4s).
"""
import asyncio
from collections import OrderedDict
import logging
import re
import time
from typing import AsyncIterator, Iterator, List, Optional, Tuple
from starlette.concurrency import iterate_in_threadpool
import edge_tts
import httpx

from .. import config as cfg, texts

log = logging.getLogger("uvicorn.error")
_EDGE_TTS_SEM = asyncio.Semaphore(1)

# Circuit Breaker: Khi máy chủ Microsoft Edge-TTS chặn/đóng kết nối (NoAudioReceived),
# tự động ngắt mạch sang Google TTS trực tiếp trong 300s để không tốn thời gian chờ timeout ở các câu tiếp theo.
_EDGE_TTS_COOLDOWN_SECONDS = 300.0
_edge_tts_cooldown_until: float = 0.0

# Cooldown 60s nếu ElevenLabs TTS gặp lỗi auth/quota (401/402/429) để fallback ngay sang Google TTS
_ELEVENLABS_TTS_COOLDOWN_S = 60.0
_elevenlabs_tts_cooldown_until: float = 0.0

# Shared HTTP client giữ kết nối Keep-Alive (ElevenLabs / Google TTS), gắn theo event loop đang chạy
_http_client: Optional[httpx.AsyncClient] = None
_http_client_loop: Optional[asyncio.AbstractEventLoop] = None

# Cache LRU trên RAM cho từng phân đoạn câu đã tổng hợp: (provider, segment, voice, rate) -> mp3_bytes
_TTS_CACHE: "OrderedDict[Tuple[str, str, str, str], bytes]" = OrderedDict()
_TTS_CACHE_MAX = 128

# ==============================================================================
# HẰNG SỐ CHUẨN HÓA VĂN BẢN HỌC VỤ (DÀNH CHO TTS PHÁP QUY HSU)
# ==============================================================================
ACADEMIC_TTS_RULES: List[Tuple[re.Pattern, str]] = texts.read_rules("tts_rules.jsonl", "replace")


def _get_http_client() -> httpx.AsyncClient:
    """Lấy hoặc khởi tạo httpx.AsyncClient dùng chung (Keep-Alive connection pool)."""
    global _http_client, _http_client_loop
    loop = asyncio.get_running_loop()
    if _http_client is None or _http_client.is_closed or _http_client_loop is not loop:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=4.0),
            headers={"User-Agent": "Mozilla/5.0"},
            limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
        )
        _http_client_loop = loop
    return _http_client


async def close() -> None:
    """Đóng httpx.AsyncClient dùng chung khi tắt server."""
    global _http_client, _http_client_loop
    client, _http_client = _http_client, None
    _http_client_loop = None
    if client is not None and not client.is_closed:
        await client.aclose()


def normalize_academic_text(text: str) -> str:
    """Chuẩn hóa ký hiệu viết tắt & mã văn bản học vụ HSU trước khi đưa vào bộ đọc TTS."""
    if not text:
        return ""
    cleaned = text
    for pattern, replacement in ACADEMIC_TTS_RULES:
        cleaned = pattern.sub(replacement, cleaned)
    cleaned = re.sub(r"[#*`_~]+", "", cleaned)
    cleaned = re.sub(r"\|+", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def is_speakable_text(text: str) -> bool:
    """Kiểm tra văn bản có chứa chữ cái hoặc số để phát âm hay không.
    Tránh gửi các chuỗi chỉ có dấu câu như '.', '...', '-', ':' sang Edge-TTS gây lỗi NoAudioReceived.
    """
    if not text:
        return False
    return bool(re.search(r"[a-zA-Z0-9à-ỹÀ-Ỹ]", text))


def _split_tts_sentences(text: str, max_chars: int = 180) -> List[str]:
    """Chia văn bản dài thành các câu/cụm ngắn <= max_chars."""
    parts: List[str] = []
    for raw_sentence in re.split(r"(?<=[.!?;:])\s+|\n+", text):
        sentence = raw_sentence.strip()
        if not sentence:
            continue
        while len(sentence) > max_chars:
            split_idx = sentence.rfind(" ", 0, max_chars)
            if split_idx <= 0:
                split_idx = max_chars
            parts.append(sentence[:split_idx].strip())
            sentence = sentence[split_idx:].strip()
        if sentence:
            parts.append(sentence)
    return parts


def _split_stream_segments(text: str, first_max_chars: int = 120, next_max_chars: int = 280) -> List[str]:
    """Phân đoạn thông minh trên server:
    - Đoạn đầu tiên ngắn (<= 120 ký tự) để trả byte âm thanh đầu tiên trong ~0.25–0.4s.
    - Các đoạn tiếp theo gộp câu vừa phải (<= 280 ký tự) để prefetch mượt mà ở nền.
    """
    raw_sentences = [s for s in _split_tts_sentences(text, max_chars=next_max_chars) if is_speakable_text(s)]
    if not raw_sentences:
        return []

    segments: List[str] = []
    first = raw_sentences[0]
    if len(first) > first_max_chars:
        comma_idx = first.rfind(",", 0, first_max_chars)
        split_idx = comma_idx + 1 if comma_idx > 35 else first.rfind(" ", 0, first_max_chars)
        if split_idx <= 0:
            split_idx = first_max_chars
        segments.append(first[:split_idx].strip())
        remainder = first[split_idx:].strip()
        rest_sentences = ([remainder] if is_speakable_text(remainder) else []) + raw_sentences[1:]
    else:
        segments.append(first)
        rest_sentences = raw_sentences[1:]

    buf = ""
    for sent in rest_sentences:
        if not buf:
            buf = sent
        elif len(buf) + 1 + len(sent) <= next_max_chars:
            buf = f"{buf} {sent}"
        else:
            segments.append(buf)
            buf = sent
    if buf:
        segments.append(buf)

    return segments


def _cache_get(key: Tuple[str, str, str, str]) -> Optional[bytes]:
    if key in _TTS_CACHE:
        _TTS_CACHE.move_to_end(key)
        return _TTS_CACHE[key]
    return None


def _cache_put(key: Tuple[str, str, str, str], data: bytes) -> None:
    if not data:
        return
    _TTS_CACHE[key] = data
    _TTS_CACHE.move_to_end(key)
    while len(_TTS_CACHE) > _TTS_CACHE_MAX:
        _TTS_CACHE.popitem(last=False)


def _resolve_elevenlabs_voice_id(voice: str) -> str:
    """Map tên voice mặc định/Edge (vi-VN-*) sang ELEVENLABS_VOICE_ID; giữ nguyên nếu caller truyền ID riêng."""
    if not voice or voice == cfg.TTS_VOICE or voice.startswith("vi-VN-"):
        return cfg.ELEVENLABS_VOICE_ID
    return voice


async def _stream_elevenlabs_chunks(segment: str, voice_id: str) -> AsyncIterator[bytes]:
    """Stream từng chunk MP3 từ ElevenLabs Flash v2.5 qua shared Keep-Alive httpx client."""
    client = _get_http_client()
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream"
    async with client.stream(
        "POST",
        url,
        params={"output_format": "mp3_44100_128"},
        headers={
            "xi-api-key": cfg.ELEVENLABS_API_KEY,
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        },
        json={
            "text": segment,
            "model_id": cfg.ELEVENLABS_TTS_MODEL,
            "language_code": "vi",
        },
    ) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            if chunk:
                yield chunk


async def _fallback_google_tts_chunks(text: str) -> AsyncIterator[bytes]:
    """Fallback sang Google Translate TTS (tiếng Việt) qua persistent httpx client.
    Tải song song các cụm câu nhưng yield ngay khi cụm đầu tiên hoàn tất để giảm tối đa TTFB.
    """
    segments = [s for s in _split_tts_sentences(text, max_chars=180) if is_speakable_text(s)]
    if not segments:
        return
    client = _get_http_client()
    sem = asyncio.Semaphore(4)

    async def fetch_seg(seg: str) -> bytes:
        async with sem:
            resp = await client.get(
                "https://translate.googleapis.com/translate_tts",
                params={"ie": "UTF-8", "tl": "vi", "client": "tw-ob", "q": seg},
            )
            if resp.status_code != 200 or not resp.content:
                raise RuntimeError(f"Google TTS HTTP {resp.status_code}")
            return resp.content

    tasks = [asyncio.create_task(fetch_seg(s)) for s in segments]
    try:
        for task in tasks:
            data = await task
            if data:
                yield data
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _stream_single_segment(
    segment: str,
    voice: str,
    rate: str,
) -> AsyncIterator[bytes]:
    """Stream từng frame MP3 của một phân đoạn đơn lẻ (ElevenLabs Flash v2.5 -> Google TTS fallback)."""
    global _edge_tts_cooldown_until, _elevenlabs_tts_cooldown_until

    provider = cfg.TTS_PROVIDER
    cache_key = (provider, segment, voice, rate)
    cached = _cache_get(cache_key)
    if cached is not None:
        yield cached
        return

    collected = bytearray()
    now = time.monotonic()

    # 1. ElevenLabs Flash v2.5 (ưu tiên cao nhất khi TTS_PROVIDER=elevenlabs và có API key)
    if provider == "elevenlabs" and cfg.ELEVENLABS_API_KEY and now >= _elevenlabs_tts_cooldown_until:
        audio_received = False
        try:
            voice_id = _resolve_elevenlabs_voice_id(voice)
            async for chunk in _stream_elevenlabs_chunks(segment, voice_id):
                audio_received = True
                collected.extend(chunk)
                yield chunk
            if audio_received:
                _cache_put(cache_key, bytes(collected))
                return
            log.warning("ElevenLabs TTS trả về rỗng, fallback về Google TTS.")
        except httpx.HTTPStatusError as e:
            if audio_received:
                log.warning("ElevenLabs TTS ngắt giữa chừng (HTTP %d), không lưu cache.", e.response.status_code)
                return
            if e.response.status_code in (401, 402, 429):
                _elevenlabs_tts_cooldown_until = time.monotonic() + _ELEVENLABS_TTS_COOLDOWN_S
            log.warning(
                "ElevenLabs TTS lỗi HTTP %d, fallback về Google TTS.",
                e.response.status_code,
            )
        except Exception as e:
            if audio_received:
                log.warning("ElevenLabs TTS ngắt giữa chừng (%s), không lưu cache.", type(e).__name__)
                return
            log.warning(
                "ElevenLabs TTS lỗi (%s), fallback về Google TTS.",
                type(e).__name__,
            )

    # 2. Edge-TTS (chỉ chạy khi TTS_PROVIDER=edge, hoặc provider khác google mà EDGE_TTS_ENABLED=true)
    if (provider == "edge" or (provider != "google" and cfg.EDGE_TTS_ENABLED)) and now >= _edge_tts_cooldown_until:
        edge_key = ("edge", segment, voice, rate)
        cached_edge = _cache_get(edge_key) if provider != "edge" else None
        if cached_edge is not None:
            yield cached_edge
            return
        async with _EDGE_TTS_SEM:
            if time.monotonic() >= _edge_tts_cooldown_until:
                audio_received = False
                try:
                    communicate = edge_tts.Communicate(
                        text=segment,
                        voice=voice,
                        rate=rate,
                        connect_timeout=2,
                        receive_timeout=2,
                    )
                    stream_iter = communicate.stream().__aiter__()
                    while not audio_received:
                        chunk = await asyncio.wait_for(stream_iter.__anext__(), timeout=1.0)
                        if chunk.get("type") == "audio" and chunk.get("data"):
                            audio_received = True
                            data = chunk["data"]
                            collected.extend(data)
                            yield data
                    async for chunk in stream_iter:
                        if chunk.get("type") == "audio" and chunk.get("data"):
                            data = chunk["data"]
                            collected.extend(data)
                            yield data
                    if audio_received:
                        _cache_put(edge_key, bytes(collected))
                        return
                except StopAsyncIteration:
                    if audio_received:
                        log.warning("Edge-TTS kết thúc sớm giữa chừng, không lưu cache.")
                        return
                    _edge_tts_cooldown_until = time.monotonic() + _EDGE_TTS_COOLDOWN_SECONDS
                    log.warning(
                        "Edge-TTS không trả dữ liệu âm thanh, kích hoạt Circuit Breaker %ds sang Google TTS.",
                        int(_EDGE_TTS_COOLDOWN_SECONDS),
                    )
                except Exception as e:
                    if audio_received:
                        log.warning("Edge-TTS ngắt giữa chừng (%s), không lưu cache.", type(e).__name__)
                        return
                    _edge_tts_cooldown_until = time.monotonic() + _EDGE_TTS_COOLDOWN_SECONDS
                    log.warning(
                        "Edge-TTS phản hồi chậm/lỗi (%s), kích hoạt Circuit Breaker %ds sang Google TTS.",
                        type(e).__name__,
                        int(_EDGE_TTS_COOLDOWN_SECONDS),
                    )

    google_key = ("google", segment, voice, rate)
    cached_google = _cache_get(google_key)
    if cached_google is not None:
        yield cached_google
        return
    try:
        async for chunk in _fallback_google_tts_chunks(segment):
            collected.extend(chunk)
            yield chunk
    except Exception as e:
        log.warning("Google TTS ngắt giữa chừng (%s), không lưu cache.", type(e).__name__)
        return
    if collected:
        _cache_put(google_key, bytes(collected))


async def _prefetch_segment_bytes(segment: str, voice: str, rate: str) -> bytes:
    """Tổng hợp ngầm 1 phân đoạn câu ở nền để sẵn sàng phát ngay khi câu trước vừa đọc xong."""
    buf = bytearray()
    async for chunk in _stream_single_segment(segment, voice=voice, rate=rate):
        buf.extend(chunk)
    return bytes(buf)


async def stream_speech_chunks(
    text: str,
    voice: str = cfg.TTS_VOICE,
    rate: str = cfg.TTS_RATE,
    already_normalized: bool = False,
) -> AsyncIterator[bytes]:
    """
    Stream âm thanh MP3 độ trễ thấp từ server:
      1. Câu đầu tiên (<= 120 ký tự) được stream ngay khi có chunk đầu tiên (~0.25–0.4s).
      2. Ngay khi câu đầu tiên phát ra byte đầu tiên, câu tiếp theo được prefetch song song ở nền.
      3. Các câu đã đọc được lưu vào LRU cache để phản hồi tức thì (0ms) nếu gặp lại.
    """
    cleaned_text = text if already_normalized else normalize_academic_text(text)
    if not is_speakable_text(cleaned_text):
        return

    segments = _split_stream_segments(cleaned_text)
    if not segments:
        return

    next_task: Optional[asyncio.Task[bytes]] = None
    try:
        # Phân đoạn 0: stream trực tiếp từng frame, và kích hoạt prefetch đoạn 1 ngay khi có chunk đầu tiên
        async for chunk in _stream_single_segment(segments[0], voice=voice, rate=rate):
            if next_task is None and len(segments) > 1:
                next_task = asyncio.create_task(
                    _prefetch_segment_bytes(segments[1], voice=voice, rate=rate)
                )
            yield chunk

        # Nếu đoạn 0 rỗng mà vẫn còn đoạn sau
        if next_task is None and len(segments) > 1:
            next_task = asyncio.create_task(
                _prefetch_segment_bytes(segments[1], voice=voice, rate=rate)
            )

        # Các phân đoạn tiếp theo: lấy từ task prefetch cuốn chiếu (pipeline)
        for idx in range(1, len(segments)):
            current_task = next_task
            if idx + 1 < len(segments):
                next_task = asyncio.create_task(
                    _prefetch_segment_bytes(segments[idx + 1], voice=voice, rate=rate)
                )
            else:
                next_task = None

            if current_task is not None:
                seg_bytes = await current_task
                if seg_bytes:
                    yield seg_bytes
    finally:
        if next_task is not None:
            if not next_task.done():
                next_task.cancel()
            await asyncio.gather(next_task, return_exceptions=True)


_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?;:])\s+|\n+")


async def stream_speech_from_text_iter(
    text_iter: Iterator[str],
    voice: str = cfg.TTS_VOICE,
    rate: str = cfg.TTS_RATE,
    min_chunk_chars: int = 25,
) -> AsyncIterator[bytes]:
    """
    Tổng hợp âm thanh MP3 song song thực sự với luồng token LLM qua asyncio.Queue:
      - Producer liên tục đọc delta từ LLM và đẩy các câu/cụm hoàn chỉnh vào queue (kể cả trong lúc TTS đang phát).
      - Cụm đầu tiên có thể cắt sớm ở dấu phẩy nếu >= 75 ký tự để giảm tối đa TTFA.
      - Consumer vừa stream trực tiếp phân đoạn 0 vừa prefetch cuốn chiếu phân đoạn kế tiếp.
    """
    seg_queue: asyncio.Queue[Optional[str]] = asyncio.Queue(maxsize=8)
    producer_error: Optional[BaseException] = None

    async def _produce_segments() -> None:
        nonlocal producer_error
        buffer = ""
        sent_first_boundary = False
        cancelled = False
        try:
            async for delta in iterate_in_threadpool(text_iter):
                if not delta:
                    continue
                buffer += delta
                while True:
                    parts = _SENTENCE_BOUNDARY_RE.split(buffer)
                    if len(parts) > 1:
                        complete_text = " ".join(p.strip() for p in parts[:-1] if p.strip())
                        if len(complete_text) >= min_chunk_chars:
                            buffer = parts[-1]
                            cleaned = normalize_academic_text(complete_text)
                            if is_speakable_text(cleaned):
                                for seg in _split_stream_segments(cleaned):
                                    await seg_queue.put(seg)
                                sent_first_boundary = True
                            continue
                    elif not sent_first_boundary and len(buffer) >= 75:
                        comma_idx = buffer.rfind(",", 30, 120)
                        if comma_idx > 30:
                            head = buffer[: comma_idx + 1].strip()
                            buffer = buffer[comma_idx + 1 :].lstrip()
                            cleaned = normalize_academic_text(head)
                            if is_speakable_text(cleaned):
                                for seg in _split_stream_segments(cleaned):
                                    await seg_queue.put(seg)
                                sent_first_boundary = True
                            continue
                    break

            remainder = normalize_academic_text(buffer.strip())
            if is_speakable_text(remainder):
                for seg in _split_stream_segments(remainder):
                    await seg_queue.put(seg)
        except asyncio.CancelledError:
            cancelled = True
            raise
        except BaseException as exc:
            producer_error = exc
            while not seg_queue.empty():
                seg_queue.get_nowait()
        finally:
            if not cancelled:
                await seg_queue.put(None)

    producer_task = asyncio.create_task(_produce_segments())
    next_task: Optional[asyncio.Task[bytes]] = None
    producer_done = False

    def _try_enqueue_prefetch() -> None:
        nonlocal next_task, producer_done
        if next_task is not None or producer_done or producer_error is not None or seg_queue.empty():
            return
        candidate = seg_queue.get_nowait()
        if candidate is None:
            producer_done = True
            return
        next_task = asyncio.create_task(_prefetch_segment_bytes(candidate, voice=voice, rate=rate))

    try:
        while True:
            if producer_error is not None:
                break
            if next_task is not None:
                task = next_task
                next_task = None
                _try_enqueue_prefetch()
                seg_bytes = await task
                if producer_error is not None:
                    break
                if seg_bytes:
                    yield seg_bytes
                continue

            if producer_done:
                break

            seg = await seg_queue.get()
            if seg is None:
                producer_done = True
                break

            async for audio_chunk in _stream_single_segment(seg, voice=voice, rate=rate):
                if producer_error is not None:
                    break
                _try_enqueue_prefetch()
                if audio_chunk:
                    yield audio_chunk

        await producer_task
        if producer_error is not None:
            raise producer_error
    finally:
        for t in (next_task, producer_task):
            if t is not None and not t.done():
                t.cancel()
        pending = [t for t in (next_task, producer_task) if t is not None]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

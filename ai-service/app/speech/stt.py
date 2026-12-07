"""Module STT (Speech-to-Text): kiểm tra bảo mật audio, VAD lọc khoảng lặng, ElevenLabs Scribe v2 (fallback Groq Whisper) & sửa lỗi đồng âm HSU."""
import io
import logging
import math
import re
import struct
import threading
import time
import wave
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .. import config as cfg, texts
from ..llm.groq_client import get_client as get_groq_client

log = logging.getLogger("uvicorn.error")

_ELEVENLABS_STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"
_ELEVENLABS_COOLDOWN_S = 60.0
_elevenlabs_stt_cooldown_until: float = 0.0
_elevenlabs_client: Optional[httpx.Client] = None
_client_lock = threading.Lock()

_AUDIO_MIME_BY_EXT = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
}


def _audio_mime(filename: str) -> str:
    lower = (filename or "").lower()
    for ext, mime in _AUDIO_MIME_BY_EXT.items():
        if lower.endswith(ext):
            return mime
    return "application/octet-stream"


def _get_elevenlabs_client() -> httpx.Client:
    """Client HTTP dùng chung (Keep-Alive) cho ElevenLabs Scribe v2."""
    global _elevenlabs_client
    with _client_lock:
        if _elevenlabs_client is None or _elevenlabs_client.is_closed:
            _elevenlabs_client = httpx.Client(
                timeout=httpx.Timeout(20.0, connect=4.0),
                limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
            )
        return _elevenlabs_client


def close() -> None:
    """Đóng client HTTP dùng chung của STT khi tắt server."""
    global _elevenlabs_client
    with _client_lock:
        client, _elevenlabs_client = _elevenlabs_client, None
    if client is not None and not client.is_closed:
        client.close()


class AudioTooLargeError(ValueError):
    """File âm thanh vượt quá dung lượng tối đa cho phép (MAX_AUDIO_BYTES)."""


class UnsupportedAudioFormatError(ValueError):
    """Định dạng file không phải là âm thanh hợp lệ."""


# ==============================================================================
# HẰNG SỐ DOMAIN LEXICON & PHONETIC CORRECTION (DÀNH CHO STT HỌC VỤ HSU)
# ==============================================================================
DOMAIN_PROMPT = texts.read_text("stt_domain_prompt.txt")

# Bảng luật sửa lỗi đồng âm / phát âm địa phương sang thuật ngữ học vụ chuẩn
PHONETIC_RULES: List[Tuple[re.Pattern, str]] = texts.read_rules("stt_phonetic_rules.jsonl", "replace")


def _has_valid_audio_signature(data: bytes) -> bool:
    """Kiểm tra Magic Bytes nhận diện các định dạng container âm thanh phổ biến."""
    if len(data) < 4:
        return False
    # WAV: RIFF....WAVE
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WAVE":
        return True
    # MP3: ID3 tag hoặc MPEG sync word (0xFFE0 mask)
    if data.startswith(b"ID3") or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return True
    # OGG / Opus / Vorbis
    if data.startswith(b"OggS"):
        return True
    # FLAC
    if data.startswith(b"fLaC"):
        return True
    # WebM / Matroska (EBML header)
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return True
    # MP4 / M4A / AAC (ISO Base Media File Format: ....ftyp)
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return True
    return False


def validate_audio_bytes(audio_bytes: bytes, filename: str = "audio.wav") -> None:
    """
    Kiểm tra tính hợp lệ và bảo mật của dữ liệu âm thanh đầu vào:
      - Không được rỗng (ValueError -> HTTP 400).
      - Không vượt quá MAX_AUDIO_BYTES 5MB (AudioTooLargeError -> HTTP 413).
      - Phải đúng Magic Bytes âm thanh hợp lệ (UnsupportedAudioFormatError -> HTTP 415).
    """
    if not audio_bytes:
        raise ValueError("File âm thanh rỗng.")

    if len(audio_bytes) > cfg.MAX_AUDIO_BYTES:
        max_mb = cfg.MAX_AUDIO_BYTES / (1024 * 1024)
        raise AudioTooLargeError(f"File âm thanh vượt quá giới hạn tối đa {max_mb:.1f} MB.")

    if not _has_valid_audio_signature(audio_bytes):
        raise UnsupportedAudioFormatError(
            f"Định dạng file '{filename}' không được hỗ trợ hoặc không phải là file âm thanh hợp lệ "
            "(chỉ chấp nhận WAV, MP3, M4A, WebM, OGG, FLAC)."
        )


def apply_phonetic_fix(text: str) -> str:
    """Sửa lỗi đồng âm / phát âm địa phương sang từ vựng học vụ chuẩn."""
    if not text:
        return text
    result = text
    for pattern, replacement in PHONETIC_RULES:
        result = pattern.sub(replacement, result)
    return re.sub(r"\s+", " ", result).strip()


def _compute_rms_db(pcm_bytes: bytes, sample_width: int) -> float:
    """Tính năng lượng âm thanh RMS (dBFS) cho frame PCM 16-bit."""
    if not pcm_bytes or sample_width != 2:
        return 0.0
    count = len(pcm_bytes) // 2
    if count == 0:
        return -100.0
    shorts = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    sum_sq = sum(s * s for s in shorts)
    rms = math.sqrt(sum_sq / count) / 32768.0
    return 20.0 * math.log10(max(rms, 1e-9))


def preprocess_audio_vad(audio_bytes: bytes) -> Tuple[bytes, bool]:
    """
    Lọc khoảng lặng đầu/cuối và kiểm tra có tiếng nói hay không (Voice Activity Detection).
    Chỉ áp dụng trực tiếp trên định dạng WAV chuẩn PCM 16-bit; các định dạng nén (webm/mp3/ogg/m4a)
    sẽ đi thẳng qua nếu dung lượng vượt ngưỡng tối thiểu.
    Trả về: (processed_bytes, is_speech)
    """
    if len(audio_bytes) < 512:
        return audio_bytes, False

    if not audio_bytes.startswith(b"RIFF"):
        return audio_bytes, True

    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            n_channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            framerate = wf.getframerate()
            n_frames = wf.getnframes()

            if sample_width != 2 or n_frames == 0:
                return audio_bytes, True

            frame_ms = 30
            frames_per_chunk = max(1, int(framerate * frame_ms / 1000))
            bytes_per_frame = n_channels * sample_width

            raw_pcm = wf.readframes(n_frames)
            chunk_byte_size = frames_per_chunk * bytes_per_frame
            chunks = [
                raw_pcm[i : i + chunk_byte_size]
                for i in range(0, len(raw_pcm), chunk_byte_size)
            ]

            voiced_indices = [
                idx
                for idx, chunk in enumerate(chunks)
                if _compute_rms_db(chunk, sample_width) > cfg.STT_VAD_ENERGY_THRESHOLD_DB
            ]

            if not voiced_indices:
                return audio_bytes, False

            start_idx = max(0, voiced_indices[0] - 2)
            end_idx = min(len(chunks), voiced_indices[-1] + 3)
            trimmed_pcm = b"".join(chunks[start_idx:end_idx])

            out_buf = io.BytesIO()
            with wave.open(out_buf, "wb") as out_wf:
                out_wf.setnchannels(n_channels)
                out_wf.setsampwidth(sample_width)
                out_wf.setframerate(framerate)
                out_wf.writeframes(trimmed_pcm)

            return out_buf.getvalue(), True
    except Exception:
        return audio_bytes, True


def _transcribe_elevenlabs(processed_bytes: bytes, filename: str) -> str:
    """Chuyển giọng nói thành văn bản qua ElevenLabs Scribe v2."""
    client = _get_elevenlabs_client()
    resp = client.post(
        _ELEVENLABS_STT_URL,
        headers={"xi-api-key": cfg.ELEVENLABS_API_KEY},
        files={"file": (filename, processed_bytes, _audio_mime(filename))},
        data={"model_id": cfg.ELEVENLABS_STT_MODEL, "language_code": cfg.STT_LANGUAGE},
    )
    resp.raise_for_status()
    return (resp.json().get("text") or "").strip()


def _transcribe_groq(processed_bytes: bytes, filename: str) -> str:
    """Chuyển giọng nói thành văn bản qua Groq Whisper (kèm Domain Prompt HSU)."""
    client = get_groq_client()
    # get_groq_client() đặt max_retries=0 cho chat(); dùng with_options để bật retry riêng cho Whisper STT
    stt_client = client.with_options(max_retries=2, timeout=20.0) if hasattr(client, "with_options") else client
    # Truyền thẳng processed_bytes (kiểu bytes) thay vì BytesIO để không bị lệch con trỏ EOF khi SDK tự động retry
    audio_file = (filename, processed_bytes)
    transcription = stt_client.audio.transcriptions.create(
        file=audio_file,
        model=cfg.STT_MODEL,
        language=cfg.STT_LANGUAGE,
        prompt=DOMAIN_PROMPT,
        response_format="json",
        temperature=0.0,
    )
    return (getattr(transcription, "text", "") or "").strip()


def transcribe_speech(
    audio_bytes: bytes,
    filename: str = "audio.wav",
) -> Dict[str, Any]:
    """
    Chuyển giọng nói thành văn bản (STT) qua 3 tầng:
      1. Kiểm tra bảo mật & VAD lọc khoảng lặng, chặn nhiễu rỗng trước khi gọi API.
      2. ElevenLabs Scribe v2 (mặc định nếu có key) hoặc Groq Whisper fallback tự động.
      3. Hậu xử lý ngữ âm (Phonetic Post-Correction).
    """
    global _elevenlabs_stt_cooldown_until

    validate_audio_bytes(audio_bytes, filename=filename)

    processed_bytes, is_speech = preprocess_audio_vad(audio_bytes)
    if not is_speech:
        return {
            "is_speech": False,
            "text": "",
        }

    raw_text: Optional[str] = None
    if (
        cfg.STT_PROVIDER == "elevenlabs"
        and cfg.ELEVENLABS_API_KEY
        and time.monotonic() >= _elevenlabs_stt_cooldown_until
    ):
        try:
            raw_text = _transcribe_elevenlabs(processed_bytes, filename)
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 402, 429):
                _elevenlabs_stt_cooldown_until = time.monotonic() + _ELEVENLABS_COOLDOWN_S
            log.warning(
                "ElevenLabs STT lỗi HTTP %d, fallback về Groq Whisper.",
                e.response.status_code,
            )
        except Exception as e:
            log.warning(
                "ElevenLabs STT lỗi (%s), fallback về Groq Whisper.",
                type(e).__name__,
            )

    if raw_text is None:
        raw_text = _transcribe_groq(processed_bytes, filename)

    text = apply_phonetic_fix(raw_text)

    return {
        "is_speech": bool(text),
        "text": text,
    }

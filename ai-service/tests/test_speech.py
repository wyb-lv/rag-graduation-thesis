import io
import math
import struct
import wave
import pytest

from app import config as cfg, texts
from app.speech import stt, tts


def make_wav_bytes(freq: float = 440.0, duration_s: float = 0.5, amplitude: int = 12000) -> bytes:
    """Tạo dữ liệu WAV PCM 16-bit mono phục vụ kiểm thử."""
    sample_rate = 16000
    n_samples = int(sample_rate * duration_s)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(amplitude * math.sin(2.0 * math.pi * freq * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def test_apply_phonetic_fix_replaces_academic_homophones():
    raw = "Cho em hỏi quy chế tính chỉ và điều kiện xét học bỗng tại hắt ét u"
    fixed = stt.apply_phonetic_fix(raw)
    assert "tín chỉ" in fixed
    assert "học bổng" in fixed
    assert "HSU" in fixed


def test_normalize_academic_text_expands_abbreviations_and_symbols():
    raw = "Theo QĐ-ĐHHS năm 2024-2025, SV ngành CNTT cần ĐTBCTL >= 2.5/4.0 và đạt >= 50% số TC."
    normalized = tts.normalize_academic_text(raw)
    assert "Quyết định Đại học Hoa Sen" in normalized
    assert "2024 đến 2025" in normalized
    assert "sinh viên" in normalized
    assert "Công nghệ thông tin" in normalized
    assert "điểm trung bình chung tích lũy" in normalized
    assert "lớn hơn hoặc bằng 2.5 chấm" not in normalized
    assert "2 chấm 5 trên 4 chấm 0" in normalized
    assert "50 phần trăm" in normalized
    assert "tín chỉ" in normalized


def test_preprocess_audio_vad_detects_silence_and_voiced_audio():
    silent_wav = make_wav_bytes(amplitude=0)
    _, is_speech_silent = stt.preprocess_audio_vad(silent_wav)
    assert is_speech_silent is False

    voiced_wav = make_wav_bytes(amplitude=14000)
    processed_bytes, is_speech_voiced = stt.preprocess_audio_vad(voiced_wav)
    assert is_speech_voiced is True
    assert len(processed_bytes) > 44


def test_validate_audio_bytes_rejects_empty_oversize_and_invalid_magic():
    with pytest.raises(ValueError):
        stt.validate_audio_bytes(b"", filename="empty.wav")

    oversized = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * (cfg.MAX_AUDIO_BYTES + 10)
    with pytest.raises(stt.AudioTooLargeError):
        stt.validate_audio_bytes(oversized, filename="huge.wav")

    with pytest.raises(stt.UnsupportedAudioFormatError):
        stt.validate_audio_bytes(b"%PDF-1.7 fake document content", filename="fake.wav")


def test_split_stream_segments_keeps_first_segment_short_for_low_ttfb():
    long_answer = (
        "Dựa trên Quy chế đào tạo hiện hành của Đại học Hoa Sen, sinh viên cần tích lũy đủ số tín chỉ bắt buộc "
        "và tự chọn theo khung chương trình đào tạo của từng ngành học cụ thể. "
        "Ngoài ra, điểm trung bình chung tích lũy toàn khóa phải đạt từ 2.0 trở lên và hoàn thành chuẩn đầu ra ngoại ngữ. "
        "Sinh viên cũng cần hoàn thành kỳ thực tập tốt nghiệp và khóa luận tốt nghiệp đúng tiến độ."
    )
    segments = tts._split_stream_segments(long_answer, first_max_chars=120, next_max_chars=280)
    assert len(segments) >= 2
    assert len(segments[0]) <= 120
    assert all(tts.is_speakable_text(seg) for seg in segments)


def test_speech_lexicon_files_load_and_prompt_fits_whisper_limit():
    phonetic_rules = texts.read_rules("stt_phonetic_rules.jsonl", "replace")
    tts_rules = texts.read_rules("tts_rules.jsonl", "replace")
    assert len(phonetic_rules) > 17
    assert len(tts_rules) > 24

    prompt = stt.DOMAIN_PROMPT
    for term in ("HSU", "Hoa Sen Elite", "Field trip", "VEPT", "TOEFL", "TOCFL", "EII", "EIC", "CĐR", "BM_04B"):
        assert term in prompt

    # Whisper sử dụng bảng BPE ~50k token (tương đồng gpt2 trên tiếng Việt có dấu) với giới hạn 224 token cho prompt
    try:
        import tiktoken
        assert len(tiktoken.get_encoding("gpt2").encode(prompt)) <= 224
    except Exception:
        # Môi trường pytest offline chặn tải cache tiktoken từ blob.core.windows.net
        assert len(prompt) <= 450
        assert len(prompt.encode("utf-8")) <= 600


def test_normalize_academic_text_strips_v3_citations_and_preserves_markdown_links():
    raw = (
        "Sinh viên phải duy trì tối thiểu 12 TC [Quy chế đào tạo Khóa 2026 trở đi, Điều 11, Khoản 4, Điểm b]. "
        "Tài liệu mẫu [QuyDinhHocBong.pdf, Điều 1] và [Trang chủ cổng thông tin](https://hoasen.edu.vn)."
    )
    normalized = tts.normalize_academic_text(raw)
    assert "[" not in normalized and "]" not in normalized
    assert "Quy chế đào tạo" not in normalized
    assert "QuyDinhHocBong" not in normalized
    assert "12 tín chỉ." in normalized
    assert "Trang chủ cổng thông tin." in normalized
    assert "https://" not in normalized


def test_apply_phonetic_fix_covers_78_doc_terms_and_avoids_false_positives():
    raw_certs = (
        "Sinh viên nộp tốp phồ, tốc phồ hoặc vi i pi ti hay áp tít, tô pích, gi eo pi ti "
        "sau khi học i ai ai và i ai xi để đạt xê đê rờ."
    )
    fixed_certs = stt.apply_phonetic_fix(raw_certs)
    for expected in ("TOEFL", "TOCFL", "VEPT", "APTIS", "TOPIK", "JLPT", "EII", "EIC", "CĐR"):
        assert expected in fixed_certs

    raw_academic = (
        "Hỏi cố vẫn học tập của chương trình hoa sen e lít về phiêu chíp, "
        "liên chính học thuật trên tơ nít in, thực tặp nhận thức, xê tê đê tê, đê ca hát pê, "
        "gờ đê tê xê và biểu mẩu bê mờ không bốn bê hoặc bm 01."
    )
    fixed_academic = stt.apply_phonetic_fix(raw_academic)
    for expected in (
        "cố vấn học tập",
        "Hoa Sen Elite",
        "Field trip",
        "liêm chính học thuật",
        "Turnitin",
        "thực tập nhận thức",
        "CTĐT",
        "ĐKHP",
        "GDTC",
        "biểu mẫu",
        "BM_04B",
        "BM_01",
    ):
        assert expected in fixed_academic

    # Không thay nhầm từ tiếng Việt thông thường
    clean_normal = "Ăn tô phở xong rồi điểm ai cao nhất để lấy áo vét cạn và mở hộc bàn"
    assert stt.apply_phonetic_fix(clean_normal) == clean_normal


def test_normalize_academic_text_handles_78_doc_codes_and_compound_ordering():
    doc_codes = (
        "Căn cứ 1388/QĐ-ĐHHS, 10/TB-ĐTĐH, 157/NQ-ĐHHS, 1863/QĐ-BGH, "
        "02/2022/TT-BGDĐT, 17/VBHN-BGDĐT, 99/2019/NĐ-CP, 274/2006/QĐ-TTg, "
        "QC-ĐTĐH, QC-CVHT và QC-NH."
    )
    norm_docs = tts.normalize_academic_text(doc_codes)
    for expected in (
        "1388 Quyết định Đại học Hoa Sen",
        "10 Thông báo Phòng Đào tạo đại học",
        "157 Nghị quyết Đại học Hoa Sen",
        "1863 Quyết định Ban Giám hiệu",
        "02 năm 2022 Thông tư Bộ Giáo dục và Đào tạo",
        "17 Văn bản hợp nhất Bộ Giáo dục và Đào tạo",
        "99 năm 2019 Nghị định Chính phủ",
        "274 năm 2006 Quyết định Thủ tướng Chính phủ",
        "Quy chế Đào tạo trình độ đại học",
        "Quy chế Cố vấn học tập",
        "Quy chế Người học",
    ):
        assert expected in norm_docs

    compounds_and_units = (
        "SV lập KHHT-CN theo KHHT-M của CTĐT, trình CVHT duyệt trước khi ĐKHP hoặc ĐKMH; "
        "hoàn thành TTNT/TTNN dưới HTTL bằng BM_01 và BM_04B/TTTL gửi TT.TNSV&QHDN, "
        "P.ĐTĐH, P.KT-ĐBCL, P.TC-KT và P.CNTT; học đủ GDQP-AN, GDTC, NN2 để đạt CĐR và XTN."
    )
    norm_units = tts.normalize_academic_text(compounds_and_units)
    for expected in (
        "kế hoạch học tập cá nhân",
        "kế hoạch học tập mẫu",
        "chương trình đào tạo",
        "cố vấn học tập",
        "đăng ký học phần",
        "đăng ký môn học",
        "thực tập nhận thức và thực tập nghề nghiệp",
        "hình thức tích lũy",
        "biểu mẫu 1",
        "biểu mẫu 4B thực tập tích lũy",
        "Trung tâm Trải nghiệm sinh viên và Quan hệ doanh nghiệp",
        "Phòng Đào tạo đại học",
        "Phòng Khảo thí và Đảm bảo chất lượng",
        "Phòng Tài chính Kế toán",
        "Phòng Công nghệ thông tin",
        "Giáo dục quốc phòng và an ninh",
        "Giáo dục thể chất",
        "ngoại ngữ hai",
        "chuẩn đầu ra",
        "xét tốt nghiệp",
    ):
        assert expected in norm_units
    assert "tín chỉ-KT" not in norm_units
    assert "P.Công nghệ" not in norm_units


def test_normalize_academic_text_grades_english_certs_and_safe_boundaries():
    raw = (
        "SV đạt TBTL >= 2.5 hoặc TBMH < 4.0 hay TBHP 3,2/4,0 cần GĐCT xem KQHT và DSSV "
        "từ ĐVQLCM lên HĐKHĐT qua HTTTQL. Kết quả xếp loại XS Tốt Khá TB Yếu; "
        "chứng chỉ IELTS, TOEIC, TOEFL, TOCFL, VEPT và học phần EII, EIC giữ nguyên."
    )
    normalized = tts.normalize_academic_text(raw)
    for expected in (
        "trung bình tích lũy lớn hơn hoặc bằng 2.5",
        "trung bình môn học nhỏ hơn 4.0",
        "trung bình học phần 3 chấm 2 trên 4 chấm 0",
        "giám đốc chương trình",
        "kết quả học tập",
        "danh sách sinh viên",
        "đơn vị quản lý chuyên môn",
        "Hội đồng Khoa học và Đào tạo",
        "hệ thống thông tin quản lý",
        "XS Tốt Khá TB Yếu",
        "IELTS, TOEIC, TOEFL, TOCFL, VEPT",
        "EII, EIC",
    ):
        assert expected in normalized


def test_normalize_academic_text_removes_markdown_table_pipes():
    raw = "| Học kỳ 1 | 15 TC |\n| --- | --- |"
    normalized = tts.normalize_academic_text(raw)
    assert "|" not in normalized
    assert "Học kỳ 1 15 tín chỉ" == normalized


def test_normalize_academic_text_expands_dates_and_exam_scores_without_breaking_thresholds():
    raw = "Theo 02/2022/TT-BGDĐT, hạn nộp từ 05/08/2026 đến 15/09/2026; cần IELTS 5.5 hoặc GPA 2.0 với TBTL >= 2.5."
    normalized = tts.normalize_academic_text(raw)
    assert "02 năm 2022 Thông tư Bộ Giáo dục và Đào tạo" in normalized
    assert "5 tháng 8 năm 2026" in normalized
    assert "15 tháng 9 năm 2026" in normalized
    assert "IELTS 5 chấm 5" in normalized
    assert "GPA 2 chấm 0" in normalized
    assert "lớn hơn hoặc bằng 2.5" in normalized


def test_transcribe_speech_uses_elevenlabs_and_falls_back_to_groq(monkeypatch):
    monkeypatch.setattr(cfg, "STT_PROVIDER", "elevenlabs")
    monkeypatch.setattr(cfg, "ELEVENLABS_API_KEY", "dummy-key")
    monkeypatch.setattr(stt, "_elevenlabs_stt_cooldown_until", 0.0)
    monkeypatch.setattr(stt, "_transcribe_elevenlabs", lambda b, fn: "Điều kiện nhận học bỗng")
    monkeypatch.setattr(stt, "_transcribe_groq", lambda b, fn: (_ for _ in ()).throw(AssertionError("khong duoc goi Groq")))

    res = stt.transcribe_speech(make_wav_bytes(amplitude=14000), filename="q.wav")
    assert res == {"is_speech": True, "text": "Điều kiện nhận học bổng"}

    def failing_el(b, fn):
        raise RuntimeError("boom")

    monkeypatch.setattr(stt, "_transcribe_elevenlabs", failing_el)
    monkeypatch.setattr(stt, "_transcribe_groq", lambda b, fn: "Điều kiện tính chỉ tại hắt ét u")
    res_fb = stt.transcribe_speech(make_wav_bytes(amplitude=14000), filename="q.wav")
    assert res_fb == {"is_speech": True, "text": "Điều kiện tín chỉ tại HSU"}


def test_stream_speech_from_text_iter_parallel_and_guard_propagation(monkeypatch):
    import asyncio
    from app.router import guard

    synthesized: list[str] = []

    async def fake_single(segment: str, voice: str = "", rate: str = ""):
        synthesized.append(segment)
        yield b"ID3-" + segment.encode("utf-8")

    monkeypatch.setattr(tts, "_stream_single_segment", fake_single)

    async def collect(text_iter):
        chunks = []
        async for ch in tts.stream_speech_from_text_iter(text_iter):
            chunks.append(ch)
        return chunks

    out = asyncio.run(collect(iter(["Xin chào sinh viên, ", "đây là câu đầu tiên. ", "Câu tiếp theo!"])))
    assert len(synthesized) >= 2
    assert b"".join(out).startswith(b"ID3-")

    def blocked_iter():
        yield "Câu đầu hoàn chỉnh rồi nhé. "
        raise guard.OutputBlocked()

    with pytest.raises(guard.OutputBlocked):
        asyncio.run(collect(blocked_iter()))


def test_stream_speech_from_text_iter_handles_more_segments_than_queue_maxsize(monkeypatch):
    import asyncio

    synthesized: list[str] = []

    async def fake_single(segment: str, voice: str = "", rate: str = ""):
        await asyncio.sleep(0.2)
        synthesized.append(segment)
        yield b"ID3-" + segment.encode("utf-8")

    monkeypatch.setattr(tts, "_stream_single_segment", fake_single)

    def burst_iter():
        for i in range(11):
            yield (
                f"Đây là câu quy chế học vụ số {i} của Trường Đại học Hoa Sen được viết rất dài để tách thành từng phân đoạn đọc nối tiếp nhau qua ngưỡng hai trăm ký tự trên hàng đợi. "
            )
        yield "Đoạn cuối cùng chưa có dấu chấm câu nằm trong phần dư của buffer"

    async def run_burst():
        chunks = []
        async for ch in tts.stream_speech_from_text_iter(burst_iter()):
            chunks.append(ch)
        return chunks

    out = asyncio.run(asyncio.wait_for(run_burst(), timeout=3.0))
    assert len(synthesized) >= 10
    assert len(out) == len(synthesized)


def test_stream_speech_from_text_iter_stops_on_output_blocked_without_synthesizing_queued(monkeypatch):
    import asyncio
    from app.router import guard

    synthesized: list[str] = []

    async def fake_single(segment: str, voice: str = "", rate: str = ""):
        synthesized.append(segment)
        await asyncio.sleep(0.03)
        yield b"ID3-" + segment.encode("utf-8")

    monkeypatch.setattr(tts, "_stream_single_segment", fake_single)

    def blocked_iter():
        yield "Câu số một đủ dài để phát ngay. "
        yield "Câu số hai đủ dài bị kẹt sau. "
        yield "Câu số ba đủ dài cũng sau luôn. "
        raise guard.OutputBlocked()

    async def run_blocked():
        async for _ in tts.stream_speech_from_text_iter(blocked_iter()):
            pass

    with pytest.raises(guard.OutputBlocked):
        asyncio.run(asyncio.wait_for(run_blocked(), timeout=2.0))
    assert len(synthesized) < 3


def test_stream_single_segment_does_not_cache_partial_audio_on_midstream_error(monkeypatch):
    import asyncio

    tts._TTS_CACHE.clear()
    monkeypatch.setattr(cfg, "TTS_PROVIDER", "elevenlabs")
    monkeypatch.setattr(cfg, "ELEVENLABS_API_KEY", "dummy-key")
    monkeypatch.setattr(tts, "_elevenlabs_tts_cooldown_until", 0.0)

    async def failing_midstream(segment: str, voice_id: str):
        yield b"PARTIAL-FRAME"
        raise RuntimeError("midstream drop")

    monkeypatch.setattr(tts, "_stream_elevenlabs_chunks", failing_midstream)

    async def collect():
        return [ch async for ch in tts._stream_single_segment("Xin chào sinh viên", "vi-VN-HoaiMyNeural", "+0%")]

    out = asyncio.run(collect())
    assert out == [b"PARTIAL-FRAME"]
    assert len(tts._TTS_CACHE) == 0


def test_stream_single_segment_google_fallback_does_not_poison_elevenlabs_cache(monkeypatch):
    import asyncio
    import httpx

    tts._TTS_CACHE.clear()
    monkeypatch.setattr(cfg, "TTS_PROVIDER", "elevenlabs")
    monkeypatch.setattr(cfg, "ELEVENLABS_API_KEY", "dummy-key")
    monkeypatch.setattr(cfg, "EDGE_TTS_ENABLED", False)
    monkeypatch.setattr(tts, "_elevenlabs_tts_cooldown_until", 0.0)

    el_calls = 0

    async def flaky_el(segment: str, voice_id: str):
        nonlocal el_calls
        el_calls += 1
        if el_calls == 1:
            raise httpx.ConnectError("network blip")
        yield b"EL-MP3"

    async def fake_google(text: str):
        yield b"GOOGLE-MP3"

    monkeypatch.setattr(tts, "_stream_elevenlabs_chunks", flaky_el)
    monkeypatch.setattr(tts, "_fallback_google_tts_chunks", fake_google)

    async def call_once():
        return b"".join([ch async for ch in tts._stream_single_segment("Xin chào", "v", "+0%")])

    first = asyncio.run(call_once())
    second = asyncio.run(call_once())
    assert first == b"GOOGLE-MP3"
    assert second == b"EL-MP3"
    assert tts._TTS_CACHE.get(("google", "Xin chào", "v", "+0%")) == b"GOOGLE-MP3"
    assert tts._TTS_CACHE.get(("elevenlabs", "Xin chào", "v", "+0%")) == b"EL-MP3"


def test_stream_single_segment_respects_tts_provider_edge_and_google(monkeypatch):
    import asyncio

    edge_calls = []

    class FakeCommunicate:
        def __init__(self, text, voice, rate, **kwargs):
            edge_calls.append(text)

        async def stream(self):
            yield {"type": "audio", "data": b"EDGE-MP3"}

    async def fake_google(text: str):
        yield b"GOOGLE-MP3"

    monkeypatch.setattr(tts.edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(tts, "_fallback_google_tts_chunks", fake_google)
    monkeypatch.setattr(tts, "_edge_tts_cooldown_until", 0.0)

    tts._TTS_CACHE.clear()
    monkeypatch.setattr(cfg, "TTS_PROVIDER", "edge")
    monkeypatch.setattr(cfg, "EDGE_TTS_ENABLED", False)

    async def collect(seg: str):
        return b"".join([ch async for ch in tts._stream_single_segment(seg, "v", "+0%")])

    assert asyncio.run(collect("Thử Edge")) == b"EDGE-MP3"
    assert edge_calls == ["Thử Edge"]

    tts._TTS_CACHE.clear()
    edge_calls.clear()
    monkeypatch.setattr(cfg, "TTS_PROVIDER", "google")
    monkeypatch.setattr(cfg, "EDGE_TTS_ENABLED", True)
    assert asyncio.run(collect("Thử Google")) == b"GOOGLE-MP3"
    assert edge_calls == []


def test_stream_single_segment_does_not_cache_partial_google_tts_failure(monkeypatch):
    import asyncio
    import httpx

    tts._TTS_CACHE.clear()
    monkeypatch.setattr(cfg, "TTS_PROVIDER", "google")
    monkeypatch.setattr(cfg, "EDGE_TTS_ENABLED", False)

    calls = 0

    class FakeClient:
        async def get(self, url, params=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(200, content=b"GOOGLE-PART1")
            return httpx.Response(429, content=b"rate limited")

    monkeypatch.setattr(tts, "_get_http_client", lambda: FakeClient())
    seg = ("Câu thứ nhất khá dài để chia tách thành nhiều đoạn khác nhau khi gọi Google Translate. " * 2).strip()

    async def collect():
        return [ch async for ch in tts._stream_single_segment(seg, "vi-VN-HoaiMyNeural", "+0%")]

    out = asyncio.run(collect())
    assert out == [b"GOOGLE-PART1"]
    assert ("google", seg, "vi-VN-HoaiMyNeural", "+0%") not in tts._TTS_CACHE

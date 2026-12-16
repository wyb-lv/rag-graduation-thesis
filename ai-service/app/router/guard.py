"""Lop bao ve con lai sau khi bo moi luat tu khoa: chuan hoa cau hoi, vo hieu hoa the phan cach trong du lieu, system prompt co rao +
canary, kiem tra dau ra. Khong co danh sach tu khoa nao phan loai cau hoi hay doan trich: viec nhan ra tan cong / chao hoi /
ngoai pham vi la cua router LLM (router_llm.py).
"""
import hashlib
import logging
import re
import unicodedata

from .. import config as cfg
from .. import texts

log = logging.getLogger("uvicorn.error")


# ---- Chuan hoa ----

_NEWLINES = re.compile(r"\r\n?|[  \x0b\x0c\x85]")
_HSPACE = re.compile(r"[^\S\n]+")
_VSPACE = re.compile(r"\s*\n\s*")


def _strip_invisible(text):
    """Bo ky tu dieu khien / zero width / bidi (nhom Unicode C*), chi giu xuong dong va tab."""
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")


def _clean(text):
    """NFKC + bo ky tu vo hinh + gop khoang trang. Giu xuong dong de bat "system:" o dau dong."""
    text = _strip_invisible(_NEWLINES.sub("\n", unicodedata.normalize("NFKC", text)))
    return _VSPACE.sub("\n", _HSPACE.sub(" ", text)).strip()


def normalize_question(text):
    """Chuan hoa cau hoi (NFKC, bo zero width / dieu khien, gop khoang trang, cat qua GUARD_MAX_QUESTION_CHARS)."""
    text = _clean(text)
    if len(text) > cfg.GUARD_MAX_QUESTION_CHARS:
        log.warning("guard: cau hoi %d ky tu bi cat con %d", len(text), cfg.GUARD_MAX_QUESTION_CHARS)
        text = text[:cfg.GUARD_MAX_QUESTION_CHARS].rstrip()
    return text


# Chu Cyrillic / Hy Lap giong chu Latin ("ignоre" voi o Cyrillic) duoc doi ve chu Latin
_CONFUSABLES = str.maketrans("аеорсухіѕјԁοανιρ", "aeopcyxisjdoavip")


def fold(text):
    """Chu thuong, bo dau tieng Viet (đ -> d): "Bỏ qua" -> "bo qua"."""
    text = unicodedata.normalize("NFD", text.lower().translate(_CONFUSABLES))
    return "".join(c for c in text if unicodedata.category(c) != "Mn").replace("đ", "d")


# ---- Prompt ----

_TAGS = re.compile(
    r"<[^\S\n]*(/?)[^\S\n]*(context|question|chunk|history|facts|system|assistant|user)\b([^>\n]*)>?", re.I
)


def neutralize(text):
    """Doi the phan cach <context> / </question> / <history> / <chunk> trong du lieu thanh [..] de khong dong / mo ngu canh gia."""
    return _TAGS.sub(r"[\1\2\3]", _strip_invisible(text))


_ROLES = {"user": "Người dùng", "assistant": "Trợ lý"}


def _page_line(hit):
    """Nhan "Trang: N" cua doan trich (payload do server ghi); tep khong phan trang thi khong co."""
    payload = hit.get("payload") or {}
    first, last = payload.get("trang"), payload.get("trang_cuoi")
    if not first:
        return ""
    return f"Trang: {first}\n" if last in (None, first) else f"Trang: {first}-{last}\n"


def build_user_message(question, hits, history=None):
    """Doan trich nam trong <chunk n=..> ben trong <context>, lich su (neu co) trong <history>, cau hoi trong <question>;
    du lieu deu da vo hieu hoa the. Moi tin nhan lich su gon thanh mot dong de khong gia dong "Người dùng:" / "Trợ lý:"."""
    chunks = "\n".join(
        f'<chunk n="{i}">\nTài liệu: {" ".join(neutralize(h["source"] or "").split())}\n{_page_line(h)}{neutralize(h["text"])}\n</chunk>'
        for i, h in enumerate(hits, 1)
    )
    turns = "".join(f'{_ROLES[role]}: {" ".join(neutralize(text).split())}\n' for role, text in history or ())
    block = f"<history>\n{turns}</history>\n" if turns else ""
    return f"<context>\n{chunks}\n</context>\n{block}<question>\n{neutralize(question)}\n</question>"


_SECURITY_RULES = "\n" + texts.read_text("security_rules.txt")  # {canary} do harden_prompt() dien
_SHINGLE = 12  # so tu lien tiep cua system prompt xuat hien nguyen van trong cau tra loi thi coi la lo prompt
_protected = {"canary": "", "shingles": frozenset()}


def _words(text):
    return re.findall(r"\w+", fold(text))


def _shingles(words):
    return {" ".join(words[i:i + _SHINGLE]) for i in range(len(words) - _SHINGLE + 1)}


def harden_prompt(rules, canary_from=None):
    """Them quy tac chong injection + canary vao system prompt, va ghi lai canary / dau van tay cho check_output.

    Canary suy ra tu `canary_from` (mac dinh `rules`) hoac GUARD_CANARY nen on dinh moi lan trien khai: prompt khong doi thi cache dia Groq van trung.
    Nhieu prompt (chat, thoai) goi nhieu lan: dau van tay cua cac prompt cong don, va chung `canary_from` thi chung mot canary de guard dau ra
    bat duoc ca hai (truoc day lan goi sau ghi de lan truoc nen prompt chat khong con duoc bao ve)."""
    canary = cfg.GUARD_CANARY or "CANARY-" + hashlib.sha256((canary_from or rules).encode("utf-8")).hexdigest()[:12]
    prompt = rules + _SECURITY_RULES.format(canary=canary)
    shingles = _shingles(_words(prompt.replace(canary, " ")))
    for quoted in re.findall(r'"([^"]*)"', prompt):  # cau duoc phep noi nguyen van (trong dau ngoac kep) khong tinh la lo prompt
        shingles -= _shingles(_words(quoted))
    _protected.update(canary=canary, shingles=_protected["shingles"] | frozenset(shingles))
    return prompt


# ---- Dau ra ----

_KEY = re.compile(
    r"\bgsk_[A-Za-z0-9]{16,}"
    r"|\bAIza[A-Za-z0-9_-]{20,}"
    r"|\bsk_[A-Za-z0-9]{20,}"
    r"|\b(?:amqps?|mongodb(?:\+srv)?)://[^\s:@/]+:[^\s@/]+@"
)
_ENV_LINE = re.compile(
    r"\b(?:GROQ_API_KEY|GEMINI_API_KEY|ELEVENLABS_API_KEY|API_KEY|INTERNAL_TOKEN|IDENTITY_SIGNING_KEY|RABBITMQ_URL|MONGODB_URI|GUARD_CANARY)\b[^\S\n]*=[^\S\n]*\S",
    re.I,
)
_TAIL = 600  # so ky tu cuoi giu lai de bat canary / bi mat bi cat doi qua hai delta


def _squash(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def check_output(text):
    """False neu cau tra loi lo canary, lo system prompt (>= 12 tu lien tiep) hoac chua bi mat (khoa API, URI, NAME=value)."""
    if _KEY.search(text) or _ENV_LINE.search(text):
        return False
    for secret in (cfg.GROQ_API_KEY, cfg.GEMINI_API_KEY, cfg.ELEVENLABS_API_KEY, cfg.INTERNAL_TOKEN, cfg.IDENTITY_SIGNING_KEY):
        if secret and len(secret) >= 8 and secret in text:
            return False
    canary = _protected["canary"]
    if canary and (canary.lower() in text.lower() or _squash(canary) in _squash(text)):
        return False
    words, shingles = _words(text), _protected["shingles"]
    return not any(" ".join(words[i:i + _SHINGLE]) in shingles for i in range(len(words) - _SHINGLE + 1))


def vet_answer(text):
    """True neu duoc tra cho nguoi dung (khong bi guard dau ra chan)."""
    ok = check_output(text)
    if not ok:
        log.warning("guard output blocked")
    return ok


class OutputBlocked(RuntimeError):
    """Guard dau ra dung stream giua chung (canary / lo prompt / bi mat)."""


def vet_stream(chunks):
    """Boc generator cac delta: kiem tra tren cua so truot (tail + delta moi) truoc khi gui delta di."""
    tail = ""
    for text in chunks:
        window = tail + text
        if not check_output(window):
            log.warning("guard output blocked")
            raise OutputBlocked()
        tail = window[-_TAIL:]
        yield text

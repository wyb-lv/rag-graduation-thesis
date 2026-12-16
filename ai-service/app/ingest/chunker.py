"""Làm sạch văn bản OCR của quy chế/quy định và chia chunk theo cấu trúc Chương -> Điều -> khoản -> điểm.

Văn bản đầu vào thường là PDF scan được OCR nên có nhiễu: trang bìa Quyết định, mục lục,
header/footer lặp mỗi trang, số trang, và rác sinh ra từ con dấu/chữ ký/hình vẽ/sơ đồ.
Mỗi chunk được gắn tiền tố "[Tên tài liệu – Chương – Điều]" để embedding và câu trả lời biết ngữ cảnh.
Văn bản phân trang mở đầu mỗi trang bằng "\\f" (ocr/extract.py); mỗi chunk ghi trang đầu và trang cuối của phần nội dung nó chứa.
"""
import re
from dataclasses import dataclass
from typing import Optional

from .. import texts

MAX_CHARS = 1500       # chunk dài hơn mức này thì tách theo khoản
TARGET_CHARS = 1200    # mức gom khoản khi tách
MIN_CHARS = 150        # chunk ngắn hơn mức này thì gộp vào chunk kề

# OCR hay làm hỏng dấu ("Piéu", "Ei6u", "Điểu", "Chuong") nên regex tiêu đề để mờ: chấp nhận ký tự rác/ô bảng đứng trước ("! Điều 9.",
# "| : | Điều 12.", ". Điều 5.") và dấu chấm bị đọc thành "," hoặc ";" ("Điều 9, Xử lý ..."; xem _heading).
_DIEU = re.compile(r"^[\s|!*#~_:.,;'\"‘’“”`]*(?:Đ|D|P|B|E)\S{0,3}u\s*(\d{1,3})\s*([.:,;])\s*(.*)$", re.I)
_CHUONG = re.compile(r"^[\s#*]*Ch\S{1,4}ng\s+([IVXLC1lJ]{1,6})\b[.\s]*(.*)$", re.I)  # "## " / "**" là đánh dấu markdown của OCR
_PAGE_REF = re.compile(r"\s\d{1,3}\s*$")  # dòng mục lục thiếu dấu chấm dẫn: "Chương III QUYỀN HẠN ... 12"
_REPEAT = re.compile(r"(\b\w+(?:\s+\w+){0,2}?)(?:\s+\1\b){7,}", re.I)  # OCR (VLM) lặp vô hạn một từ/cụm: "PHẠI PHẠI PHẠI ..."
_PHULUC = re.compile(r"^[\s|#*]*PH[UỤ]\s*L[UỤỰ]C\b(.*)$", re.I)
_NOI_NHAN = re.compile(r"^\s*N[oơ]i\s+nh[aậ]n\b", re.I)
_KHOAN = re.compile(r"^\s*\d{1,2}\s*[.)]\s+\S")
_DIEM = re.compile(r"^\s*(?:[a-zđ]\)|[-•+–]\s)\s*\S")
_PAGE_NUM = re.compile(r"^\s*[|\[(]?\s*(?:Trang\s*[|:]?\s*)?\d{1,3}(?:\s*/\s*\d{1,3})?\s*[|\])]?\s*$", re.I)  # "5", "Trang 5", "18/27"
_RUNNING_HEADER = re.compile(r"\bM[aãàáạ]\s*(?:hi[eêéệ]u|t[aàá]i\s*li[eêéệ]u)\b\s*:", re.I)
_TOC_LINE = re.compile(r"\.{5,}|…{3,}")
_TOC_PAGE = re.compile(r"(?:\.{3,}|…+)\s*\d{1,3}\s*$")  # dấu chấm dẫn rồi số trang ở cuối dòng
# Tiêu đề phụ lục kể cả khi OCR thêm "## " hoặc "| " phía trước và đọc "LỤC" thành "LỰC". Nhóm 1 = phần còn lại của dòng.
_APPENDIX_HEAD = re.compile(r"^[\s|#*]*PH[UỤ]\s*L[UỤỰ]C\b(.*)$", re.I)
_APPENDIX_NUMBER = re.compile(r"^\s*(?:[IVXLC]{1,6}|\d{1,2})\b[\s.:–-]*")
_SKIP_APPENDIX = texts.read_rules("appendix_skip.jsonl", "ly_do")  # (regex tren tieu de phu luc, ly do), app/texts/
_DOC_TYPES = texts.read_rules("document_types.jsonl", "loai")  # (regex tren ten tai lieu viet thuong, loai_van_ban), app/texts/


def _heading(s: str) -> Optional[tuple[int, str]]:
    """(số Điều, tiêu đề) nếu dòng là tiêu đề Điều, không thì None."""
    m = _DIEU.match(s)
    if not m:
        return None
    title = re.split(r"\s*\|", m.group(3))[0].strip()  # tiêu đề dựng thành hàng bảng: bỏ các ô phía sau
    if m.group(2) in ",;" and (not title[:1].isupper() or re.match(r"(?:Điều|Khoản|Điểm)\b", title)):
        return None  # "Điều 9, 10 và 11 của ..." là dẫn chiếu giữa câu, không phải tiêu đề
    return int(m.group(1)), title


def _chuong(s: str) -> Optional[re.Match]:
    """Khớp tiêu đề Chương, trừ dòng mục lục kết thúc bằng số trang (nhãn Chương lấy từ mục lục sẽ gắn sai vào mọi chunk)."""
    m = _CHUONG.match(s)
    return None if m and _PAGE_REF.search(s) else m


def _unpipe(s: str) -> Optional[str]:
    """Tiêu đề Điều/Chương bị OCR dựng thành hàng bảng ("| Điều 3. Học phí | / |  |"): trả về ô chứa tiêu đề."""
    for cell in s.split("|"):
        c = cell.strip()
        if _heading(c) or _chuong(c):
            return c
    return None


def _is_skipped_appendix(lines: list[str], j: int) -> bool:
    """Dòng j là tiêu đề một phụ lục cần bỏ (biểu mẫu, hướng dẫn dùng phần mềm...: luật trong appendix_skip.jsonl)?
    Dòng dài, hoặc có chữ sau số phụ lục mà kết thúc bằng dấu câu, là câu văn bắt đầu bằng "Phụ lục I quy định...", không phải tiêu đề."""
    s = lines[j]
    rest = _APPENDIX_NUMBER.sub("", _APPENDIX_HEAD.match(s).group(1), count=1).strip()
    if len(s) > 200 or (len(rest) >= 6 and rest.endswith((".", ";", ","))):
        return False
    title = rest.split("(")[0].strip()  # bỏ "(Áp dụng...)", "(Kèm theo...)"
    if len(title) < 6 and j + 1 < len(lines):
        title = lines[j + 1].lstrip("|#* ").split("(")[0].strip()  # "PHỤ LỤC II" đứng riêng một dòng, tên ở dòng sau (bỏ "# " của OCR)
    return any(pattern.search(title) for pattern, _ in _SKIP_APPENDIX)


@dataclass
class Chunk:
    text: str
    dieu: Optional[str] = None
    chuong: Optional[str] = None
    trang: Optional[int] = None       # trang đầu / trang cuối của đoạn trong tệp gốc; None: tệp không phân trang
    trang_cuoi: Optional[int] = None


def _paged_lines(text: str) -> tuple[list[str], list[Optional[int]]]:
    """(dòng đã làm sạch, số trang của từng dòng)."""
    if not text.startswith("\f"):
        lines = clean_lines(text)
        return lines, [None] * len(lines)
    lines, pages = [], []
    for number, page in enumerate(text.split("\f")[1:], 1):
        cleaned = clean_lines(page)
        lines += cleaned
        pages += [number] * len(cleaned)
    return lines, pages


def _page_spans(pieces: list[str], lines: list[str], pages: list[Optional[int]]) -> list[tuple[Optional[int], Optional[int]]]:
    """(trang đầu, trang cuối) của từng đoạn cắt ra từ `lines`. Các bước nối / gom / tách chỉ đổi khoảng trắng, nên đếm ký tự
    khác khoảng trắng là xác định được mỗi đoạn lấy từ dòng nào mà không phải mang số trang qua từng bước."""
    owner = [page for line, page in zip(lines, pages, strict=True) for _ in "".join(line.split())]
    spans, start = [], 0
    for piece in pieces:
        end = start + len("".join(piece.split()))
        spans.append((owner[start], owner[end - 1]) if end > start else (None, None))
        start = end
    return spans


def clean_lines(text: str) -> list[str]:
    """Bỏ dòng nhiễu: số trang, header lặp, dòng mục lục, rác từ con dấu/hình/sơ đồ."""
    out = []
    for raw in text.replace("\u0000", "").splitlines():
        s = raw.strip()
        if not s:
            continue
        s = _REPEAT.sub(r"\1", s)
        if "|" in s:
            s = _unpipe(s) or s  # không để bộ lọc "dòng toàn ký hiệu" xóa mất tiêu đề nằm trong hàng bảng
        toc = _TOC_LINE.search(s)
        if toc and _APPENDIX_HEAD.match(s) and not _TOC_PAGE.search(s):
            s, toc = s[:toc.start()].rstrip(), None  # tiêu đề phụ lục mẫu có đuôi chấm để trống ("KHOA........"), không phải mục lục (có số trang)
        if _PAGE_NUM.match(s) or _RUNNING_HEADER.search(s) or toc:
            continue
        letters = sum(c.isalpha() for c in s)
        digits = sum(c.isdigit() for c in s)
        # Dòng toàn ký hiệu: hình vẽ, con dấu, chữ ký. Dòng bảng Markdown hợp lệ (vd bảng quy đổi điểm) và dòng nhiều số vẫn giữ.
        is_table_row = s.startswith("|") and s.endswith("|") and s.count("|") >= 3 and any(c.isalnum() for c in s)
        if not is_table_row and len(s) >= 4 and letters / len(s) < 0.5 and digits / len(s) < 0.3:
            continue
        if len(s) <= 2:
            continue
        out.append(s)
    return out


def _join_units(lines: list[str]) -> list[str]:
    """Nối các dòng bị xuống hàng cứng của OCR thành đơn vị khoản/điểm/dòng bảng."""
    units: list[str] = []
    for s in lines:
        starts_new = _KHOAN.match(s) or _DIEM.match(s) or "|" in s
        prev_table = bool(units) and "|" in units[-1]
        if units and not starts_new and not prev_table:
            units[-1] += " " + s
        else:
            units.append(s)
    return units


def _pack(units: list[str], limit: int) -> list[str]:
    """Gom đơn vị liền nhau thành nhóm không vượt limit; không tách giữa một khoản và các điểm của nó."""
    groups: list[list[str]] = []
    for u in units:
        if _KHOAN.match(u) or not groups:
            groups.append([u])
        else:
            groups[-1].append(u)
    chunks: list[str] = []
    cur = ""
    for g in groups:
        body = "\n".join(g)
        if len(body) > limit:  # một khoản quá dài: tách theo điểm / dòng, cuối cùng theo câu
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_split_long(g, limit))
        elif cur and len(cur) + 1 + len(body) > limit:
            chunks.append(cur)
            cur = body
        else:
            cur = f"{cur}\n{body}" if cur else body
    if cur:
        chunks.append(cur)
    return chunks


def _split_long(units: list[str], limit: int) -> list[str]:
    parts: list[str] = []
    cur = ""
    for u in units:
        # Câu đơn lẻ vẫn quá dài (không có cấu trúc): cắt theo dấu chấm
        pieces = [u] if len(u) <= limit else re.split(r"(?<=[.;])\s+", u)
        for p in pieces:
            if cur and len(cur) + 1 + len(p) > limit:
                parts.append(cur)
                cur = p
            else:
                cur = f"{cur}\n{p}" if cur else p
    if cur:
        parts.append(cur)
    return parts


def _find_sections(lines: list[str]) -> list[tuple[int, int, str]]:
    """Các tiêu đề Điều thuộc phần thân: chuỗi tiêu đề có số tăng dần tốt nhất, điểm = số tiêu đề trong chuỗi trừ số tiêu đề bị
    bỏ qua NẰM GIỮA chuỗi (hòa thì lấy chuỗi bắt đầu muộn hơn, tức gọn hơn). Bìa Quyết định ("Điều 1-3"), mục lục và dẫn chiếu lạc
    dòng không vào chuỗi: nối bìa sang thân bài sẽ phải bỏ qua cả các Điều 1, 2 thật nằm giữa, còn một dòng nhiễu lạc chỉ bị bỏ
    qua một lần. (Cách cũ "lần xuất hiện cuối + lọc tham lam" bị một dòng mục lục số cao đứng sớm chặn hết tiêu đề thật phía sau.)
    """
    heads = [(i, *h) for i, s in enumerate(lines) if (h := _heading(s))]
    best: list[tuple[int, int, int]] = []  # theo từng tiêu đề: (điểm chuỗi kết thúc ở đó, vị trí bắt đầu, tiêu đề đứng trước)
    for j, (pos, n, _) in enumerate(heads):
        cand = (1, pos, -1)
        for k in range(j):
            if heads[k][1] < n:
                cand = max(cand, (best[k][0] + 1 - (j - k - 1), best[k][1], k))
        best.append(cand)
    if not best:
        return []
    j = max(range(len(heads)), key=lambda j: (best[j][0], best[j][1], heads[j][0]))
    chain = []
    while j >= 0:
        chain.append(heads[j])
        j = best[j][2]
    return chain[::-1]


def _chuong_label(m: re.Match) -> str:
    num = m.group(1).upper().translate(str.maketrans("J1L", "III"))  # OCR đọc "I" thành J/1/l
    title = m.group(2).strip()
    return f"Chương {num}" + (f" {title}" if title else "")


def chunk_document(text: str, source: str) -> list[Chunk]:
    lines, pages = _paged_lines(text)
    if not lines:
        return []
    sections = _find_sections(lines)
    if len(sections) < 3:
        return _chunk_unstructured(lines, pages, source)

    chunks: list[Chunk] = []
    chuong: Optional[str] = None
    for s in lines[max(0, sections[0][0] - 5):sections[0][0]]:  # Chương I nằm ngay trước Điều 1
        if _chuong(s):
            chuong = _chuong_label(_chuong(s))
    starts = [i for i, _, _ in sections] + [len(lines)]
    for k, (i, n, title) in enumerate(sections):
        section_chuong = chuong
        body_lines, body_pages = [], []
        skipping = False
        skip_appendix = False  # đang ở trong phụ lục bị bỏ, kéo dài đến tiêu đề phụ lục kế tiếp (hoặc hết văn bản)
        for j in range(i + 1, starts[k + 1]):
            s = lines[j]
            mc = _chuong(s)
            if mc:
                chuong = _chuong_label(mc)
                continue
            if _NOI_NHAN.match(s):
                skipping = True  # khối nơi nhận + chữ ký cuối văn bản
            if _PHULUC.match(s):
                skipping = False
            if _APPENDIX_HEAD.match(s):
                skip_appendix = _is_skipped_appendix(lines, j)
            if not skipping and not skip_appendix:
                body_lines.append(s)
                body_pages.append(pages[j])
        dieu = f"Điều {n}" + (f". {title}" if title else "")
        prefix = f"[{source}" + (f" – {section_chuong}" if section_chuong else "") + f" – {dieu}]"
        units = _join_units(body_lines)
        body = "\n".join(units)
        if not body.strip() and not title:
            continue
        pieces = [body] if len(prefix) + len(body) <= MAX_CHARS else _pack(units, TARGET_CHARS)
        pieces = pieces or [body]
        for first, (p, (start, end)) in enumerate(zip(pieces, _page_spans(pieces, body_lines, body_pages))):
            if first == 0:  # đoạn đầu mang cả dòng tiêu đề Điều, có thể nằm ở trang trước phần nội dung
                start, end = pages[i], end or pages[i]
            chunks.append(Chunk(f"{prefix}\n{p}".strip(), dieu=dieu, chuong=section_chuong, trang=start, trang_cuoi=end))
    return _merge_tiny(chunks)


def _chunk_unstructured(lines: list[str], pages: list[Optional[int]], source: str) -> list[Chunk]:
    """Thông báo, hướng dẫn, biểu mẫu: không có Điều, gom theo khoản/đoạn."""
    for i, s in enumerate(lines):  # bỏ khối nơi nhận + chữ ký cuối văn bản
        if _NOI_NHAN.match(s):
            lines = lines[:i]
            break
    units = _join_units(lines)
    prefix = f"[{source}]"
    pieces = _pack(units, TARGET_CHARS)
    spans = _page_spans(pieces, lines, pages[:len(lines)])
    return _merge_tiny([Chunk(f"{prefix}\n{p}", trang=start, trang_cuoi=end) for p, (start, end) in zip(pieces, spans)])


def _merge_tiny(chunks: list[Chunk]) -> list[Chunk]:
    """Gộp chunk quá ngắn vào chunk kề sau (chunk cuối thì gộp vào chunk trước)."""
    out: list[Chunk] = []
    for c in chunks:
        if out and len(out[-1].text) < MIN_CHARS:
            prev = out.pop()
            c = Chunk(f"{prev.text}\n{c.text}", dieu=prev.dieu, chuong=prev.chuong, trang=prev.trang, trang_cuoi=c.trang_cuoi)
        out.append(c)
    if len(out) > 1 and len(out[-1].text) < MIN_CHARS:
        last = out.pop()
        out[-1].text += f"\n{last.text}"
        out[-1].trang_cuoi = last.trang_cuoi
    return out


def infer_metadata(source: str) -> dict:
    """Suy ra loại văn bản và khóa áp dụng (khoa_tu..khoa_den, thiếu = không giới hạn) từ tên tài liệu."""
    s = source.lower()
    loai = next((value for pattern, value in _DOC_TYPES if pattern.match(s)), "khac")  # app/texts/document_types.jsonl
    meta = {"loai_van_ban": loai}
    m = re.search(r"kh[oó][aáà]\s*(\d{4}(?:\s*[,\-–]\s*\d{4})*)(.{0,25})", s)
    if m:
        years = [int(y) for y in re.findall(r"\d{4}", m.group(1))]
        meta["khoa"] = re.sub(r"\s+", "", m.group(1))
        after, before = m.group(2), s[:m.start()]
        if "trở về trước" in after:
            meta["khoa_den"] = max(years)
        elif "trở đi" in after or "trở về sau" in after or before.rstrip().endswith("từ"):
            meta["khoa_tu"] = min(years)
        else:
            meta["khoa_tu"], meta["khoa_den"] = min(years), max(years)
    return meta

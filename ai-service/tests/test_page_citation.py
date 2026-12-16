"""So trang di tu bo trich xuat (moi trang mo dau bang "\\f") qua chunker vao payload va prompt."""
import io

import pymupdf
from docx import Document
from docx.oxml import OxmlElement

from app.ingest import chunker
from app.ocr import extract
from app.router import guard


def _texts(chunks):
    return [c.text for c in chunks]


def _sentence(n):
    return f"{n}. Sinh viên phải hoàn thành đầy đủ nghĩa vụ học tập theo quy định số {n} của Nhà trường trong học kỳ."


def test_page_markers_do_not_change_chunk_text():
    pages = ["Điều 1. Phạm vi\n" + "\n".join(_sentence(i) for i in range(1, 8)),
             "\n".join(_sentence(i) for i in range(8, 20)),
             "Điều 2. Đối tượng\n" + _sentence(20),
             "Điều 3. Hiệu lực\n" + _sentence(21)]
    paged = chunker.chunk_document(extract._paged(pages), "Quy chế")
    plain = chunker.chunk_document("\n\n".join(pages), "Quy chế")
    assert _texts(paged) == _texts(plain)
    assert all(c.trang is None and c.trang_cuoi is None for c in plain)


def test_each_chunk_gets_the_pages_its_content_comes_from():
    pages = ["Điều 1. Phạm vi\n" + "\n".join(_sentence(i) for i in range(1, 8)),
             "\n".join(_sentence(i) for i in range(8, 20)),
             "Điều 2. Đối tượng\n" + _sentence(20),
             "Điều 3. Hiệu lực\n" + _sentence(21)]
    chunks = chunker.chunk_document(extract._paged(pages), "Quy chế")
    assert len(chunks) == 3  # Điều 1 dai hon MAX_CHARS nen bi tach; Điều 2 va 3 ngan nen gop lam mot
    for c in chunks:
        for number in range(1, 20):
            if _sentence(number) in c.text:
                assert c.trang <= (1 if number < 8 else 2) <= c.trang_cuoi, (number, c.trang, c.trang_cuoi)
    assert chunks[0].trang == 1
    assert (chunks[-1].trang, chunks[-1].trang_cuoi) == (3, 4)


def test_heading_at_the_bottom_of_a_page_starts_the_citation_there():
    pages = ["Điều 1. Phạm vi\n" + _sentence(1) + "\n" + _sentence(4) + "\nĐiều 2. Đối tượng áp dụng",
             _sentence(2) + "\n" + _sentence(5), "Điều 3. Hiệu lực\n" + _sentence(3) + "\n" + _sentence(6)]
    second = next(c for c in chunker.chunk_document(extract._paged(pages), "Q") if c.dieu.startswith("Điều 2"))
    assert (second.trang, second.trang_cuoi) == (1, 2)


def test_unstructured_document_and_empty_first_page():
    chunks = chunker.chunk_document(extract._paged(["", "Thông báo về lịch nghỉ lễ của Nhà trường trong năm học này."]), "TB")
    assert [(c.trang, c.trang_cuoi) for c in chunks] == [(2, 2)]


def test_pdf_pages_are_marked_and_counted():
    doc = pymupdf.open()
    for text in ("Trang mot cua tai lieu", "Trang hai cua tai lieu"):
        doc.new_page().insert_text((72, 72), text)
    result = extract.extract(doc.tobytes(), "a.pdf")
    assert result.text == "\fTrang mot cua tai lieu\n\n\fTrang hai cua tai lieu"


def _docx_bytes(paragraphs, breaks_before=()):
    doc = Document()
    for i, text in enumerate(paragraphs):
        run = doc.add_paragraph().add_run()
        if i in breaks_before:
            run._r.append(OxmlElement("w:lastRenderedPageBreak"))
        run.add_text(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_docx_uses_the_page_breaks_word_rendered():
    result = extract.extract(_docx_bytes(["mot", "hai", "ba"], breaks_before={2}), "a.docx")
    assert result.text == "\f\nmot\nhai\n\f\nba"


def test_docx_without_rendered_breaks_has_no_page_numbers():
    assert extract.extract(_docx_bytes(["mot", "hai"]), "a.docx").text == "mot\nhai"


def test_form_feed_in_txt_is_not_a_page_break():
    assert extract.extract(b"mot\x0chai", "a.txt").text == "mot\nhai"


def test_prompt_shows_the_page_label_only_when_known():
    hit = {"source": "Q", "text": "noi dung"}
    assert "Trang:" not in guard.build_user_message("h?", [hit])
    assert "Trang: 3\n" in guard.build_user_message("h?", [{**hit, "payload": {"trang": 3, "trang_cuoi": 3}}])
    assert "Trang: 3-4\n" in guard.build_user_message("h?", [{**hit, "payload": {"trang": 3, "trang_cuoi": 4}}])

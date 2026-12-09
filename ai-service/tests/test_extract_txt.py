"""Tep TXT: giai ma UTF-8 / UTF-16, chuan hoa xuong dong, tu choi bang ma khac thay vi doc ra ky tu rac."""
import pytest

from app.ocr import extract

TEXT = "Điều 1. Phạm vi\nSinh viên nộp học phí đúng hạn."


def test_txt_duoc_ho_tro():
    assert extract.is_supported("quydinh.txt") and extract.is_supported("QUYDINH.TXT")


@pytest.mark.parametrize("data", [
    TEXT.encode("utf-8"),
    b"\xef\xbb\xbf" + TEXT.encode("utf-8"),
    TEXT.encode("utf-16"),  # co BOM
    TEXT.replace("\n", "\r\n").encode("utf-8"),
    TEXT.replace("\n", "\r").encode("utf-8"),
], ids=["utf8", "utf8-bom", "utf16-bom", "crlf", "cr"])
def test_doc_dung_van_ban(data):
    result = extract.extract(data, "quydinh.txt")
    assert result.text == TEXT and result.pages is None and result.ocr_pages == 0


def test_bang_ma_khac_bi_tu_choi():
    with pytest.raises(extract.UnreadableFile):
        extract.extract(b"\xd0i\xeau 1. Ph\xe1m vi", "quydinh.txt")  # Windows-1258, khong phai UTF-8 hop le


def test_ky_tu_nul_bi_bo():
    assert extract.extract(b"abc\x00def", "a.txt").text == "abcdef"

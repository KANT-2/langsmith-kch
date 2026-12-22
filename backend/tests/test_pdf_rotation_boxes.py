"""돌아간 PDF 쪽에서도 줄 좌표가 화면에 보이는 방향(쪽 크기)과 맞는지 확인한다."""

import pymupdf
import pytest

from app.passes import pdf_ocr


def _pdf(rotation: int) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=594)
    page.insert_text((40, 60), "CONTRACT 2400000", fontsize=14)
    page.set_rotation(rotation)
    return doc.tobytes()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_line_box_matches_rendered_text(rotation):
    data = _pdf(rotation)
    info = pdf_ocr.open_pdf(data).page_text(0)
    x0, y0, x1, y1 = info["lines"][0]["bbox"]
    assert 0 <= x0 < x1 <= info["width"] and 0 <= y0 < y1 <= info["height"]
    # 화면에 그린 그림에서 글자(어두운 점)가 실제로 그 칸 안에 있는지 본다
    pix = pymupdf.open(stream=data, filetype="pdf")[0].get_pixmap()
    dark = [
        (x, y) for y in range(pix.height) for x in range(pix.width) if sum(pix.pixel(x, y)) < 300
    ]
    assert dark
    assert all(x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2 for x, y in dark)

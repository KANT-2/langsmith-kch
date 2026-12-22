"""PDF 페이지 나누기·텍스트층 추출·스캔 페이지 래스터화 (PyMuPDF).

- 텍스트가 들어 있는 디지털 PDF 쪽은 `text_layer`로, 글자가 없는 스캔 쪽은 `empty`로 표시하고
  OCR 엔진이 있을 때만 이미지로 렌더링해 OCR한다. 텍스트가 없다고 쪽을 지어내지 않는다.
- PyMuPDF를 못 쓰면 `open_pdf`가 available=False를 돌려주고 호출부가 기존 텍스트 해석으로
  내려간다(이때 스캔 쪽 OCR은 하지 못한다고 경고한다).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _normalize_pdf_text(text: str) -> str:
    """PDF 폰트가 NBSP·비분리 하이픈(U+2010/2011)을 쓰는 경우가 있어 ASCII로 맞춘다.

    이걸 안 맞추면 날짜·전화번호·계좌번호 regex와 개인정보 마스킹이 그대로 뚫린다.
    """
    return (
        text.replace("\xa0", " ")
        .replace("\u2010", "-")
        .replace("\u2011", "-")
        .replace("\u2012", "-")
        .replace("\u2013", "-")
        .replace("\u2212", "-")
    )


def pymupdf_available() -> bool:
    try:
        import pymupdf  # noqa: F401

        return True
    except Exception:
        try:
            import fitz  # noqa: F401

            return True
        except Exception:
            return False


def _import_pymupdf():
    try:
        import pymupdf

        return pymupdf
    except Exception:
        import fitz

        return fitz


@dataclass
class PdfDocument:
    available: bool = False
    ok: bool = False
    page_count: int = 0
    error: str | None = None
    _doc: Any = None
    _pymupdf: Any = None
    pages_cache: dict[int, dict[str, Any]] = field(default_factory=dict)

    def close(self) -> None:
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
            self._doc = None

    def page_text(self, index: int) -> dict[str, Any]:
        """0-based index 페이지의 텍스트·줄 bbox·크기. 없으면 빈 쪽."""
        if index in self.pages_cache:
            return self.pages_cache[index]
        empty = {
            "page": index + 1,
            "text": "",
            "width": None,
            "height": None,
            "lines": [],
            "has_text": False,
        }
        if not self.ok or self._doc is None:
            return empty
        try:
            page = self._doc.load_page(index)
            rect = page.rect
            data = page.get_text("dict")
            lines: list[dict[str, Any]] = []
            texts: list[str] = []
            for block in data.get("blocks", []):
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    text = "".join(str(s.get("text", "")) for s in spans)
                    text = _normalize_pdf_text(text)
                    text = text.strip()
                    if not text:
                        continue
                    bbox = line.get("bbox")
                    if bbox and len(bbox) == 4 and page.rotation:
                        # get_text는 회전 전 좌표를 준다. 쪽 크기(rect)와 같은 방향으로 맞춘다
                        bbox = tuple(self._pymupdf.Rect(bbox) * page.rotation_matrix)
                    box = [round(float(v), 2) for v in bbox] if bbox and len(bbox) == 4 else None
                    lines.append({"text": text, "bbox": box, "confidence": None})
                    texts.append(text)
            text = _normalize_pdf_text("\n".join(texts))
            info = {
                "page": index + 1,
                "text": text,
                "width": round(float(rect.width), 2),
                "height": round(float(rect.height), 2),
                "lines": lines,
                "has_text": bool(text.strip()),
            }
            self.pages_cache[index] = info
            return info
        except Exception as e:  # pragma: no cover - 손상된 쪽
            return {**empty, "error": type(e).__name__}

    def render_png(self, index: int, *, dpi: int = 150) -> tuple[bytes, int, int]:
        """0-based index 페이지를 PNG로 렌더링한다."""
        if not self.ok or self._doc is None:
            raise RuntimeError("pdf_unavailable")
        page = self._doc.load_page(index)
        zoom = dpi / 72.0
        matrix = self._pymupdf.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("png"), int(pix.width), int(pix.height)


def open_pdf(data: bytes) -> PdfDocument:
    if not data:
        return PdfDocument(available=pymupdf_available(), ok=False, error="empty")
    if not pymupdf_available():
        return PdfDocument(available=False, ok=False, error="pymupdf_not_installed")
    try:
        pymupdf = _import_pymupdf()
        doc = pymupdf.open(stream=data, filetype="pdf")
        if getattr(doc, "needs_pass", False):
            doc.close()
            return PdfDocument(available=True, ok=False, error="password_protected")
        count = int(doc.page_count)
        return PdfDocument(available=True, ok=True, page_count=count, _doc=doc, _pymupdf=pymupdf)
    except Exception as e:
        return PdfDocument(available=True, ok=False, error=type(e).__name__)


__all__ = ["PdfDocument", "open_pdf", "pymupdf_available"]

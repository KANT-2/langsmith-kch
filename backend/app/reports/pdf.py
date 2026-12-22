"""수행 기록 PDF 실제 생성기 (E04 · 05-10).

- 목표 기록 내보내기(``p0b.goal_tools.build_export``)의 구조화 문서를 A4 PDF로 그린다
- 한글 폰트(NanumGothic, OFL)를 임베드해 다른 기기·뷰어에서도 한글이 깨지지 않게 한다
- 목표·사건·처리 단계·근거·승인 이력·금액·날짜·처리 기록·타임라인을 표로 담는다
- 개인정보는 build_export 단계에서 이미 마스킹된 값만 받는다 (원문을 다시 쓰지 않음)
- 빈 기록은 "기록이 없어요"로 표시하고, 페이지마다 머리글·쪽 번호를 반복한다
"""

from __future__ import annotations

import os
import pathlib
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace

FONT_ENV = "TTEDON_PDF_FONT"
FONT_NAME = "Nanum"
BUNDLED_FONT = pathlib.Path(__file__).resolve().parent / "fonts" / "NanumGothic-Regular.ttf"

FOREST = (22, 90, 55)
FOREST_LIGHT = (42, 140, 81)
INK = (21, 31, 24)
INK_SUB = (78, 90, 80)
INK_MUTE = (130, 140, 130)
LINE = (227, 231, 221)
PAPER = (247, 249, 246)
WHITE = (255, 255, 255)
PAGE_W = 210.0
MARGIN = 16.0
CONTENT_W = PAGE_W - MARGIN * 2
ROUTE_LABEL = {"card_company": "카드사", "business": "업체", "guarantor": "보증"}
STATUS_LABEL = {
    "pending_approval": "승인 대기",
    "approved": "승인됨",
    "mock_sent": "모의 발송함",
    "rejected": "거절",
    "invalidated": "무효",
    "superseded": "고쳐 씀",
    "waiting_approval": "승인 대기",
    "waiting_external": "답변 대기",
    "running": "진행 중",
    "partial": "일부 받음",
    "replan_needed": "재계획 필요",
    "retrying": "재확인 중",
    "on_hold": "확인 필요",
    "paused": "멈춤",
    "completed": "완료",
    "cancelled": "취소",
    "done": "완료",
    "skipped": "건너뜀",
    "blocked": "막힘",
    "failed": "실패",
    "pending": "예정",
}


class PdfFontMissing(RuntimeError):
    """한글 폰트 파일을 찾지 못했다. 화면·API는 500 pdf_font_missing으로 알린다."""


def font_path() -> pathlib.Path:
    """TTEDON_PDF_FONT → 번들 NanumGothic 순서. 없으면 PdfFontMissing."""
    env = (os.environ.get(FONT_ENV) or "").strip()
    candidates = [pathlib.Path(env).expanduser()] if env else []
    candidates.append(BUNDLED_FONT)
    for path in candidates:
        if path.is_file():
            return path
    raise PdfFontMissing(
        "한글 PDF 폰트를 찾지 못했어요. backend/app/reports/fonts/NanumGothic-Regular.ttf "
        "또는 TTEDON_PDF_FONT 경로를 확인해 주세요"
    )


_GLYPH_FALLBACK = {chr(0x2460 + i): f"({i + 1})" for i in range(20)}
_GLYPH_FALLBACK.update({"•": "·", "▪": "·", "✓": "O", "✔": "O", "✕": "X", "✖": "X"})


def _clean(value: Any) -> str:
    """PDF로 그리기 전 정리. NanumGothic에 없는 원숫자·기호는 비슷한 글자로 바꾼다."""
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(_GLYPH_FALLBACK.get(ch, ch) for ch in text)
    return "".join(ch for ch in text if ch == "\n" or ch >= " ")


def _won(value: Any) -> str:
    try:
        return f"{int(value):,}원"
    except (TypeError, ValueError):
        return "—"


def _short_dt(value: Any) -> str:
    text = _clean(value)
    if "T" in text:
        text = text[:19].replace("T", " ")
    elif len(text) >= 19:
        text = text[:19]
    return text


class ReportPdf(FPDF):
    def __init__(self, *, goal_id: str, title: str) -> None:
        super().__init__(format="A4", unit="mm")
        self.goal_id = goal_id
        self.doc_title = title
        self.set_margins(MARGIN, 14.0, MARGIN)
        self.set_auto_page_break(auto=True, margin=18.0)
        self.add_font(FONT_NAME, "", str(font_path()))
        self.set_title(f"{title} — 떼돈 수행 기록")
        self.set_author("떼돈 v1.5")
        self.set_subject("떼돈 맡긴 일 수행 기록")
        self.set_creator("떼돈 v1.5 기록 PDF")

    def resolve_font(self) -> None:
        self.add_font(FONT_NAME, "", str(font_path()))

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font(FONT_NAME, size=8)
        self.set_text_color(*INK_MUTE)
        self.cell(CONTENT_W, 6, _clean(f"{self.doc_title} · 수행 기록"), align="L")
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(MARGIN, 17.5, PAGE_W - MARGIN, 17.5)
        self.ln(7)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font(FONT_NAME, size=8)
        self.set_text_color(*INK_MUTE)
        self.cell(
            CONTENT_W,
            6,
            f"떼돈 v1.5 · {self.goal_id} · {self.page_no()}/{{nb}}쪽",
            align="C",
        )


def _heading(pdf: ReportPdf, text: str) -> None:
    if pdf.get_y() > 255:
        pdf.add_page()
    pdf.ln(3.5)
    pdf.set_font(FONT_NAME, size=12)
    pdf.set_text_color(*FOREST)
    pdf.cell(CONTENT_W, 7, _clean(text), align="L")
    pdf.ln(7)
    pdf.set_draw_color(*FOREST_LIGHT)
    pdf.set_line_width(0.5)
    pdf.line(MARGIN, pdf.get_y(), MARGIN + 18, pdf.get_y())
    pdf.ln(3)


def _empty(pdf: ReportPdf, text: str = "기록이 없어요") -> None:
    pdf.set_font(FONT_NAME, size=9)
    pdf.set_text_color(*INK_SUB)
    pdf.set_fill_color(*PAPER)
    pdf.set_draw_color(*LINE)
    pdf.multi_cell(
        CONTENT_W,
        7,
        _clean(text),
        border=1,
        fill=True,
        align="L",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)


def _paragraph(pdf: ReportPdf, text: str, *, size: float = 9, color=INK, h: float = 5.2) -> None:
    pdf.set_font(FONT_NAME, size=size)
    pdf.set_text_color(*color)
    pdf.multi_cell(CONTENT_W, h, _clean(text), align="L", new_x="LMARGIN", new_y="NEXT")


def _table(
    pdf: ReportPdf,
    columns: list[str],
    rows: list[list[Any]],
    widths: list[float],
    *,
    empty_text: str = "기록이 없어요",
    size: float = 8.2,
) -> None:
    if not rows:
        _empty(pdf, empty_text)
        return
    total = sum(widths)
    scaled = [w * CONTENT_W / total for w in widths]
    pdf.set_font(FONT_NAME, size=size)
    pdf.set_text_color(*INK)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.15)
    head_style = FontFace(color=WHITE, fill_color=FOREST)
    with pdf.table(
        col_widths=scaled,
        width=CONTENT_W,
        line_height=5.0,
        headings_style=head_style,
        text_align="LEFT",
        first_row_as_headings=True,
        borders_layout="HORIZONTAL_LINES",
        padding=(1.6, 1.8, 1.6, 1.8),
    ) as table:
        head = table.row(style=head_style)
        for col in columns:
            head.cell(_clean(col))
        for i, row in enumerate(rows):
            tr = table.row(style=FontFace(color=INK, fill_color=PAPER if i % 2 else WHITE))
            for cell in row:
                tr.cell(_clean(cell))
    pdf.ln(2)


def _case_blocks(pdf: ReportPdf, doc: dict[str, Any]) -> None:
    _heading(pdf, "사건 정보")
    cases = doc.get("cases") or []
    if not cases:
        _empty(pdf, "연결된 사건 기록이 없어요")
        return
    for case in cases:
        _paragraph(
            pdf,
            f"{case.get('case_id')} · {case.get('decision')} · {case.get('summary')}",
            size=9.5,
            color=INK,
            h=5.4,
        )
        p = case.get("pass") or {}
        if p:
            total_s = p.get("total_sessions")
            used_s = p.get("used_sessions")
            _paragraph(
                pdf,
                "이용권: "
                + " ".join(
                    x for x in (p.get("business_name"), p.get("branch"), p.get("product_name")) if x
                )
                + f" · {_won(p.get('price'))}"
                + f" · 총 {total_s if total_s is not None else '—'}회"
                + f" 중 {used_s if used_s is not None else '—'}회 사용"
                + (f" · 만료일 {p.get('expires_on')}" if p.get("expires_on") else ""),
                size=8.8,
                color=INK_SUB,
            )
        money = case.get("money") or {}
        if money:
            bits = []
            if money.get("unused_value") is not None:
                bits.append(f"남은 이용권 환산액 {_won(money['unused_value'])}")
            if money.get("remaining_installment_principal") is not None:
                bits.append(f"남은 할부 원금 {_won(money['remaining_installment_principal'])}")
            if money.get("remaining_sessions") is not None:
                bits.append(f"남은 횟수 {money['remaining_sessions']}회")
            if money.get("next_billing_on"):
                bits.append(f"다음 결제일 {money['next_billing_on']}")
            if bits:
                _paragraph(pdf, "금액·일정: " + " · ".join(bits), size=8.8, color=INK_SUB)
            if money.get("basis"):
                _paragraph(pdf, f"계산 근거: {money['basis']}", size=8.3, color=INK_MUTE)
        refund = case.get("refund") or {}
        if refund:
            bits = [f"예정일 {refund.get('expected_refund_on')}"]
            if refund.get("expected_refund_amount") is not None:
                bits.append(f"예상 {_won(refund['expected_refund_amount'])}")
            if refund.get("received_amount") is not None:
                bits.append(f"받은 금액 {_won(refund['received_amount'])}")
            if refund.get("remaining_amount") is not None:
                bits.append(f"남은 금액 {_won(refund['remaining_amount'])}")
            bits.append(f"상태 {refund.get('status')}")
            _paragraph(pdf, "환불 확인: " + " · ".join(bits), size=8.8, color=INK_SUB)
        if case.get("checklist"):
            _paragraph(
                pdf,
                "확인할 것: " + " / ".join(str(x) for x in case["checklist"]),
                size=8.3,
                color=INK_MUTE,
            )
        pdf.ln(2.2)


def render_pdf(doc: dict[str, Any]) -> bytes:
    """build_export의 document(dict)를 받아 PDF 바이트를 만든다."""
    title = str(doc.get("title") or "맡긴 일")
    pdf = ReportPdf(goal_id=str(doc.get("goal_id") or "goal"), title=title)
    pdf.add_page()

    pdf.set_font(FONT_NAME, size=19)
    pdf.set_text_color(*FOREST)
    pdf.multi_cell(CONTENT_W, 9.5, _clean(title), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    status_label = doc.get("status_label") or doc.get("status") or ""
    pdf.set_font(FONT_NAME, size=10.5)
    pdf.set_text_color(*INK)
    pdf.cell(CONTENT_W, 6.5, _clean(f"수행 기록 · {status_label}"))
    pdf.ln(6.5)
    pdf.set_font(FONT_NAME, size=8.3)
    pdf.set_text_color(*INK_MUTE)
    pdf.cell(
        CONTENT_W,
        5,
        _clean(f"목표 ID {doc.get('goal_id')} · 내보낸 시각 {_short_dt(doc.get('generated_at'))}"),
    )
    pdf.ln(7.5)

    pdf.set_fill_color(*PAPER)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.2)
    _paragraph(pdf, str(doc.get("disclaimer") or ""), size=8.3, color=INK_SUB, h=5)
    if doc.get("privacy", {}).get("masked"):
        _paragraph(
            pdf,
            "개인정보 마스킹 적용: "
            f"{doc['privacy'].get('mask_count', 0)}곳 (전화·주민번호·이메일·계좌 등)",
            size=8.0,
            color=INK_MUTE,
            h=4.8,
        )

    _heading(pdf, "요약")
    _table(pdf, ["항목", "값"], doc.get("overview") or [], [40, 130], size=8.6)

    _case_blocks(pdf, doc)

    _heading(pdf, "금액·날짜")
    rows: list[list[Any]] = []
    for a in doc.get("amounts") or []:
        rows.append(["금액", a.get("label"), _won(a.get("value")), a.get("source")])
    for d in doc.get("dates") or []:
        rows.append(["날짜", d.get("label"), d.get("date"), d.get("source")])
    _table(
        pdf,
        ["구분", "항목", "값", "출처"],
        rows,
        [14, 40, 38, 86],
        empty_text="금액·날짜 기록이 없어요",
    )

    _heading(pdf, "진행 단계")
    step_rows = []
    for s in doc.get("steps") or []:
        tools = ", ".join(str(t) for t in (s.get("tools") or [])) or "—"
        step_rows.append(
            [
                s.get("status_label") or s.get("status") or "",
                s.get("title") or "",
                s.get("attempts") or 0,
                tools,
                s.get("error") or "—",
            ]
        )
    _table(
        pdf,
        ["상태", "단계", "시도", "도구", "오류"],
        step_rows,
        [20, 50, 10, 64, 34],
        empty_text="진행 단계 기록이 없어요",
    )

    _heading(pdf, "근거")
    ev_rows = [
        [
            e.get("step") or "",
            e.get("tool") or "",
            "성공" if e.get("ok") else "실패",
            e.get("detail") or "—",
        ]
        for e in doc.get("evidence") or []
    ]
    _table(
        pdf,
        ["단계", "도구·근거", "결과", "내용"],
        ev_rows,
        [34, 26, 12, 106],
        empty_text="기록된 근거 실행이 없어요",
    )

    _heading(pdf, "승인 이력")
    ap_rows = [
        [
            ap.get("draft_id") or "",
            ROUTE_LABEL.get(str(ap.get("route")), str(ap.get("route") or "")),
            STATUS_LABEL.get(str(ap.get("status")), str(ap.get("status") or "")),
            _short_dt(ap.get("created_at")),
            _short_dt(ap.get("outbox_saved_at")) if ap.get("outbox_saved_at") else "—",
        ]
        for ap in doc.get("approvals") or []
    ]
    _table(
        pdf,
        ["요청서", "경로", "상태", "만들어짐", "모의 발송함"],
        ap_rows,
        [44, 14, 22, 38, 38],
        empty_text="승인 기록이 없어요",
    )

    _heading(pdf, "처리 기록")
    rec_rows = [
        [
            _short_dt(r.get("at")),
            r.get("kind_label") or r.get("kind") or "",
            r.get("message") or "",
        ]
        for r in doc.get("records") or []
    ]
    _table(pdf, ["시각", "종류", "내용"], rec_rows, [37, 22, 119], empty_text="처리 기록이 없어요")

    _heading(pdf, "타임라인")
    tl_rows = [[t.get("at") or "", t.get("message") or ""] for t in doc.get("timeline") or []]
    _table(pdf, ["시각", "내용"], tl_rows, [37, 141], empty_text="기록이 없어요")

    give = doc.get("give_up") or {}
    if give.get("criteria") or give.get("status"):
        _heading(pdf, "포기 기준")
        _paragraph(
            pdf,
            f"기준: {give.get('criteria') or '미설정'} / 상태: {give.get('status') or '없음'}",
            size=8.6,
            color=INK_SUB,
        )

    pdf.ln(4)
    pdf.set_font(FONT_NAME, size=7.8)
    pdf.set_text_color(*INK_MUTE)
    pdf.multi_cell(
        CONTENT_W,
        4.6,
        _clean(
            "이 PDF는 떼돈이 저장한 목표·사건·요청서·처리 기록에서 자동으로 만들었어요. "
            "확인되지 않은 사실이나 수행하지 않은 일은 담지 않았어요."
        ),
        align="L",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else out.encode("latin-1")


def build_pdf(store: Any, goal_id: str, *, now_dt: Any = None) -> tuple[bytes, dict[str, Any]]:
    """목표 수행 기록을 PDF 바이트와 내보내기 데이터로. 목표가 없으면 GoalToolError(404)."""
    from app.p0b import goal_tools as gt

    out = gt.build_export(store, goal_id, now_dt=now_dt)
    data = render_pdf(out["document"])
    return data, out

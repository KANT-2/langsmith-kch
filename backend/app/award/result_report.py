"""P0-07 돈을 지킨 결과 리포트 (월간 요약 + 실제 PDF).

- #95의 실제 PDF 생성기(`app/reports/pdf.py`, fpdf2 + 번들 NanumGothic)를 그대로 재사용한다.
- 금액은 세 가지를 절대 섞지 않는다:
  1) 확인된 실제 환불 수령액 — 사용자가 H9 환불 확인에 응답해 확인된 금액만
  2) 남은 미회수액 — 환불 확인 기록의 남은 금액 합계
  3) 잠재적 예방 안내 — 금액으로 환산하지 않음 (monetary_value = None)
- 미확인 금액(환불 확인 응답 전 단순 환산액)은 합계에 넣지 않고 따로 표시한다.
- AI가 실제 수행한 일·승인/재계획 이력은 저장소의 목표·요청서·모의 발송함·처리 기록에서만 센다.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.reports.pdf import (
    CONTENT_W,
    FONT_NAME,
    FOREST,
    INK,
    INK_MUTE,
    INK_SUB,
    LINE,
    ReportPdf,
    _clean,
    _heading,
    _paragraph,
    _short_dt,
    _table,
    _won,
)

MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class ResultReportError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


class ResultPdf(ReportPdf):
    """수행 기록 PDF 생성기(ReportPdf)를 상속해 머리글·꼬리말 문구만 바꾼다."""

    def __init__(self, *, report_id: str, title: str) -> None:
        super().__init__(goal_id=report_id, title=title)
        self.set_title(f"{title} — 떼돈 결과 리포트")
        self.set_subject("떼돈 월간 돈 결과 리포트")

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font(FONT_NAME, size=8)
        self.set_text_color(*INK_MUTE)
        self.cell(CONTENT_W, 6, _clean(f"{self.doc_title} · 결과 리포트"), align="L")
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(16, 17.5, 210.0 - 16, 17.5)
        self.ln(7)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font(FONT_NAME, size=8)
        self.set_text_color(*INK_MUTE)
        self.cell(
            CONTENT_W, 6, f"떼돈 v1.5 · {self.goal_id} · {self.page_no()}/{{nb}}쪽", align="C"
        )


def _month_of(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%Y-%m")


def _parse_month(month: str | None, moment: datetime) -> str:
    if month is None:
        return _month_of(moment)
    m = MONTH_RE.match(str(month))
    if not m:
        raise ResultReportError(422, "invalid_month", "month는 YYYY-MM 형식이어야 해요")
    return str(month)


def _goal_ai_work(store) -> dict[str, Any]:
    from app.p0b import impact

    observed = impact.ai_observed(store)
    model_calls = 0
    from app.tasks import lifecycle as lc

    for g in lc.list_goals(store):
        model_calls += int((g.get("planner") or {}).get("model_calls") or 0)
    observed["model_calls"] = model_calls
    return observed


def _notifications(store) -> list[dict[str, Any]]:
    rows = []
    for doc_id, _v, body in store.list_docs("notification"):
        rows.append({**body, "notification_id": body.get("notification_id") or doc_id})
    return rows


def build(store, *, month: str | None = None, now_dt: datetime | None = None) -> dict[str, Any]:
    from app.p0b import ocr_guard
    from app.passes import refund_check as rc
    from app.schemas import RecordKind, ResolutionKind
    from app.tasks import lifecycle as lc
    from app.verify.money import summarize

    moment = now_dt or kst_now()
    mon = _parse_month(month, moment)

    # 1) 관리 중인 계약·이용권
    managed: list[dict[str, Any]] = []
    resolved: list[dict[str, Any]] = []
    for p in sorted(store.list_passes(), key=lambda x: x.pass_id):
        money = summarize(p)
        total, used = p.contract.total_sessions, p.usage.used_sessions
        remaining = total - used if total is not None and used is not None else None
        row = {
            "pass_id": p.pass_id,
            "business": " ".join(x for x in (p.business.name, p.business.branch) if x),
            "product_name": p.contract.product_name,
            "price": p.contract.price,
            "payment_method": p.payment.method.value,
            "total_sessions": total,
            "used_sessions": used,
            "remaining_sessions": remaining,
            "unused_value": money.unused_value,
            "remaining_installment_principal": money.remaining_installment_principal,
            "expires_on": p.contract.expires_on.isoformat() if p.contract.expires_on else None,
            "settled": p.is_settled(),
        }
        (resolved if p.is_settled() else managed).append(row)

    # 2) 확인된 실제 환불 수령액 / 3) 남은 미회수액
    checks = rc.list_checks(store)
    confirmed_items: list[dict[str, Any]] = []
    received_this_month = 0
    remaining_items: list[dict[str, Any]] = []
    for chk in checks:
        if str(chk.status.value) == "superseded":
            continue
        p = store.get_pass(chk.pass_id)
        where = (
            " ".join(x for x in (p.business.name, p.business.branch) if x)
            if p is not None
            else None
        )
        this_month = 0
        for h in chk.history:
            if h.response.value in ("partial", "received") and h.received_amount:
                if _month_of(h.at) == mon:
                    this_month += int(h.received_amount)
        received = int(chk.received_amount or 0)
        if received > 0:
            received_this_month += this_month
            confirmed_items.append(
                {
                    "case_id": chk.case_id,
                    "pass_id": chk.pass_id,
                    "where": where,
                    "received_total": received,
                    "received_this_month": this_month,
                    "expected_refund_amount": chk.expected_refund_amount,
                    "last_responded_at": str(chk.responded_at) if chk.responded_at else None,
                    "status": chk.status.value,
                    "source": "H9 환불 확인 응답(사용자 확인)",
                }
            )
        remaining = chk.remaining_amount
        if remaining is None and chk.expected_refund_amount is not None:
            remaining = max(int(chk.expected_refund_amount) - received, 0)
        if remaining and remaining > 0 and str(chk.status.value) not in ("received",):
            remaining_items.append(
                {
                    "case_id": chk.case_id,
                    "pass_id": chk.pass_id,
                    "where": where,
                    "remaining_amount": int(remaining),
                    "expected_refund_amount": chk.expected_refund_amount,
                    "received_amount": received,
                    "status": chk.status.value,
                    "expected_refund_on": chk.expected_refund_on.isoformat(),
                    "source": "환불 확인 기록(사용자 응답 기준)",
                }
            )

    # 금액 기록 없이 '받았어요' 해결만 있는 이용권 → 합계에 넣지 않고 따로 표시
    checks_by_case = {c.case_id: c for c in checks}
    unmeasured: list[dict[str, Any]] = []
    for p in store.list_passes():
        if not p.is_settled():
            continue
        got_amount = any(r.kind is ResolutionKind.REFUND_RECEIVED for r in p.resolutions)
        if not got_amount:
            continue
        known = any(
            (c := checks_by_case.get(case.case_id)) is not None and (c.received_amount or 0) > 0
            for case in store.list_cases(p.pass_id)
        )
        if not known:
            unmeasured.append(
                {
                    "pass_id": p.pass_id,
                    "note": "환불을 받은 사실은 확인됐지만 금액 기록이 없어 합계에 넣지 않았어요",
                }
            )

    # 확인 전 단순 환산액은 '미확인'으로 따로 (합계 제외)
    expected_unconfirmed: list[dict[str, Any]] = []
    for c in store.list_cases():
        if c.decision.value != "ACTION" or store.successor_case(c.case_id) is not None:
            continue
        if c.case_id in checks_by_case:
            continue
        p = store.get_pass(c.pass_id)
        money = summarize(p) if p is not None else None
        expected_unconfirmed.append(
            {
                "case_id": c.case_id,
                "pass_id": c.pass_id,
                "unused_value": money.unused_value if money else None,
                "note": "환불 확인 응답 전 단순 환산액 — 확인된 받은 돈이 아니어서"
                " 합계에 넣지 않아요",
            }
        )

    confirmed_total = sum(i["received_total"] for i in confirmed_items)
    remaining_total = sum(i["remaining_amount"] for i in remaining_items)

    # 3-b) 빌려준 돈(차용 약속) — 증빙 확인된 상환만 '확인된 상환 수령액'으로 센다
    from app.loans import service as loans_service
    from app.schemas import RepaymentStatus

    repayment_items: list[dict[str, Any]] = []
    receivable_items: list[dict[str, Any]] = []
    repayment_total = repayment_this_month = 0
    for loan in loans_service.list_loans(store):
        confirmed = [r for r in loan.repayments if r.status is RepaymentStatus.CONFIRMED]
        role_label = "빌려준 돈" if loan.role.value == "lender" else "빌린 돈"
        if confirmed:
            total = sum(r.amount for r in confirmed)
            month_sum = sum(r.amount for r in confirmed if r.on.strftime("%Y-%m") == mon)
            repayment_total += total
            repayment_this_month += month_sum
            repayment_items.append(
                {
                    "loan_id": loan.loan_id,
                    "counterparty_ref": loan.counterparty_ref,
                    "role": loan.role.value,
                    "role_label": role_label,
                    "confirmed_total": total,
                    "this_month": month_sum,
                    "last_confirmed_on": max(r.on for r in confirmed).isoformat(),
                    "source": "증빙 확인된 상환 기록(CONFIRMED)",
                }
            )
        if loan.role.value == "lender" and loan.status.value == "active":
            bal = loans_service.balance(loan)
            if bal and bal > 0:
                receivable_items.append(
                    {
                        "loan_id": loan.loan_id,
                        "counterparty_ref": loan.counterparty_ref,
                        "balance": int(bal),
                        "due_on": loan.due_on.isoformat() if loan.due_on else None,
                    }
                )
    receivable_total = sum(i["balance"] for i in receivable_items)

    # 4) 잠재적 예방 안내 — 금액 환산 금지
    notifications = _notifications(store)
    code_counts: dict[str, int] = {}
    for n in notifications:
        code = str(n.get("code") or "기타")
        code_counts[code] = code_counts.get(code, 0) + 1
    records = store.list_records()
    draft_ready = sum(1 for r in records if r.kind is RecordKind.DRAFT_READY)
    prevention_items = [
        {"label": "운영 종료·위험 알림(N20)", "count": code_counts.get("N20", 0)},
        {
            "label": "요청서 초안 준비 알림(N25·N26)",
            "count": code_counts.get("N25", 0) + code_counts.get("N26", 0),
        },
        {"label": "환불 예정일 경과 확인(N28)", "count": code_counts.get("N28", 0)},
        {"label": "미응답 후속 확인(N27)", "count": code_counts.get("N27", 0)},
        {"label": "준비된 요청서 초안", "count": draft_ready},
    ]
    potential_prevention = {
        "title": "잠재적 예방 안내 (확정된 금액 아님)",
        "monetary_value": None,
        "counted_in_money_totals": False,
        "items": prevention_items,
        "note": (
            "예방한 손실은 확정 금액이 아니어서 돈으로 세지 않아요. "
            "위의 '확인된 환불 수령액'·'남은 미회수액'과 합치거나 비교하지 않습니다."
        ),
    }

    # 5) AI가 실제 수행한 작업
    ai_work = _goal_ai_work(store)
    cases = store.list_cases()
    decisions = {"ACTION": 0, "HOLD": 0, "SILENT": 0}
    for c in cases:
        decisions[str(c.decision.value)] = decisions.get(str(c.decision.value), 0) + 1
    ai_work_view = dict(ai_work)
    ai_work_view["decisions"] = decisions
    ai_work_view["notifications_created"] = len(notifications)
    ai_work_view["records"] = len(records)

    # 6) 승인·실패·중단·재계획 이력
    goals = lc.list_goals(store)
    approval_rows: list[dict[str, Any]] = []
    for g in goals:
        for r in g.get("replan_reasons") or []:
            approval_rows.append(
                {
                    "at": r.get("at"),
                    "kind": "재계획",
                    "message": f"목표 {g['goal_id']} · {r.get('version')}판 · {r.get('reason')}",
                }
            )
        for h in g.get("history") or []:
            msg = str(h.get("message") or "")
            if any(
                k in msg
                for k in (
                    "승인",
                    "완료",
                    "취소",
                    "멈췄",
                    "재계획",
                    "계획을 바꿨어요",
                    "실패",
                    "막혔",
                )
            ):
                approval_rows.append(
                    {"at": h.get("at"), "kind": "목표", "message": f"목표 {g['goal_id']} · {msg}"}
                )
    kind_label = {
        "approved": "승인",
        "rejected": "거절",
        "invalidated": "무효",
        "edited": "본문 수정",
        "mock_sent": "모의 발송함 저장",
        "draft_ready": "요청서 준비",
    }
    for r in records:
        if r.kind.value in kind_label:
            approval_rows.append(
                {
                    "at": r.at.isoformat(),
                    "kind": kind_label[r.kind.value],
                    "message": f"사건 {r.case_id} · {r.message}",
                }
            )
    for o in store.list_outbox():
        approval_rows.append(
            {
                "at": o.saved_at.isoformat(),
                "kind": "모의 발송함",
                "message": f"요청서 {o.draft_id} 저장 (실제 발송 아님)",
            }
        )
    approval_rows.sort(key=lambda r: str(r.get("at") or ""))
    approval_rows = approval_rows[-80:]

    doc: dict[str, Any] = {
        "title": f"돈을 지킨 결과 리포트 · {mon}",
        "report_kind": "monthly_money_result",
        "month": mon,
        "generated_at": moment.isoformat(),
        "data_as_of": moment.isoformat(),
        "timezone": "Asia/Seoul",
        "disclaimer": (
            "이 리포트는 떼돈이 저장한 이용권·사건·환불 확인 기록·목표·요청서·"
            "모의 발송함·처리 기록에서 "
            "자동으로 만들었어요. 확인되지 않은 금액이나 예방한 손실을"
            " 확정 금액처럼 더하지 않았어요. "
            "모의 발송함은 실제 발송이 아닙니다."
        ),
        "summary": [
            {"label": "관리 중인 계약", "value": f"{len(managed)}건"},
            {"label": "확인된 환불 수령액 (누적)", "value": _won(confirmed_total)},
            {"label": f"{mon}에 확인된 수령액", "value": _won(received_this_month)},
            {"label": "확인된 상환 수령액 (누적)", "value": _won(repayment_total)},
            {"label": "남은 미회수액", "value": _won(remaining_total)},
            {"label": "빌려준 돈 미회수 잔액", "value": _won(receivable_total)},
            {"label": "잠재적 예방 안내", "value": "금액으로 환산하지 않음"},
            {
                "label": "데이터 기준일",
                "value": moment.astimezone(KST).strftime("%Y-%m-%d %H:%M KST"),
            },
        ],
        "managed_contracts": managed,
        "resolved_contracts": resolved,
        "confirmed_received": {
            "total": confirmed_total,
            "this_month": received_this_month,
            "items": confirmed_items,
            "unmeasured": unmeasured,
            "definition": "사용자가 H9 환불 확인에 응답해 실제로 받았다고 확인된 금액의 합계",
        },
        "remaining_unrecovered": {
            "total": remaining_total,
            "items": remaining_items,
            "definition": "환불 확인 기록의 남은 금액 합계 (아직 받지 못한 돈)",
        },
        "confirmed_repayments": {
            "total": repayment_total,
            "this_month": repayment_this_month,
            "items": repayment_items,
            "definition": "증빙으로 확인(CONFIRMED)된 상환만 합계에 넣어요"
            " — 기록만 된 예정·미확인 상환은 빼요",
        },
        "loan_receivables": {
            "total": receivable_total,
            "items": receivable_items,
            "definition": "빌려준 돈(lender) 중 진행 중인 약속의 증빙 확인 기준 잔액",
        },
        "expected_unconfirmed": expected_unconfirmed,
        "potential_prevention": potential_prevention,
        "ai_work": ai_work_view,
        "approval_history": approval_rows,
        "data_sources": [
            "이용권 계약·결제·이용 기록",
            "사건 판단·요청서·모의 발송함(실제 발송 아님)",
            "환불 확인 응답(H9)·해결 기록",
            "차용 약속·증빙 확인된 상환 기록",
            "맡긴 일(목표) 단계·재계획·처리 기록",
        ],
        "privacy": {"masked": False, "mask_count": 0},
    }
    masked, masks = ocr_guard.mask_deep(doc)
    masked["privacy"] = {"masked": bool(masks), "mask_count": len(masks)}
    return masked


def render_pdf(doc: dict[str, Any]) -> bytes:
    """월간 결과 리포트 dict → PDF 바이트. #95 ReportPdf의 폰트·표·머리글 기능을 재사용한다."""
    title = str(doc.get("title") or "돈을 지킨 결과 리포트")
    mon = str(doc.get("month") or "")
    pdf = ResultPdf(report_id=f"{mon} 월간", title=title)
    pdf.add_page()

    pdf.set_font(FONT_NAME, size=18)
    pdf.set_text_color(*FOREST)
    pdf.multi_cell(CONTENT_W, 9.0, _clean(title), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font(FONT_NAME, size=10)
    pdf.set_text_color(*INK)
    pdf.cell(CONTENT_W, 6.5, _clean("확인된 환불 수령액 · 남은 미회수액 · AI가 실제 한 일"))
    pdf.ln(6.5)
    pdf.set_font(FONT_NAME, size=8.3)
    pdf.set_text_color(*INK_MUTE)
    pdf.cell(
        CONTENT_W,
        5,
        _clean(f"{mon} · 데이터 기준일 {_short_dt(doc.get('data_as_of'))}"),
    )
    pdf.ln(7.5)
    _paragraph(pdf, str(doc.get("disclaimer") or ""), size=8.3, color=INK_SUB, h=5)
    if (doc.get("privacy") or {}).get("masked"):
        _paragraph(
            pdf,
            f"개인정보 마스킹 적용: {doc['privacy'].get('mask_count', 0)}곳 "
            "(전화·주민번호·이메일·계좌 등)",
            size=8.0,
            color=INK_MUTE,
            h=4.8,
        )

    _heading(pdf, "월간 요약")
    _table(
        pdf,
        ["항목", "값"],
        [[s.get("label"), s.get("value")] for s in doc.get("summary") or []],
        [70, 100],
        size=8.8,
    )

    _heading(pdf, "관리 중인 계약·이용권")
    rows = []
    for c in doc.get("managed_contracts") or []:
        rows.append(
            [
                f"{c.get('business') or ''} {c.get('product_name') or ''}".strip(),
                _won(c.get("price")),
                f"{c.get('used_sessions') if c.get('used_sessions') is not None else '—'} / "
                f"{c.get('total_sessions') if c.get('total_sessions') is not None else '—'}회",
                _won(c.get("unused_value")) if c.get("unused_value") is not None else "미확인",
                c.get("expires_on") or "미확인",
            ]
        )
    _table(
        pdf,
        ["이용권", "결제 금액", "사용/총 횟수", "남은 이용권 환산액", "만료일"],
        rows,
        [52, 28, 26, 40, 24],
        empty_text="관리 중인 계약이 없어요",
    )

    conf = doc.get("confirmed_received") or {}
    _heading(pdf, "확인된 환불 수령액 (실제 확인된 돈)")
    _paragraph(
        pdf,
        f"합계 {_won(conf.get('total', 0))} · {mon}에 확인 {_won(conf.get('this_month', 0))} — "
        f"{conf.get('definition') or ''}",
        size=8.6,
        color=INK_SUB,
    )
    _table(
        pdf,
        ["사건", "업체", "누적 받은 금액", "이번 달", "마지막 확인", "근거"],
        [
            [
                i.get("case_id"),
                i.get("where") or "—",
                _won(i.get("received_total")),
                _won(i.get("received_this_month")),
                _short_dt(i.get("last_responded_at")) if i.get("last_responded_at") else "—",
                i.get("source"),
            ]
            for i in conf.get("items") or []
        ],
        [24, 34, 26, 18, 30, 38],
        empty_text="아직 확인된 환불 수령액이 없어요",
    )
    for u in conf.get("unmeasured") or []:
        _paragraph(pdf, f"{u.get('pass_id')}: {u.get('note')}", size=8.0, color=INK_MUTE)

    rem = doc.get("remaining_unrecovered") or {}
    _heading(pdf, "남은 미회수액 (아직 받지 못한 돈)")
    _paragraph(
        pdf,
        f"합계 {_won(rem.get('total', 0))} — {rem.get('definition') or ''}",
        size=8.6,
        color=INK_SUB,
    )
    _table(
        pdf,
        ["사건", "업체", "남은 금액", "기준 금액", "받은 금액", "상태", "예정일"],
        [
            [
                i.get("case_id"),
                i.get("where") or "—",
                _won(i.get("remaining_amount")),
                _won(i.get("expected_refund_amount"))
                if i.get("expected_refund_amount") is not None
                else "미확인",
                _won(i.get("received_amount")),
                i.get("status"),
                i.get("expected_refund_on"),
            ]
            for i in rem.get("items") or []
        ],
        [24, 30, 24, 22, 22, 18, 20],
        empty_text="남은 미회수액이 없어요",
    )

    rep = doc.get("confirmed_repayments") or {}
    _heading(pdf, "확인된 상환 수령액 (실제 확인된 돈)")
    _paragraph(
        pdf,
        f"합계 {_won(rep.get('total', 0))} · {mon}에 확인 {_won(rep.get('this_month', 0))} — "
        f"{rep.get('definition') or ''}",
        size=8.6,
        color=INK_SUB,
    )
    _table(
        pdf,
        ["차용 약속", "상대", "관계", "확인된 상환액", "이번 달", "마지막 확인", "근거"],
        [
            [
                i.get("loan_id"),
                i.get("counterparty_ref") or "—",
                i.get("role_label"),
                _won(i.get("confirmed_total")),
                _won(i.get("this_month")),
                i.get("last_confirmed_on"),
                i.get("source"),
            ]
            for i in rep.get("items") or []
        ],
        [22, 16, 16, 24, 16, 20, 46],
        empty_text="아직 확인된 상환이 없어요",
    )

    loan_recv = doc.get("loan_receivables") or {}
    _heading(pdf, "빌려준 돈 미회수 잔액")
    _paragraph(
        pdf,
        f"합계 {_won(loan_recv.get('total', 0))} — {loan_recv.get('definition') or ''}",
        size=8.6,
        color=INK_SUB,
    )
    _table(
        pdf,
        ["차용 약속", "상대", "남은 잔액", "상환 기한"],
        [
            [
                i.get("loan_id"),
                i.get("counterparty_ref") or "—",
                _won(i.get("balance")),
                i.get("due_on") or "미확인",
            ]
            for i in loan_recv.get("items") or []
        ],
        [30, 20, 30, 30],
        empty_text="빌려준 돈 미회수 잔액이 없어요",
    )

    _heading(pdf, "아직 확인되지 않은 금액 (합계에 넣지 않음)")
    rows = [
        [
            e.get("case_id"),
            e.get("pass_id"),
            _won(e.get("unused_value")) if e.get("unused_value") is not None else "미확인",
            e.get("note"),
        ]
        for e in doc.get("expected_unconfirmed") or []
    ]
    _table(
        pdf,
        ["사건", "이용권", "단순 환산액(미확인)", "설명"],
        rows,
        [26, 24, 34, 86],
        empty_text="확인 전 금액이 없어요",
    )

    prev = doc.get("potential_prevention") or {}
    _heading(pdf, str(prev.get("title") or "잠재적 예방 안내 (확정된 금액 아님)"))
    _paragraph(pdf, str(prev.get("note") or ""), size=8.6, color=INK_SUB)
    _table(
        pdf,
        ["안내", "건수", "금액 환산"],
        [[i.get("label"), str(i.get("count", 0)), "하지 않음"] for i in prev.get("items") or []],
        [90, 30, 50],
        empty_text="예방 안내 기록이 없어요",
    )

    work = doc.get("ai_work") or {}
    _heading(pdf, "AI가 실제로 한 일 (저장 기록에서 센 값)")
    _table(
        pdf,
        ["항목", "값"],
        [
            [
                "맡긴 일(목표)",
                f"{work.get('tasks_tracked', 0)}건 (완료 {work.get('tasks_completed', 0)}건)",
            ],
            ["완료한 단계", f"{work.get('steps_done', 0)}개"],
            [
                "도구 실행",
                f"{work.get('tool_calls', 0)}번 "
                f"(성공 {work.get('tool_success', 0)} · 실패 {work.get('tool_failures', 0)})",
            ],
            ["재계획", f"{work.get('replans', 0)}번"],
            ["준비한 요청서", f"{work.get('drafts_prepared', 0)}건"],
            ["모의 발송함 저장", f"{work.get('mock_outbox_items', 0)}건 (실제 발송 아님)"],
            ["모델 호출", f"{work.get('model_calls', 0)}번 (0이면 규칙 판단으로 진행)"],
            [
                "사건 판단",
                f"ACTION {((work.get('decisions') or {}).get('ACTION', 0))} · "
                f"HOLD {((work.get('decisions') or {}).get('HOLD', 0))} · "
                f"SILENT {((work.get('decisions') or {}).get('SILENT', 0))}",
            ],
            ["알림 생성", f"{work.get('notifications_created', 0)}건"],
        ],
        [50, 120],
        size=8.4,
        empty_text="아직 기록이 없어요",
    )

    _heading(pdf, "승인·실패·중단·재계획 이력")
    _table(
        pdf,
        ["시각", "종류", "내용"],
        [
            [_short_dt(h.get("at")), h.get("kind"), h.get("message")]
            for h in doc.get("approval_history") or []
        ],
        [36, 20, 122],
        size=8.0,
        empty_text="승인·재계획 기록이 없어요",
    )

    _heading(pdf, "근거와 데이터 기준일")
    _paragraph(
        pdf,
        "데이터 기준일: "
        + _short_dt(doc.get("data_as_of"))
        + "\n읽은 기록: "
        + " / ".join(str(s) for s in doc.get("data_sources") or []),
        size=8.3,
        color=INK_SUB,
    )

    pdf.ln(4)
    pdf.set_font(FONT_NAME, size=7.8)
    pdf.set_text_color(*INK_MUTE)
    pdf.multi_cell(
        CONTENT_W,
        4.6,
        _clean(
            "이 PDF는 떼돈이 저장한 기록에서 자동으로 만들었어요. "
            "확인된 환불 수령액과 잠재적 예방 안내를 합치지 않았고,"
            " 확인되지 않은 금액은 합계에서 뺐어요."
        ),
        align="L",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else out.encode("latin-1")


def build_pdf(
    store, *, month: str | None = None, now_dt: datetime | None = None
) -> tuple[bytes, dict[str, Any]]:
    doc = build(store, month=month, now_dt=now_dt)
    return render_pdf(doc), doc

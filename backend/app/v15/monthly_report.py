"""G. 월간 돈 약속 리포트.

세 가지 돈을 **엄격히 분리**해서 월간으로 집계한다. 합산하지 않는다.

- `expected` 예상 회수액: 아직 받지 못한, 확인된 기준 금액(환불 확인 문서의 남은 금액·합의금,
  빌려준 경우의 확인된 잔액). 실제 성과가 아니다
- `actual` 실제 수령액: 사용자가 확인한 입금만. H9 환불 확인 이력(부분·완료)의 입금 기록과
  증빙 확인된 차용 상환. 같은 입금은 request_id·(case, at, amount) 키로 한 번만 센다
- `prevented` 잠재적 예방 금액: 만료 위험 알림·조치가 있었던 이용권의 "안 날아간 것으로 예상되는
  금액". 확정된 성과가 아니라 참고값이며(confirmed=False) 실제·예상에 더하지 않는다

- 기준일·기간·근거를 모든 숫자에 남긴다. 기록이 없으면 0이 아니라 빈 목록과 이유를 둔다
- 모든 집계는 그 세션 저장소 안에서만 돈다 (사용자별 격리)
- PDF 는 기존 리포트 PDF 글꼴·표 도우미(app/reports/pdf.py)를 재사용한다
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from typing import Any

from app.passes import refund_check as rc
from app.schemas import RefundCheckStatus
from app.v15 import replies as replies_mod
from app.v15.common import as_date, now_kst

MONTHLY_REPORT = "monthly_report"  # doc_id = "YYYY-MM"
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


class ReportError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def parse_month(month: str | None, *, as_of: date | None = None) -> tuple[str, date, date]:
    """'YYYY-MM' → (month, start, end). 없으면 기준일이 속한 달."""
    if month is None:
        d = as_of or now_kst().date()
        month = f"{d.year:04d}-{d.month:02d}"
    m = _MONTH_RE.match(month.strip())
    if not m:
        raise ReportError(422, "invalid_month", "month 는 YYYY-MM 형식이어야 해요")
    year, mon = int(m.group(1)), int(m.group(2))
    if not 1 <= mon <= 12:
        raise ReportError(422, "invalid_month", "month 가 올바르지 않아요")
    last = calendar.monthrange(year, mon)[1]
    return f"{year:04d}-{mon:02d}", date(year, mon, 1), date(year, mon, last)


def _in_month(d: date, start: date, end: date) -> bool:
    return start <= d <= end


def collect_actual(store, start: date, end: date) -> tuple[list[dict[str, Any]], int]:
    """실제 수령액 — 확인된 입금만, 중복 없이."""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1) 환불 확인(H9) 이력의 입금 기록
    for chk in rc.list_checks(store):
        for h in chk.history or []:
            if h.response.value not in ("partial", "received"):
                continue
            when = h.at.astimezone(now_kst().tzinfo).date() if h.at.tzinfo else h.at.date()
            if not _in_month(when, start, end):
                continue
            amount = h.received_amount
            if amount is None or amount <= 0:
                continue
            key = f"refund:{chk.case_id}:{h.request_id or (h.at.isoformat() + '|' + str(amount))}"
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                {
                    "kind": "refund_partial" if h.response.value == "partial" else "refund_final",
                    "case_id": chk.case_id,
                    "pass_id": chk.pass_id,
                    "date": when.isoformat(),
                    "amount": int(amount),
                    "evidence_ref": f"refund_check:{chk.case_id}@{h.at.isoformat()}",
                    "basis": "사용자가 H9 확인에서 받았다고 기록한 금액"
                    + (" (일부)" if h.response.value == "partial" else " (마지막 입금)"),
                    "confirmed": True,
                }
            )
        # 이력이 없는 옛 문서(이번 달 응답) — 한 번만 센다
        if not chk.history and chk.responded_at is not None and chk.received_amount:
            when = chk.responded_at.astimezone(now_kst().tzinfo).date()
            if _in_month(when, start, end):
                key = f"refund-legacy:{chk.case_id}"
                if key not in seen:
                    seen.add(key)
                    entries.append(
                        {
                            "kind": "refund_total",
                            "case_id": chk.case_id,
                            "pass_id": chk.pass_id,
                            "date": when.isoformat(),
                            "amount": int(chk.received_amount),
                            "evidence_ref": f"refund_check:{chk.case_id}",
                            "basis": "환불 확인 응답의 누적 수령액",
                            "confirmed": True,
                        }
                    )

    # 2) 증빙 확인된 차용 상환 (빌려준 경우)
    try:
        from app.loans import service as loan_service
        from app.schemas import LoanRole, RepaymentStatus

        for loan in loan_service.list_loans(store):
            if loan.role is not LoanRole.LENDER:
                continue
            for r in loan.repayments:
                if r.status is not RepaymentStatus.CONFIRMED:
                    continue
                if not _in_month(r.on, start, end):
                    continue
                key = f"loan:{loan.loan_id}:{r.repayment_id}"
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    {
                        "kind": "loan_repayment",
                        "loan_id": loan.loan_id,
                        "date": r.on.isoformat(),
                        "amount": int(r.amount),
                        "evidence_ref": r.evidence_ref or r.repayment_id,
                        "basis": "증빙이 확인된 상환 기록",
                        "confirmed": True,
                    }
                )
    except Exception:  # noqa: BLE001 — 차용 기록이 없거나 형식이 달라도 리포트는 돈다
        pass

    entries.sort(key=lambda e: (e["date"], e.get("case_id") or e.get("loan_id") or ""))
    return entries, sum(e["amount"] for e in entries)


def collect_expected(store) -> tuple[list[dict[str, Any]], int]:
    """예상 회수액 — 아직 받지 못한, 확인된 기준 금액. 실제 성과가 아니다."""
    entries: list[dict[str, Any]] = []
    for chk in rc.list_checks(store):
        if chk.status is RefundCheckStatus.RECEIVED or chk.status is RefundCheckStatus.SUPERSEDED:
            continue
        settlement = replies_mod.get_settlement(store, chk.case_id)
        if settlement is not None:
            target = settlement.get("target_amount")
            if target is None:
                target = chk.expected_refund_amount
            basis = (
                "상대방 답변을 사용자가 확인해 반영한 기준 금액"
                if settlement.get("final_settlement")
                else "상대방 일부 지급 약속(원래 예상 금액 유지)"
            )
            source = "reply_settlement"
        else:
            target = chk.expected_refund_amount
            basis = "계약 기준 예상 환불액"
            source = "refund_check"
        if target is None:
            continue
        received = int(chk.received_amount or 0)
        remaining = max(target - received, 0)
        if remaining <= 0:
            continue
        entries.append(
            {
                "kind": "refund_expected",
                "case_id": chk.case_id,
                "pass_id": chk.pass_id,
                "amount": remaining,
                "target_amount": target,
                "received_so_far": received,
                "expected_refund_on": chk.expected_refund_on.isoformat(),
                "status": chk.status.value,
                "source": source,
                "basis": basis,
                "evidence_ref": f"refund_check:{chk.case_id}",
                "confirmed": False,
                "note": "아직 받지 못한 예상 금액이라 실제 수령액에 넣지 않아요",
            }
        )
    # 빌려준 경우의 확인된 잔액
    try:
        from app.loans import service as loan_service
        from app.schemas import LoanRole

        for loan in loan_service.list_loans(store):
            if loan.role is not LoanRole.LENDER:
                continue
            bal = loan_service.balance(loan)
            if bal and bal > 0:
                entries.append(
                    {
                        "kind": "loan_expected",
                        "loan_id": loan.loan_id,
                        "amount": int(bal),
                        "due_on": loan.due_on.isoformat() if loan.due_on else None,
                        "source": "loan_balance",
                        "basis": "증빙 확인된 상환만 뺀 원금 잔액",
                        "evidence_ref": f"loan:{loan.loan_id}",
                        "confirmed": False,
                        "note": "아직 돌려받지 못한 잔액이라 실제 수령액에 넣지 않아요",
                    }
                )
    except Exception:  # noqa: BLE001
        pass
    return entries, sum(e["amount"] for e in entries)


def collect_prevented(
    store, start: date, end: date, as_of: date
) -> tuple[list[dict[str, Any]], int]:
    """잠재적 예방 금액 — 만료 위험 이용권에서 알림·조치로 지킨 것으로 '추정'되는 금액."""
    from app.p0b import prevention

    entries: list[dict[str, Any]] = []
    for p in store.list_passes():
        if p.contract.expires_on is None or p.contract.expires_on < start:
            continue
        logs = prevention.usage_logs(store, p.pass_id)
        pace = prevention.predict_pace(p, logs, as_of)
        if pace.get("status") != "likely_unused":
            continue
        # 예방 관리에서 실제로 위험 알림을 낸 이용권만 (알림 없이 추정하지 않는다)
        warned = any(
            (body.get("meta") or {}).get("source") == "prevention_plan"
            and (body.get("target") or {}).get("pass_id") == p.pass_id
            for _id, _v, body in store.list_docs("notification")
        )
        if not warned:
            continue
        value = pace.get("projected_unused_value") or 0
        if value <= 0:
            continue
        entries.append(
            {
                "kind": "expiry_risk_prevented",
                "pass_id": p.pass_id,
                "amount": int(value),
                "expires_on": p.contract.expires_on.isoformat(),
                "projected_unused_sessions": pace.get("projected_unused_sessions"),
                "source": "prevention.predict_pace",
                "basis": pace.get("basis"),
                "confirmed": False,
                "note": (
                    "확정된 성과가 아니라 '안 날아갔으면 하는' 추정 금액이에요. "
                    "실제·예상에 더하지 않아요"
                ),
            }
        )
    return entries, sum(e["amount"] for e in entries)


def build_report(
    store,
    *,
    month: str | None = None,
    as_of: date | None = None,
    generated_at: datetime | None = None,
    save: bool = True,
) -> dict[str, Any]:
    month, start, end = parse_month(month, as_of=as_of)
    as_of_d = as_date(as_of) or (now_kst().date() if month == now_kst().strftime("%Y-%m") else end)
    actual_items, actual_total = collect_actual(store, start, end)
    expected_items, expected_total = collect_expected(store)
    prevented_items, prevented_total = collect_prevented(store, start, end, as_of_d)
    gen = generated_at or now_kst()
    report = {
        "month": month,
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "as_of": as_of_d.isoformat(),
        "generated_at": gen.isoformat(),
        "totals": {
            "expected": expected_total,
            "actual": actual_total,
            "prevented_potential": prevented_total,
        },
        "expected": {
            "label": "예상 회수액",
            "description": "아직 받지 못한, 확인된 기준 금액 (실제 성과 아님)",
            "total": expected_total,
            "count": len(expected_items),
            "items": expected_items,
            "confirmed": False,
        },
        "actual": {
            "label": "실제 수령액",
            "description": "사용자가 확인한 입금만 (증빙·확인된 기록)",
            "total": actual_total,
            "count": len(actual_items),
            "items": actual_items,
            "confirmed": True,
        },
        "prevented": {
            "label": "잠재적 예방 금액",
            "description": "만료 위험 알림·조치로 지킨 것으로 추정되는 금액 (확정 아님, 합산 금지)",
            "total": prevented_total,
            "count": len(prevented_items),
            "items": prevented_items,
            "confirmed": False,
        },
        "separation_note": (
            "세 금액은 서로 다른 돈이라 합치지 않아요. 실제 수령액에는 확인된 입금만 들어가요"
        ),
        "basis": {
            "month": month,
            "as_of": as_of_d.isoformat(),
            "sources": [
                "refund_check 문서의 응답 이력",
                "증빙 확인된 차용 상환",
                "prevention.predict_pace 실측 이용 기록",
            ],
        },
    }
    if save:
        with store.lock:
            store.put_doc(MONTHLY_REPORT, month, report)
    return report


def list_reports(store) -> list[dict[str, Any]]:
    rows = []
    for doc_id, _v, body in store.list_docs(MONTHLY_REPORT):
        rows.append(
            {
                "month": doc_id,
                "totals": body.get("totals"),
                "generated_at": body.get("generated_at"),
                "as_of": body.get("as_of"),
            }
        )
    return sorted(rows, key=lambda r: r["month"], reverse=True)


def get_report(store, month: str, *, as_of: date | None = None) -> dict[str, Any]:
    month, _s, _e = parse_month(month)
    hit = store.get_doc(MONTHLY_REPORT, month)
    if hit is None:
        raise ReportError(404, "report_not_found", f"{month} 리포트가 아직 없어요")
    return dict(hit[1])


def report_pdf(store, month: str, *, as_of: date | None = None) -> tuple[bytes, dict[str, Any]]:
    from app.reports.monthly_pdf import render_monthly_pdf

    month, _s, _e = parse_month(month)
    hit = store.get_doc(MONTHLY_REPORT, month)
    report = dict(hit[1]) if hit is not None else build_report(store, month=month, as_of=as_of)
    return render_monthly_pdf(report), report


__all__ = [
    "MONTHLY_REPORT",
    "ReportError",
    "build_report",
    "collect_actual",
    "collect_expected",
    "collect_prevented",
    "get_report",
    "list_reports",
    "parse_month",
    "report_pdf",
]

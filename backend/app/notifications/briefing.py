"""주간 브리핑 (Wave 3 / 09) — 이번 주 기한 · 환불 진행 · 해결 건수 요약.

- `GET /api/briefings/weekly` 와 스케줄러 tick이 같은 순수 함수 `weekly_briefing`을 쓴다
- 주 기준은 월요일 00:00 ~ 일요일 23:59 (KST, as_of가 속한 주)
- 스케줄러는 `weekly_briefing` 문서(docs kind=`weekly_briefing`, doc_id=월요일 날짜)를
  주마다 한 번 저장한다 (tick 멱등성 유지)
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.approval.store import KST, now
from app.loans import service as loans
from app.notifications import store as nstore
from app.passes.refund_check import list_checks
from app.schemas import (
    LoanStatus,
    PaymentMethod,
    RefundCheckStatus,
    ResolutionKind,
)

WEEKLY_BRIEFING = "weekly_briefing"


def week_bounds(day: date) -> tuple[date, date]:
    """day가 속한 주의 월요일·일요일."""
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def _in_week(d: date | None, start: date, end: date) -> bool:
    return d is not None and start <= d <= end


def _biz(p) -> str:
    return f"{p.business.name} {p.business.branch or ''}".strip()


def weekly_briefing(
    store,
    *,
    as_of: datetime | None = None,
    now_fn: Callable[[], datetime] = now,
) -> dict:
    as_of = as_of or now_fn()
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    today = as_of.astimezone(KST).date()
    start, end = week_bounds(today)

    deadlines: list[dict] = []
    resolved_items: list[dict] = []

    for p in sorted(store.list_passes(), key=lambda x: x.pass_id):
        # 1) 이용권 유효기간이 이번 주
        if (
            p.contract.expires_on is not None
            and _in_week(p.contract.expires_on, start, end)
            and not p.is_settled()
        ):
            used, total = p.usage.used_sessions, p.contract.total_sessions
            if used is None or total is None or used < total:
                deadlines.append(
                    {
                        "type": "pass_expiry",
                        "code": "N10" if p.contract.expires_on == today else "N09",
                        "pass_id": p.pass_id,
                        "business": _biz(p),
                        "title": f"{_biz(p)} 이용 기한",
                        "date": p.contract.expires_on.isoformat(),
                    }
                )
        # 2) 카드 할부 다음 청구일이 이번 주
        inst = p.payment.installment
        if (
            p.payment.method is PaymentMethod.CARD_INSTALLMENT
            and inst is not None
            and inst.next_billing_on is not None
            and _in_week(inst.next_billing_on, start, end)
            and not p.is_settled()
            and inst.paid_count < inst.months
        ):
            deadlines.append(
                {
                    "type": "installment",
                    "code": "N19",
                    "pass_id": p.pass_id,
                    "business": _biz(p),
                    "title": f"{_biz(p)} 할부 {inst.paid_count + 1}회차 청구",
                    "date": inst.next_billing_on.isoformat(),
                    "remaining_count": inst.months - inst.paid_count,
                }
            )
        # 3) 이번 주 해결 기록 (환불·상환 등)
        for r in p.resolutions:
            recorded = r.recorded_at.astimezone(KST).date()
            if start <= recorded <= end:
                resolved_items.append(
                    {
                        "kind": r.kind.value,
                        "pass_id": p.pass_id,
                        "business": _biz(p),
                        "route": r.route.value,
                        "settles_all": r.settles_all,
                        "recorded_at": r.recorded_at.isoformat(),
                        "note": r.note,
                    }
                )

    # 환불 진행 상황
    checks = [c for c in list_checks(store) if c.status is not RefundCheckStatus.SUPERSEDED]
    counts = {s.value: 0 for s in RefundCheckStatus}
    refund_items: list[dict] = []
    for c in checks:
        counts[c.status.value] += 1
        p = store.get_pass(c.pass_id)
        if p is None:
            continue
        if c.status is not RefundCheckStatus.RECEIVED and _in_week(
            c.expected_refund_on, start, end
        ):
            deadlines.append(
                {
                    "type": "refund_expected",
                    "code": "N28",
                    "pass_id": c.pass_id,
                    "case_id": c.case_id,
                    "business": _biz(p),
                    "title": f"{_biz(p)} 환불 예정일",
                    "date": c.expected_refund_on.isoformat(),
                    "status": c.status.value,
                }
            )
        refund_items.append(
            {
                "case_id": c.case_id,
                "pass_id": c.pass_id,
                "business": _biz(p),
                "expected_refund_on": c.expected_refund_on.isoformat(),
                "status": c.status.value,
                "expected_refund_amount": c.expected_refund_amount,
                "received_amount": c.received_amount,
                "remaining_amount": c.remaining_amount,
                "snooze_until": c.snooze_until.isoformat() if c.snooze_until else None,
                "overdue": (
                    c.status in (RefundCheckStatus.WAITING, RefundCheckStatus.LATER)
                    and c.expected_refund_on < today
                ),
            }
        )

    # 차용 상환일이 이번 주
    for loan in sorted(loans.list_loans(store), key=lambda x: x.loan_id):
        if loan.status is LoanStatus.ACTIVE and _in_week(loan.due_on, start, end):
            deadlines.append(
                {
                    "type": "loan_due",
                    "code": "N37" if loan.due_on == today else "N36",
                    "loan_id": loan.loan_id,
                    "title": f"{loan.counterparty_ref} 상환 예정일",
                    "date": loan.due_on.isoformat(),
                    "remaining_amount": max(
                        (loan.principal or 0) - loan.confirmed_principal_paid(), 0
                    ),
                }
            )

    deadlines.sort(key=lambda d: (d["date"], d["type"], d.get("pass_id") or d.get("loan_id")))
    # 이용권 해결 기록 + H9 '받았어요' 응답(해결 기록이 이미 있으므로 중복 제외)
    resolved_kinds = {ResolutionKind.REFUND_RECEIVED.value, "partial_refund"}
    resolved_count = len(resolved_items)
    in_progress = sum(
        counts[s.value]
        for s in (RefundCheckStatus.WAITING, RefundCheckStatus.PARTIAL, RefundCheckStatus.LATER)
    )
    delivered = [
        rec
        for rec in nstore.delivery_records(store)
        if start.isoformat() <= rec.get("day", "") <= end.isoformat()
    ]
    risk_delivered = sum(1 for r in delivered if r.get("classification") == "risk")
    summary = (
        f"{start.isoformat()}~{end.isoformat()} · 기한 {len(deadlines)}건 · "
        f"환불 진행 {in_progress}건 · 해결 {resolved_count}건"
    )
    return {
        "week_start": start.isoformat(),
        "week_end": end.isoformat(),
        "as_of": as_of.isoformat(),
        "generated_at": now_fn().isoformat(),
        "summary": summary,
        "counts": {
            "deadlines": len(deadlines),
            "refunds_in_progress": in_progress,
            "refunds_waiting": counts[RefundCheckStatus.WAITING.value],
            "refunds_received": counts[RefundCheckStatus.RECEIVED.value],
            "refunds_partial": counts[RefundCheckStatus.PARTIAL.value],
            "refunds_not_received": counts[RefundCheckStatus.NOT_RECEIVED.value],
            "refunds_later": counts[RefundCheckStatus.LATER.value],
            "resolved": resolved_count,
            "notifications_delivered": len(delivered),
        },
        "deadlines": deadlines,
        "refunds": {"counts": counts, "items": sorted(refund_items, key=lambda x: x["case_id"])},
        "resolved": {"count": resolved_count, "items": resolved_items},
        "notifications": {
            "delivered": len(delivered),
            "risk": risk_delivered,
            "general": len(delivered) - risk_delivered,
        },
        "resolved_kinds": sorted(resolved_kinds),
    }


def save_weekly_briefing(
    store,
    *,
    as_of: datetime | None = None,
    now_fn: Callable[[], datetime] = now,
) -> tuple[dict, bool]:
    """이번 주 브리핑을 docs kind `weekly_briefing`에 저장한다 (주당 한 번)."""
    briefing = weekly_briefing(store, as_of=as_of, now_fn=now_fn)
    week_start = briefing["week_start"]
    with store.lock:
        existing = store.get_doc(WEEKLY_BRIEFING, week_start)
        if existing is not None:
            return existing[1], False
        store.put_doc(WEEKLY_BRIEFING, week_start, briefing, expected_version=0)
    return briefing, True

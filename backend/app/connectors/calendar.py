"""Calendar → 기한 읽기 (Wave 4 / 08).

- Google Calendar의 향후 일정(events)을 읽는다
- 서버가 이미 아는 기한(이용권 만료일, 차용 상환일)도 같은 모양(deadlines)으로 합쳐 보여 준다
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.loans import service as loans


def _google_event(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(item.get("event_id") or ""),
        "title": str(item.get("title") or "(제목 없음)"),
        "start": str(item.get("start") or ""),
        "end": str(item.get("end") or "") or None,
        "all_day": bool(item.get("all_day")),
        "source": "google_calendar",
        "kind": "event",
        "description": item.get("description"),
        "location": item.get("location"),
        "pass_id": None,
        "loan_id": None,
    }


def _deadlines(store, start_day, end_day) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in store.list_passes():
        expires = p.contract.expires_on
        if expires is not None and start_day <= expires <= end_day:
            where = " ".join(x for x in (p.business.name, p.business.branch) if x)
            out.append(
                {
                    "event_id": f"pass-expiry-{p.pass_id}",
                    "title": f"{where} {p.contract.product_name} 만료",
                    "start": expires.isoformat(),
                    "end": None,
                    "all_day": True,
                    "source": "pass",
                    "kind": "pass_expiry",
                    "description": "이용권 유효기간 마지막 날",
                    "location": None,
                    "pass_id": p.pass_id,
                    "loan_id": None,
                }
            )
    for loan in loans.list_loans(store):
        if loan.due_on is None or str(loan.status.value) != "active":
            continue
        if start_day <= loan.due_on <= end_day:
            balance = loans.balance(loan)
            out.append(
                {
                    "event_id": f"loan-due-{loan.loan_id}",
                    "title": "상환 기한",
                    "start": loan.due_on.isoformat(),
                    "end": None,
                    "all_day": True,
                    "source": "loan",
                    "kind": "loan_due",
                    "description": f"잔액 {balance:,}원" if balance is not None else None,
                    "location": None,
                    "pass_id": None,
                    "loan_id": loan.loan_id,
                }
            )
    out.sort(key=lambda e: (e["start"], e["event_id"]))
    return out


def upcoming(
    store,
    provider,
    access_token: str,
    *,
    days: int = 14,
    include_internal: bool = True,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """향후 days일의 캘린더 일정 + 이용권·차용 기한."""
    moment = now_dt or kst_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=KST)
    time_max = moment + timedelta(days=days)
    raw = provider.list_calendar_events(
        access_token,
        time_min=moment.astimezone(UTC).isoformat(),
        time_max=time_max.astimezone(UTC).isoformat(),
    )
    events = [_google_event(item) for item in raw]
    deadlines = _deadlines(store, moment.date(), time_max.date()) if include_internal else []
    return {
        "provider": getattr(provider, "name", "unknown"),
        "time_min": moment,
        "time_max": time_max,
        "events": events,
        "deadlines": deadlines,
        "count": len(events) + len(deadlines),
    }

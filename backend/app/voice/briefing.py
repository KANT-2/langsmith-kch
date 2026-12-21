"""오늘·이번 주 브리핑 대본 (Wave 4 / 07).

모델 없이 결정적으로 만든다: 알림함(사건·차용 파생 + 저장 알림), 이용권 만료, 차용 상환일,
대기 중 요청서를 모아 말로 읽기 좋은 짧은 문장으로 잇는다. 숫자·날짜는 화면이 아니라
음성으로 읽히므로 문장 안에 자연스럽게 넣는다.
"""

from datetime import datetime, timedelta
from typing import Any

from app.approval.store import now as kst_now
from app.loans import service as loans
from app.passes import registration as reg
from app.personal import service as personal


def _display_name(store) -> str | None:
    name = personal.get_profile(store).get("display_name")
    return name if isinstance(name, str) and name.strip() else None


def _notifications(store) -> list[dict]:
    from app.api.notifications import _all as all_notifications

    return all_notifications(store)


def _date_label(days_left: int) -> str:
    if days_left <= 0:
        return "오늘"
    return f"{days_left}일 뒤"


def _collect(store, scope: str, focus: str, now_dt: datetime) -> dict[str, Any]:
    today = now_dt.date()
    horizon = 0 if scope == "today" else 7
    window_start = now_dt - timedelta(days=7)

    notifications = _notifications(store)
    if scope == "today":
        picked = [it for it in notifications if not it.get("read")]
    else:
        picked = []
        for it in notifications:
            try:
                created = datetime.fromisoformat(str(it.get("created_at")))
            except ValueError:
                picked.append(it)
                continue
            if created >= window_start or not it.get("read"):
                picked.append(it)

    expiring: list[dict] = []
    passes_summary: list[dict] = []
    pending_requests = 0
    for p in store.list_passes():
        remaining = reg.remaining_sessions(p)
        row = {
            "pass_id": p.pass_id,
            "business": p.business.name,
            "branch": p.business.branch,
            "product_name": p.contract.product_name,
            "remaining_sessions": remaining,
            "expires_on": p.contract.expires_on.isoformat() if p.contract.expires_on else None,
        }
        passes_summary.append(row)
        if p.contract.expires_on is not None:
            days_left = (p.contract.expires_on - today).days
            if 0 <= days_left <= horizon:
                expiring.append({**row, "days_left": days_left})
        pending_requests += len(store.pending_drafts_for_pass(p.pass_id))

    due_loans: list[dict] = []
    for loan in loans.list_loans(store):
        if loan.due_on is None or str(loan.status.value) != "active":
            continue
        days_left = (loan.due_on - today).days
        if -1 <= days_left <= horizon:
            due_loans.append(
                {
                    "loan_id": loan.loan_id,
                    "due_on": loan.due_on.isoformat(),
                    "days_left": days_left,
                    "balance": loans.balance(loan),
                }
            )

    return {
        "scope": scope,
        "focus": focus,
        "notifications": picked,
        "expiring": expiring,
        "passes": passes_summary,
        "pending_requests": pending_requests,
        "due_loans": due_loans,
    }


def _script(data: dict[str, Any], name: str | None, privacy: str = "full") -> str:
    """privacy="summary"면 이름·금액·알림 본문·가게 이름을 빼고 건수와 날짜만 말한다 (공용 공간)."""
    summary = privacy == "summary"
    scope = data["scope"]
    parts: list[str] = []
    greeting = f"{name}님, " if name and not summary else ""
    if scope == "today":
        parts.append(f"{greeting}오늘 브리핑이에요.")
    else:
        parts.append(f"{greeting}이번 주 브리핑이에요.")

    notes = data["notifications"]
    if data["focus"] == "notifications":
        parts.append(f"챙길 알림이 {len(notes)}건 있어요." if notes else "새로 챙길 알림은 없어요.")
    else:
        if notes:
            parts.append(f"챙길 알림이 {len(notes)}건 있어요.")
            for it in [] if summary else notes[:3]:
                title = str(it.get("title") or "").strip()
                body = str(it.get("body") or "").strip()
                if body and body != title:
                    parts.append(f"{title}. {body[:60]}")
                else:
                    parts.append(title)
        else:
            parts.append("새로 챙길 알림은 없어요.")

        if data["focus"] != "notifications":
            if data["expiring"]:
                for row in data["expiring"][:3]:
                    when = _date_label(row["days_left"])
                    where = " ".join(x for x in (row["business"], row["branch"]) if x)
                    left = (
                        f", {row['remaining_sessions']}회 남았어요"
                        if row["remaining_sessions"] is not None
                        else ""
                    )
                    if summary:
                        parts.append(f"이용권 하나의 만료일이 {when}예요.")
                    else:
                        parts.append(
                            f"{where} {row['product_name']} 이용권 만료일이 {when}예요{left}."
                        )
            elif data["passes"]:
                parts.append(f"등록된 이용권은 {len(data['passes'])}개예요.")
            else:
                parts.append("등록된 이용권은 없어요.")

            if data["pending_requests"]:
                parts.append(f"확인을 기다리는 요청서가 {data['pending_requests']}건 있어요.")

            for loan in data["due_loans"][:3]:
                when = _date_label(loan["days_left"])
                if loan["balance"] is not None and not summary:
                    parts.append(f"갚을 돈이 {loan['balance']:,}원, 기한은 {when}이에요.")
                else:
                    parts.append(f"갚을 돈 기한이 {when}이에요.")

    parts.append("오늘도 편안한 하루 보내세요.")
    return " ".join(parts)


def build_briefing(
    store,
    scope: str = "today",
    focus: str = "full",
    *,
    now_dt: datetime | None = None,
    privacy: str = "full",
) -> dict[str, Any]:
    """브리핑 대본과 항목 목록. scope=today|week, focus=full|notifications."""
    moment = now_dt or kst_now()
    data = _collect(store, scope, focus, moment)
    name = _display_name(store)
    script = _script(data, name, privacy)
    items: list[dict[str, str]] = []
    for it in data["notifications"]:
        items.append(
            {
                "kind": "notification",
                "title": str(it.get("title") or ""),
                "detail": str(it.get("body") or ""),
                "when": str(it.get("created_at") or ""),
            }
        )
    for row in data["expiring"]:
        items.append(
            {
                "kind": "pass_expiry",
                "title": f"{row['business']} {row['branch'] or ''} {row['product_name']}".strip(),
                "detail": f"만료일 {row['expires_on']}",
                "when": row["expires_on"],
            }
        )
    for loan in data["due_loans"]:
        items.append(
            {
                "kind": "loan_due",
                "title": "상환 기한",
                "detail": f"기한 {loan['due_on']}",
                "when": loan["due_on"],
            }
        )
    return {
        "script": script,
        "item_count": len(items),
        "items": items,
        "scope": scope,
        "focus": focus,
    }

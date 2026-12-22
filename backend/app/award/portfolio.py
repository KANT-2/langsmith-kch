"""P0-04 여러 이용권 통합 최적화.

- 새 판단 엔진을 만들지 않는다: `tasks.insights.cross_priorities`(N05 우선순위)와
  `p0b.prevention.predict_pace`(이용 속도), `award.contract_terms`·`award.deadlines`를 그대로 쓴다.
- Calendar는 실제 Google Calendar 연결과 시험용 대역(stub)·미연결을 구분한다. 일정 쓰기는 하지 않고
  필요하면 `.ics` 초안만 만든다(written_to_calendar=false).
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.award import contract_terms
from app.award import deadlines as deadline_mod
from app.p0b import prevention
from app.p0b.goal_tools import build_ics


def _d_label(days_left: int) -> str:
    if days_left == 0:
        return "D-0"
    if days_left > 0:
        return f"D-{days_left}"
    return f"{abs(days_left)}일 지남"


def _pass_amount(p) -> int | None:
    from app.verify.money import summarize

    return summarize(p).unused_value


def _topics_found(store, p) -> dict[str, bool]:
    clauses = deadline_mod._clause_rows(store, p)
    topics = contract_terms.extract_topics(
        [
            {
                "clause_id": c.get("clause_id"),
                "title": c.get("title") or "",
                "text": c.get("text") or "",
                "page": c.get("page"),
                "page_known": c.get("page_known"),
            }
            for c in clauses
        ]
    )
    return {t: bool(rows) for t, rows in topics.items()}


def _alternatives(store, p, as_of: date) -> list[dict[str, Any]]:
    found = _topics_found(store, p)
    unused = _pass_amount(p)
    rows: list[dict[str, Any]] = []
    for topic, label, note in (
        ("pause", "휴회·연기", "휴회·연기로 만료를 미룰 수 있는지 계약서 조항을 확인했어요"),
        ("extension", "기간 연장", "연장 조건이 계약서에 있는지 확인했어요"),
        ("refund", "환불", "남은 이용권을 환불받을 수 있는지 계약서 조항을 확인했어요"),
    ):
        has = found.get(topic, False)
        row: dict[str, Any] = {
            "kind": topic,
            "label": label,
            "contract_clause_found": has,
            "suggested": has,
            "note": note
            if has
            else f"계약서에서 {label} 조항을 찾지 못했어요 — 사업자에게 확인이 필요해요",
        }
        if topic == "refund" and has:
            row["estimated_value"] = unused
            row["estimate_note"] = (
                "단순 환산 금액이에요 — 실제 환불액은 사업자·분쟁 기준에 따라 달라요"
            )
        rows.append(row)
    return rows


def _calendar_conflicts(
    events: list[dict[str, Any]] | None, p, source: str
) -> list[dict[str, Any]]:
    """실제 Google Calendar 일정이 있을 때만 만료일·마감일 당일 일정을 대조한다."""
    if source != "google_calendar" or not events or p.contract.expires_on is None:
        return []
    day = p.contract.expires_on.isoformat()
    out: list[dict[str, Any]] = []
    for ev in events:
        start = str(ev.get("start") or "")[:10]
        if start == day:
            out.append(
                {
                    "type": "expiry_day_event",
                    "pass_id": p.pass_id,
                    "date": day,
                    "event_id": ev.get("event_id"),
                    "title": ev.get("title"),
                    "message": f"만료일({day})에 캘린더 일정이 있어요"
                    " — 그날 이용권을 쓰기 어려울 수 있어요",
                }
            )
    return out


def optimize(
    store,
    *,
    as_of: date | None = None,
    now_dt: datetime | None = None,
    calendar_source: str = "not_connected",
    calendar_events: list[dict[str, Any]] | None = None,
    calendar_note: str | None = None,
) -> dict[str, Any]:
    """여러 이용권을 한 화면에서 비교한다. 저장·외부 쓰기 없음(읽기 전용)."""
    from app.tasks import lifecycle as lc
    from app.tasks.insights import cross_priorities
    from app.verify.money import summarize

    moment = now_dt or kst_now()
    today = as_of or moment.astimezone(KST).date()
    passes = sorted(store.list_passes(), key=lambda x: x.pass_id)

    priorities = cross_priorities(store, today)
    goal_pass = {g["goal_id"]: g.get("pass_id") for g in lc.list_goals(store)}
    case_pass = {c.case_id: c.pass_id for c in store.list_cases()}
    pass_rank: dict[str, dict[str, Any]] = {}
    for item in priorities:
        pid = (
            goal_pass.get(item["id"])
            if item["kind"] == "pass_goal"
            else case_pass.get(item["id"])
            if item["kind"] == "case"
            else None
        )
        if pid and pid not in pass_rank:
            pass_rank[pid] = {
                "rank": item["rank"],
                "kind": item["kind"],
                "why": item.get("why", []),
            }

    rows: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for p in passes:
        money = summarize(p)
        logs = prevention.usage_logs(store, p.pass_id)
        pace = prevention.predict_pace(p, logs, today)
        total, used = p.contract.total_sessions, p.usage.used_sessions
        remaining = max(total - used, 0) if total is not None and used is not None else None
        exp = p.contract.expires_on
        days_left = (exp - today).days if exp is not None else None
        pr = pass_rank.get(p.pass_id)

        pass_conflicts: list[dict[str, Any]] = []
        if remaining and remaining > 0:
            if pace.get("status") == "likely_unused":
                pass_conflicts.append(
                    {
                        "type": "pace_shortfall",
                        "pass_id": p.pass_id,
                        "message": (
                            f"이 속도면 만료까지 {pace.get('projected_unused_sessions')}회가 남아 "
                            "소진하지 못할 수 있어요 "
                            f"(약 {pace.get('projected_unused_value') or 0:,}원어치)"
                        ),
                        "projected_unused_sessions": pace.get("projected_unused_sessions"),
                        "projected_unused_value": pace.get("projected_unused_value"),
                    }
                )
            if pace.get("status") == "expired" or (days_left is not None and days_left < 0):
                pass_conflicts.append(
                    {
                        "type": "expired_with_remaining",
                        "pass_id": p.pass_id,
                        "message": f"유효기간이 지났는데 남은 횟수가 {remaining}회 있어요",
                    }
                )
        pass_conflicts.extend(_calendar_conflicts(calendar_events, p, calendar_source))

        why: list[str] = []
        if pr:
            why.extend(pr.get("why") or [])
        if days_left is not None:
            why.append(f"만료 {_d_label(days_left)}")
        if remaining is not None:
            why.append(f"남은 {remaining}회")
        if pace.get("message") and pace.get("status") in ("likely_unused", "likely_exhaust"):
            why.append(pace["message"])
        rows.append(
            {
                "pass_id": p.pass_id,
                "business": {"name": p.business.name, "branch": p.business.branch},
                "product_name": p.contract.product_name,
                "price": p.contract.price,
                "total_sessions": total,
                "used_sessions": used,
                "remaining_sessions": remaining,
                "expires_on": exp.isoformat() if exp else None,
                "days_left": days_left,
                "unused_value": money.unused_value,
                "remaining_installment_principal": money.remaining_installment_principal,
                "next_billing_on": money.next_billing_on.isoformat()
                if money.next_billing_on
                else None,
                "usage_pace": pace,
                "confirmed_goal": _confirmed_goal(store, p.pass_id),
                "priority": pr,
                "why": why,
                "conflicts": pass_conflicts,
                "alternatives": _alternatives(store, p, today),
                "expiry_urgency": _urgency(days_left, remaining),
            }
        )
        conflicts.extend(pass_conflicts)

    # 만료일이 7일 안에 몰린 이용권끼리 충돌 표시
    dated = [r for r in rows if r["expires_on"] and (r["remaining_sessions"] or 0) > 0]
    for i, a in enumerate(dated):
        for b in dated[i + 1 :]:
            gap = abs(
                (date.fromisoformat(a["expires_on"]) - date.fromisoformat(b["expires_on"])).days
            )
            if gap <= 7:
                item = {
                    "type": "expiry_collision",
                    "pass_ids": [a["pass_id"], b["pass_id"]],
                    "dates": [a["expires_on"], b["expires_on"]],
                    "message": (
                        f"두 이용권 만료일이 {gap}일 차이로 겹쳐요"
                        " — 같은 주에 몰아서 소진하기 어려울 수 있어요"
                    ),
                }
                conflicts.append(item)
                a["conflicts"].append(item)
                b["conflicts"].append(item)

    def key(r):
        pr = r.get("priority")
        rank = pr["rank"] if pr else 10_000
        exp = r["expires_on"] or "9999-12-31"
        return (rank, exp, -(r["unused_value"] or 0), r["pass_id"])

    rows.sort(key=key)
    for i, r in enumerate(rows, 1):
        r["recommended_order"] = i
        if i == 1 and r["remaining_sessions"]:
            r["first_to_watch"] = True
        else:
            r["first_to_watch"] = False

    ics = _ics_drafts(rows, moment)
    return {
        "as_of": today.isoformat(),
        "pass_count": len(rows),
        "priority_engine": "tasks.insights.cross_priorities",
        "reused_priorities": priorities[:10],
        "passes": rows,
        "conflicts": conflicts,
        "calendar": {
            "source": calendar_source,
            "real_google_calendar": calendar_source == "google_calendar",
            "stub_is_not_real": calendar_source == "stub_not_real",
            "events_checked": len(calendar_events or [])
            if calendar_source == "google_calendar"
            else 0,
            "note": calendar_note
            or (
                "Google Calendar 실제 연결로 일정 충돌을 확인했어요"
                if calendar_source == "google_calendar"
                else "Google Calendar가 연결되지 않아 일정 충돌은 확인하지 못했어요"
                " — ICS 초안을 직접 저장해 확인해 주세요"
                if calendar_source == "not_connected"
                else "시험용 대역 일정은 실제 일정이 아니어서 충돌 판단에 쓰지 않았어요"
            ),
        },
        "ics_drafts": ics,
        "calendar_write": False,
        "note": (
            "우선순위는 기존 N05 우선순위 엔진 결과를 그대로 쓰고,"
            " 이용 속도는 실측 사용 기록이 있을 때만 계산해요. "
            "ICS는 초안이며 캘린더에 자동으로 넣지 않아요."
        ),
    }


def _confirmed_goal(store, pass_id: str) -> dict[str, Any] | None:
    from app.personal import service as personal

    pref = personal.get_pass_preference(store, pass_id)
    if pref.get("confirmed_at") and pref.get("goal"):
        return {"goal": pref["goal"], "confirmed_at": pref["confirmed_at"]}
    return None


def _urgency(days_left: int | None, remaining: int | None) -> str:
    if days_left is None:
        return "unknown"
    if days_left < 0:
        return "expired"
    if remaining == 0:
        return "all_used"
    if days_left <= 7:
        return "urgent"
    if days_left <= 30:
        return "soon"
    return "later"


def _ics_drafts(rows: list[dict[str, Any]], moment: datetime) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        candidates: list[tuple[str, date, str]] = []
        if r["expires_on"] and (r["remaining_sessions"] or 0) > 0:
            candidates.append(("pass_expiry", date.fromisoformat(r["expires_on"]), "이용권 만료일"))
        for c in r["conflicts"]:
            if c.get("type") in ("pace_shortfall",) and r["expires_on"]:
                due = date.fromisoformat(r["expires_on"]) - timedelta(days=7)
                if due >= moment.astimezone(KST).date():
                    candidates.append(
                        ("pace_check", due, "남은 이용권 소진 계획 점검 (만료 7일 전)")
                    )
                break
        for kind, day, label in candidates:
            where = " ".join(x for x in (r["business"]["name"], r["business"]["branch"]) if x)
            title = f"[떼돈] {where} {label}"
            desc = (
                f"{where} {r['product_name']} · {label} ({day.isoformat()})\n"
                "이 파일은 초안이에요 — 캘린더에 자동으로 넣지 않았어요. 직접 저장해 주세요."
            )
            uid = f"portfolio-{r['pass_id']}-{kind}-{day.isoformat()}@ttedon.local"
            ics = build_ics(uid=uid, day=day, title=title, description=desc, now_dt=moment)
            out.append(
                {
                    "pass_id": r["pass_id"],
                    "kind": kind,
                    "label": label,
                    "date": day.isoformat(),
                    "title": title,
                    "uid": uid,
                    "draft_only": True,
                    "written_to_calendar": False,
                    "ics": ics,
                    "ics_sha256": hashlib.sha256(ics.encode("utf-8")).hexdigest(),
                }
            )
    return out

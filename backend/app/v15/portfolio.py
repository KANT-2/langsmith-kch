"""D. 여러 이용권 + 개인 일정 통합 관리.

기존 판단 엔진(prevention.predict_pace · contract_ops · verify.money · personal 기억)을 그대로
호출해서 이용권 여러 개를 한 화면에서 비교한다. 새 판단 에이전트는 만들지 않는다.

- 잔여 횟수·남은 기간·실측 이용 속도 통합, 만료 위험 우선순위 제안
- 확인된 생활 패턴/선호(Personal 기억 confirmed + 이용권 선호 confirmed)만 반영
- 사용자가 넘긴 Calendar 일정·가용 시간(또는 확인된 가용 슬롯)과 비교해 일정 충돌,
  만료 전 소진 불가능성(부족 슬롯)을 계산한다. 입력이 없으면 추측하지 않고 비워 둔다
- 대안(휴회·연장·양도·환불)을 조항 근거와 함께 비교한다
- 일정·조건이 바뀌면 다시 검토(detect changes)
- 추천은 거절/수정 이력(F)을 반영해 다시 노출하지 않는다
- 외부 Calendar 에 일정을 만들지 않는다 (읽기만; .ics 초안은 기존 goal_tools 경로만)
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any

from app.p0b import ocr_guard, prevention
from app.personal import service as personal
from app.v15 import contract_ops as cops
from app.v15 import feedback as fb
from app.v15.common import as_date, now_kst
from app.verify import money as money_mod

PORTFOLIO_STATE = "portfolio_state"  # doc_id = "latest"
PORTFOLIO_RUN = "portfolio_run"  # doc_id = run_id


def _weekday_slots(availability: list[dict[str, Any]] | None) -> dict[int, float]:
    """확인된 가용 시간 → {weekday(0=월): 주당 사용 가능 횟수}. 확인된 값만."""
    out: dict[int, float] = {}
    for row in availability or []:
        if not isinstance(row, dict):
            continue
        if row.get("confirmed") is False:
            continue
        wd = row.get("weekday")
        slots = row.get("slots") if row.get("slots") is not None else row.get("count")
        if wd is None or slots is None:
            continue
        try:
            out[int(wd)] = out.get(int(wd), 0) + float(slots)
        except (TypeError, ValueError):
            continue
    return out


def _busy_hours(calendar_events: list[dict[str, Any]] | None) -> list[tuple[datetime, datetime]]:
    out = []
    for ev in calendar_events or []:
        if not isinstance(ev, dict):
            continue
        try:
            start = datetime.fromisoformat(str(ev.get("start")))
            end = datetime.fromisoformat(str(ev.get("end") or ev.get("start")))
        except ValueError:
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=now_kst().tzinfo)
        if end.tzinfo is None:
            end = end.replace(tzinfo=now_kst().tzinfo)
        if end <= start:
            end = start + timedelta(hours=1)
        out.append((start, end))
    return out


def _free_slots_until(
    *,
    as_of: date,
    until: date,
    weekly: dict[int, float],
    busy: list[tuple[datetime, datetime]],
) -> dict[str, Any] | None:
    """as_of~until 사이 가용 슬롯에서 Calendar 바쁜 일정이 겹치는 날을 뺀 횟수."""
    if not weekly:
        return None
    days = (until - as_of).days + 1
    if days <= 0:
        return {"slots": 0, "weeks": 0.0, "busy_days": [], "availability_confirmed": True}
    total_per_week = sum(weekly.values())
    raw = total_per_week * (days / 7.0)
    busy_days: list[str] = []
    for start, _end in busy:
        d = start.date()
        if as_of <= d <= until:
            wd = d.weekday()
            if wd in weekly and d.isoformat() not in busy_days:
                busy_days.append(d.isoformat())
                raw -= 1.0  # 그날 한 슬롯은 개인 일정으로 못 쓴다고 본다
    return {
        "slots": max(int(raw), 0),
        "raw_slots": round(total_per_week * (days / 7.0), 1),
        "weeks": round(days / 7.0, 1),
        "busy_days": sorted(busy_days),
        "availability_confirmed": True,
    }


def _goal_for(store, pass_, *, personalization_on: bool) -> dict[str, Any]:
    """확인된 선호·현재 확인 사실에서 목표를 읽는다 (과거 선호보다 현재 사실이 먼저)."""
    if not personalization_on:
        return {"goal": None, "confirmed": False, "source": "paused"}
    resolved = fb.resolve_preferences(store, pass_)
    return {
        "goal": resolved.get("effective_goal"),
        "confirmed": resolved.get("confirmed", False),
        "source": resolved.get("source"),
        "reason": resolved.get("reason"),
    }


def _alternatives(p, analyzed: list[dict[str, Any]], money) -> list[dict[str, Any]]:
    grouped = cops.clauses_by_category(analyzed)
    has = {k: bool(v) for k, v in grouped.items()}
    refund_amt = money.unused_value
    out = [
        {
            "option": "pause",
            "label": "휴회",
            "available": "needs_confirmation" if has["pause"] else "clause_missing",
            "contract_clause_found": has["pause"],
            "basis": "계약서에 휴회·연기 조항이 있어요"
            if has["pause"]
            else "계약서에서 휴회 조항을 찾지 못했어요 (사업자 협의가 필요할 수 있어요)",
        },
        {
            "option": "extension",
            "label": "연장",
            "available": "needs_confirmation" if has["extension"] else "clause_missing",
            "contract_clause_found": has["extension"],
            "basis": "계약서에 연장 조항이 있어요"
            if has["extension"]
            else "계약서에서 연장 조항을 찾지 못했어요",
        },
        {
            "option": "transfer",
            "label": "양도",
            "available": "needs_confirmation" if has["transfer"] else "requires_business_consent",
            "contract_clause_found": has["transfer"],
            "basis": "계약서에 양도 조항이 있어요. 표준약관상 사업자 동의가 필요해요"
            if has["transfer"]
            else "계약서에 양도 조항이 없어요. 표준약관은 사업자 동의를 받아 양도할 수 있다고 해요",
        },
        {
            "option": "refund",
            "label": "환불",
            "available": "possible" if refund_amt is not None else "unknown",
            "contract_clause_found": has["refund"],
            "estimated_amount": refund_amt,
            "basis": money.basis
            if refund_amt is not None
            else "금액을 몰라 환불액을 계산하지 않았어요",
        },
    ]
    return out


def _priority(item: dict[str, Any]) -> tuple:
    """만료 위험 우선순위: 위험 높음 → 남은 날 적음 → 금액 큼."""
    sev = {"high": 0, "info": 1, "none": 2}.get(item["risk"]["severity"], 3)
    days = item["days_left"] if item["days_left"] is not None else 99999
    value = item.get("projected_unused_value") or 0
    return (sev, days, -value, item["pass_id"])


def analyze(
    store,
    *,
    as_of: date | datetime | None = None,
    calendar_events: list[dict[str, Any]] | None = None,
    availability: list[dict[str, Any]] | None = None,
    save: bool = True,
    include_settled: bool = False,
) -> dict[str, Any]:
    """여러 이용권 통합 계획 (읽기 전용 계산 + 선택 저장)."""
    as_of_d = as_date(as_of) or now_kst().date()
    weekly = _weekday_slots(availability)
    busy = _busy_hours(calendar_events)
    personalization_on = fb.personalization_active(store)

    memories = personal.active_memories(store) if personalization_on else []
    patterns = [
        {
            "memory_id": m.memory_id,
            "kind": m.kind,
            "content": m.content,
            "scope": m.scope.value,
            "pass_id": m.pass_id,
        }
        for m in memories
    ]

    items: list[dict[str, Any]] = []
    recommendations: list[dict[str, Any]] = []
    for p in store.list_passes():
        if p.is_settled() and not include_settled:
            continue
        saved = ocr_guard.get_pass_clauses(store, p)
        analyzed = cops.analyze_clauses(saved.get("clauses") or [])
        logs = prevention.usage_logs(store, p.pass_id)
        pace = prevention.predict_pace(p, logs, as_of_d)
        money = money_mod.summarize(p)
        exp = p.contract.expires_on
        days_left = (exp - as_of_d).days if exp else None
        deadline_list = cops.action_deadlines(p, analyzed, as_of_d)

        risk = {"kind": "no_estimate", "severity": "none", "detail": pace.get("message")}
        if pace.get("status") == "likely_unused":
            risk = {"kind": "expiry_unused", "severity": "high", "detail": pace.get("message")}
        elif pace.get("status") == "likely_exhaust":
            risk = {"kind": "exhaust_soon", "severity": "info", "detail": pace.get("message")}
        elif pace.get("status") == "expired":
            risk = {"kind": "expired", "severity": "high", "detail": pace.get("message")}

        remaining = (
            p.contract.total_sessions - p.usage.used_sessions
            if p.contract.total_sessions is not None and p.usage.used_sessions is not None
            else None
        )

        # 만료 전 소진 가능성: 확인된 가용 시간이 있을 때만 계산
        feasibility: dict[str, Any] = {
            "computed": False,
            "reason": "가용 시간이 확인되지 않아 계산하지 않아요",
        }
        if weekly and exp is not None and remaining is not None:
            free = _free_slots_until(as_of=as_of_d, until=exp, weekly=weekly, busy=busy)
            assert free is not None
            possible = free["slots"] >= remaining
            feasibility = {
                "computed": True,
                "remaining_sessions": remaining,
                "available_slots": free["slots"],
                "weeks_left": free["weeks"],
                "busy_days": free["busy_days"],
                "possible_to_exhaust": possible,
                "shortfall": max(remaining - free["slots"], 0),
                "basis": (
                    f"주당 {sum(weekly.values()):g}회 가용 × {free['weeks']}주 "
                    f"− 개인 일정 겹친 날 {len(free['busy_days'])}일"
                ),
            }

        # 일정 충돌: 임박 마감일이 Calendar 바쁜 날과 같은 날
        conflicts: list[dict[str, Any]] = []
        for d in deadline_list:
            if not d.get("computed") or not d.get("date"):
                continue
            for start, _end in busy:
                if start.date().isoformat() == d["date"]:
                    conflicts.append(
                        {
                            "date": d["date"],
                            "deadline": d["label"],
                            "event_title": next(
                                (
                                    e.get("title")
                                    for e in calendar_events or []
                                    if str(e.get("start", "")).startswith(d["date"])
                                ),
                                None,
                            ),
                            "detail": "마감일 당일 다른 개인 일정이 있어요",
                        }
                    )
        # 마감 지남
        overdue = [d for d in deadline_list if d.get("computed") and (d.get("days_left") or 0) < 0]

        goal = _goal_for(store, p, personalization_on=personalization_on)
        alts = _alternatives(p, analyzed, money)
        item = {
            "pass_id": p.pass_id,
            "business": {"name": p.business.name, "branch": p.business.branch},
            "business_name": f"{p.business.name} {p.business.branch or ''}".strip(),
            "product_name": p.contract.product_name,
            "price": p.contract.price,
            "total_sessions": p.contract.total_sessions,
            "used_sessions": p.usage.used_sessions,
            "remaining_sessions": remaining,
            "expires_on": exp.isoformat() if exp else None,
            "days_left": days_left,
            "pace_status": pace.get("status"),
            "pace_message": pace.get("message"),
            "usage_pace": pace,
            "projected_unused_sessions": pace.get("projected_unused_sessions"),
            "projected_unused_value": pace.get("projected_unused_value"),
            "unused_value": money.unused_value,
            "remaining_installment_principal": money.remaining_installment_principal,
            "next_billing_on": money.next_billing_on.isoformat() if money.next_billing_on else None,
            "risk": risk,
            "feasibility": feasibility,
            "deadlines": deadline_list,
            "overdue_deadlines": [d["label"] for d in overdue],
            "schedule_conflicts": conflicts,
            "confirmed_goal": goal["goal"],
            "goal_confirmed": goal["confirmed"],
            "alternatives": alts,
            "unfavorable_clauses": [c["clause_id"] for c in analyzed if c["unfavorable"]],
        }
        items.append(item)

        if risk["severity"] == "high" and remaining:
            kind = "deadline_action"
            if goal["confirmed"] and goal["goal"] == "want_to_end":
                sug = "refund"
                why = "확인된 목표가 '이용 종료 희망'이라 남은 금액 환불을 먼저 비교해요"
            elif goal["confirmed"] and goal["goal"] == "continue_using":
                usable = {
                    a["option"]
                    for a in alts
                    if a["available"] == "needs_confirmation"
                    and a["option"] in ("pause", "extension")
                }
                if "pause" in usable:
                    sug = "pause"
                elif "extension" in usable:
                    sug = "extension"
                else:
                    sug = "pause_or_extension"
                why = "확인된 목표가 '계속 이용'이라 휴회·연장을 먼저 비교해요"
            else:
                sug = "pause_or_extension"
                why = "만료 위험이 커요. 확인된 목표가 없어 휴회·연장·양도·환불을 함께 비교해요"
            recommendations.append(
                {
                    "recommendation_id": f"rec-{p.pass_id}-{kind}-{as_of_d.isoformat()}",
                    "pass_id": p.pass_id,
                    "kind": kind,
                    "suggestion": sug,
                    "why": why,
                    "risk": risk["kind"],
                    "days_left": days_left,
                    "basis": pace.get("basis") or pace.get("message"),
                    "created_on": as_of_d.isoformat(),
                }
            )

    items.sort(key=_priority)
    for rank, it in enumerate(items, 1):
        it["priority"] = rank

    shown, hidden = fb.apply_to_recommendations(store, recommendations, as_of=as_of_d)

    signature = _signature(items, weekly, calendar_events)
    prev = store.get_doc(PORTFOLIO_STATE, "latest")
    prev_body = dict(prev[1]) if prev else None
    changed = prev_body is None or prev_body.get("signature") != signature
    changed_fields: list[str] = []
    if prev_body and changed:
        if prev_body.get("pass_ids") != [i["pass_id"] for i in items]:
            changed_fields.append("passes")
        if prev_body.get("recommendation_ids") != [r["recommendation_id"] for r in shown]:
            changed_fields.append("recommendations")
        if prev_body.get("calendar") != sorted(
            str(e.get("start")) for e in calendar_events or [] if isinstance(e, dict)
        ):
            changed_fields.append("calendar")
        if prev_body.get("weekly") != sorted([list(x) for x in weekly.items()]):
            changed_fields.append("availability")
        if not changed_fields:
            changed_fields.append("conditions")

    out: dict[str, Any] = {
        "as_of": as_of_d.isoformat(),
        "items": items,
        "count": len(items),
        "recommendations": shown,
        "hidden_recommendations": hidden,
        "confirmed_patterns": patterns,
        "personalization_enabled": personalization_on,
        "calendar": {
            "events_read": len(calendar_events or []),
            "availability_confirmed": bool(weekly),
            "written_to_calendar": False,
            "note": "외부 Calendar 에 일정을 만들지 않아요 (읽기만)",
        },
        "signature": signature,
        "changed": changed,
        "changed_fields": changed_fields,
        "generated_at": now_kst().isoformat(),
    }
    if save:
        with store.lock:
            store.put_doc(
                PORTFOLIO_STATE,
                "latest",
                {
                    "as_of": as_of_d.isoformat(),
                    "signature": signature,
                    "pass_ids": [i["pass_id"] for i in items],
                    "recommendation_ids": [r["recommendation_id"] for r in shown],
                    "calendar": sorted(
                        str(e.get("start")) for e in calendar_events or [] if isinstance(e, dict)
                    ),
                    "weekly": sorted([list(x) for x in weekly.items()]),
                    "updated_at": now_kst().isoformat(),
                },
            )
            run_id = "prun-" + signature[:12]
            store.put_doc(
                PORTFOLIO_RUN,
                run_id,
                {"run_id": run_id, "result": out, "created_at": now_kst().isoformat()},
            )
            out["run_id"] = run_id
    return out


def _signature(
    items: list[dict[str, Any]], weekly: dict[int, float], cal: list[dict[str, Any]] | None
) -> str:
    payload = {
        "items": [
            (
                i["pass_id"],
                i["remaining_sessions"],
                i["expires_on"],
                i["pace_status"],
                i["risk"]["kind"],
                i["goal_confirmed"],
                i["confirmed_goal"],
                [a["available"] for a in i["alternatives"]],
            )
            for i in items
        ],
        "weekly": sorted(weekly.items()),
        "calendar": sorted(str(e.get("start")) for e in cal or [] if isinstance(e, dict)),
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:20]


def latest(store) -> dict[str, Any]:
    hit = store.get_doc(PORTFOLIO_STATE, "latest")
    return dict(hit[1]) if hit else {"present": False}


__all__ = ["PORTFOLIO_RUN", "PORTFOLIO_STATE", "analyze", "latest"]

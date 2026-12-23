"""목표·분쟁 후속 (04-09 · 04-12 · 05-08 · 05-09 · 05-10).

- 04-09 승인 요청 묶음: 여러 요청서를 한 화면에서 검토하지만 승인은 반드시 하나씩(개별)만.
  묶음 일괄 승인 엔드포인트는 409로 거절한다.
- 04-12 캘린더 다음 확인일 초안: next_check_on → .ics 초안 문자열만 만든다. 캘린더에 쓰지 않는다.
- 05-08 포기 기준: 사용자가 확인(confirmed=true)한 기준을 저장, tick에서 자동 종료를 '제안'하고
  사용자가 확인해야 취소(종료)한다. 기준 미충족·미확인 값으로는 제안하지 않는다.
- 05-09 재계획 알림 묶음: 여러 목표의 재계획을 알림 하나로 묶는다.
  승인 필요·보류 같은 위험은 즉시(개별).
- 05-10 내보내기: 목표 기록을 구조화 JSON·마크다운·HTML로. 개인정보는 마스킹한다.
"""

from __future__ import annotations

import hashlib
import html as html_mod
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as _now
from app.p0b import ocr_guard
from app.schemas import DraftStatus

URGENT_STATES = ("waiting_approval", "on_hold")
REPLAN_STATE = "replan_bundle_state"


class GoalToolError(Exception):
    def __init__(self, status: int, code: str, detail: str, extra: dict | None = None) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra or {}


# ---------------------------------------------------------------- 04-09 승인 요청 묶음

_PENDING = (DraftStatus.PENDING_APPROVAL, DraftStatus.APPROVED)


def _draft_item(d) -> dict[str, Any]:
    return {
        "draft_id": d.draft_id,
        "case_id": d.case_id,
        "route": str(d.route.value),
        "title": d.title,
        "status": str(d.status.value),
        "missing_info": list(d.missing_info),
        "ready": not d.missing_info,
        "approve_endpoint": f"/api/drafts/{d.draft_id}/approve",
        "reject_endpoint": f"/api/drafts/{d.draft_id}/reject",
    }


def _bundle(store, bundle_id: str, kind: str, goal, drafts, *, case_id: str | None = None):
    items = [_draft_item(d) for d in drafts]
    return {
        "bundle_id": bundle_id,
        "kind": kind,
        "goal_id": goal["goal_id"] if goal else None,
        "goal_status": goal.get("status") if goal else None,
        "plan_version": goal.get("plan_version") if goal else None,
        "case_id": case_id or (goal.get("case_ids", [None])[-1] if goal else None),
        "drafts": items,
        "counts": {
            "total": len(items),
            "ready": sum(1 for x in items if x["ready"]),
            "blocked": sum(1 for x in items if not x["ready"]),
        },
        "approve_individually_only": True,
        "bulk_approve_supported": False,
        "review_note": "여러 요청서를 한 화면에서 검토하지만 승인은 요청서마다 따로 눌러야 해요",
        "bulk_approve_error": {
            "error": "bulk_approve_not_supported",
            "detail": "요청서는 하나씩 확인하고 승인해야 해요",
        },
    }


def list_bundles(store) -> list[dict[str, Any]]:
    from app.tasks import lifecycle as lc

    bundles: list[dict[str, Any]] = []
    used: set[str] = set()
    goals = sorted(
        (g for g in lc.list_goals(store) if g.get("status") not in lc.FINAL),
        key=lambda g: g["goal_id"],
    )
    for g in goals:
        ids = list(dict.fromkeys((g.get("approval") or {}).get("draft_ids") or []))
        drafts = []
        for did in ids:
            d = store.get_draft(did)
            if d is None or d.draft_id in used or d.status not in _PENDING:
                continue
            drafts.append(d)
        if not drafts:
            continue
        used.update(d.draft_id for d in drafts)
        bundles.append(_bundle(store, f"bundle-goal-{g['goal_id']}", "goal", g, drafts))
    for case in store.list_cases():
        ds = [d for d in store.drafts_of(case) if d.draft_id not in used and d.status in _PENDING]
        if not ds:
            continue
        used.update(d.draft_id for d in ds)
        bundles.append(
            _bundle(store, f"bundle-case-{case.case_id}", "case", None, ds, case_id=case.case_id)
        )
    return sorted(bundles, key=lambda b: b["bundle_id"])


def get_bundle(store, bundle_id: str) -> dict[str, Any] | None:
    return next((b for b in list_bundles(store) if b["bundle_id"] == bundle_id), None)


def reject_bulk_approve(store, bundle_id: str) -> dict[str, Any]:
    """묶음 안의 요청서를 한 번에 승인할 수 없다 (개별 승인 계약)."""
    bundle = get_bundle(store, bundle_id)
    if bundle is None:
        raise GoalToolError(404, "bundle_not_found", "승인 묶음을 찾지 못했어요")
    return {
        "error": "bulk_approve_not_supported",
        "detail": "요청서는 하나씩 확인하고 승인해야 해요",
        "bundle_id": bundle_id,
        "individual_endpoints": [d["approve_endpoint"] for d in bundle["drafts"]],
    }


# ---------------------------------------------------------------- 04-12 캘린더 초안


def _ics_escape(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def build_ics(*, uid: str, day: date, title: str, description: str, now_dt: datetime) -> str:

    stamp = now_dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    end = day + timedelta(days=1)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Tteddon//Goal Review Draft//KO",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
        f"SUMMARY:{_ics_escape(title)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def _find_goal(store, goal_id: str):
    from app.tasks import lifecycle as lc
    from app.tasks import loan_goal as lg

    hit = lc.get_goal(store, goal_id)
    if hit is not None:
        return "goal", hit[0], hit[1]
    hit = lg.get(store, goal_id)
    if hit is not None:
        return "loan_goal", hit[0], hit[1]
    raise GoalToolError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")


def calendar_draft(store, goal_id: str, *, now_dt: datetime | None = None) -> dict[str, Any]:
    """다음 확인일을 캘린더 일정으로 '제안'하는 초안(.ics 문자열). 쓰기 없음."""
    kind, _version, g = _find_goal(store, goal_id)
    nxt = g.get("next_check_on")
    if not nxt:
        raise GoalToolError(
            409,
            "no_next_check_date",
            "다음 확인일이 정해지지 않아 일정 초안을 만들 수 없어요",
        )
    try:
        day = date.fromisoformat(str(nxt))
    except ValueError as e:
        raise GoalToolError(409, "no_next_check_date", "다음 확인일 형식이 올바르지 않아요") from e
    at = now_dt or _now()
    title = f"[떼돈] {g.get('title', '맡긴 일')} 다음 확인"
    desc = (
        f"{g.get('title', '맡긴 일')} 다음 확인일이에요 ({day.isoformat()}).\n"
        "이 파일은 초안이에요 — 캘린더에 자동으로 넣지 않았어요. 직접 저장해 주세요."
    )
    uid = f"{goal_id}-{day.isoformat()}@ttedon.local"
    ics = build_ics(uid=uid, day=day, title=title, description=desc, now_dt=at)
    return {
        "goal_id": goal_id,
        "goal_kind": kind,
        "draft_only": True,
        "written_to_calendar": False,
        "date": day.isoformat(),
        "title": title,
        "description": desc,
        "calendar": "all_day",
        "uid": uid,
        "ics": ics,
        "ics_sha256": hashlib.sha256(ics.encode("utf-8")).hexdigest(),
        "note": "캘린더 권한이 없어도 초안은 만들어요. 실제 등록은 사용자가 해요",
    }


# ---------------------------------------------------------------- 05-08 포기 기준

_CRITERIA_KEYS = ("deadline", "max_follow_ups", "stop_below_amount", "no_response_days")


def validate_criteria(body: dict[str, Any]) -> dict[str, Any]:
    if body.get("confirmed") is not True:
        raise GoalToolError(
            422, "confirmation_required", "포기 기준은 사용자가 확인(confirmed=true)해야 저장해요"
        )
    out: dict[str, Any] = {}
    if body.get("deadline") is not None:
        raw = body["deadline"]
        try:
            out["deadline"] = date.fromisoformat(str(raw)).isoformat()
        except ValueError as e:
            raise GoalToolError(422, "invalid_criteria", "마감일을 다시 골라 주세요") from e
    if body.get("max_follow_ups") is not None:
        v = body["max_follow_ups"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 10:
            raise GoalToolError(
                422, "invalid_criteria", "다시 요청하는 횟수는 1~10회로 적어 주세요"
            )
        out["max_follow_ups"] = v
    if body.get("stop_below_amount") is not None:
        v = body["stop_below_amount"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10_000_000_000:
            raise GoalToolError(
                422, "invalid_criteria", "남은 금액 기준은 0원에서 100억 원 사이로 적어 주세요"
            )
        out["stop_below_amount"] = v
    if body.get("no_response_days") is not None:
        v = body["no_response_days"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 180:
            raise GoalToolError(422, "invalid_criteria", "답이 없는 날 수는 1~180일로 적어 주세요")
        out["no_response_days"] = v
    if not out:
        raise GoalToolError(422, "no_criteria", "포기 기준을 하나 이상 정해 주세요")
    return out


def get_give_up_criteria(store, goal_id: str) -> dict[str, Any]:
    from app.tasks import lifecycle as lc

    hit = lc.get_goal(store, goal_id)
    if hit is None:
        raise GoalToolError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")
    version, g = hit
    return {
        "goal_id": goal_id,
        "version": version,
        "criteria": g.get("give_up_criteria"),
        "give_up": g.get("give_up"),
        "status": g.get("status"),
    }


def set_give_up_criteria(store, goal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    from app.tasks import lifecycle as lc

    criteria = validate_criteria(body)
    version = body.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise GoalToolError(422, "version_required", "목표 버전(version)이 필요해요")
    with store.lock:
        hit = lc.get_goal(store, goal_id)
        if hit is None:
            raise GoalToolError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")
        current, g = hit
        if current != version:
            raise GoalToolError(
                409,
                "stale",
                "목표가 그새 바뀌었어요. 최신 내용을 다시 확인해 주세요",
                {"current_version": current},
            )
        if g.get("status") in lc.FINAL:
            raise GoalToolError(409, "goal_finished", "이미 끝난 목표는 포기 기준을 바꿀 수 없어요")
        g["give_up_criteria"] = criteria
        g["give_up"] = {"triggered": False, "proposed_at": None, "reasons": [], "status": "set"}
        g["updated_at"] = lc._iso(_now())
        lc._log(g, _now(), "포기 기준을 정했어요: " + _criteria_text(criteria))
        store.put_doc(lc.KIND, goal_id, g, expected_version=current)
    return get_give_up_criteria(store, goal_id)


def _criteria_text(c: dict[str, Any]) -> str:
    parts = []
    if c.get("deadline"):
        parts.append(f"{c['deadline']}까지")
    if c.get("max_follow_ups") is not None:
        parts.append(f"후속 요청 {c['max_follow_ups']}회")
    if c.get("stop_below_amount") is not None:
        parts.append(f"남은 금액 {c['stop_below_amount']:,}원 이하")
    if c.get("no_response_days") is not None:
        parts.append(f"무응답 {c['no_response_days']}일")
    return ", ".join(parts)


def _evaluate_reasons(g: dict[str, Any], criteria: dict[str, Any], today: date) -> list[dict]:
    reasons: list[dict] = []
    if criteria.get("deadline") and today.isoformat() > criteria["deadline"]:
        reasons.append(
            {"code": "deadline_passed", "detail": f"정한 날({criteria['deadline']})이 지났어요"}
        )
    if criteria.get("max_follow_ups") is not None:
        sent = g.get("follow_ups")
        if isinstance(sent, int) and sent >= criteria["max_follow_ups"]:
            reasons.append(
                {
                    "code": "follow_ups_exhausted",
                    "detail": (
                        f"후속 요청 {sent}회로 정한 기준({criteria['max_follow_ups']}회)에 닿았어요"
                    ),
                }
            )
    if criteria.get("stop_below_amount") is not None:
        obs = g.get("last_observed") or {}
        refund = obs.get("refund") or {}
        remaining = refund.get("remaining")
        if isinstance(remaining, (int, float)) and 0 < remaining <= criteria["stop_below_amount"]:
            reasons.append(
                {
                    "code": "amount_below_threshold",
                    "detail": (
                        f"남은 금액 {int(remaining):,}원이 기준"
                        f"({criteria['stop_below_amount']:,}원) 이하여요"
                    ),
                }
            )
    if criteria.get("no_response_days") is not None:
        step = next((s for s in g.get("steps", []) if s.get("kind") == "track_refund"), None)
        started = (step or {}).get("started_at") or (g.get("reply_check") or {}).get("from")
        if started:
            try:
                started_day = date.fromisoformat(str(started)[:10])
            except ValueError:
                started_day = None
            if started_day and (today - started_day).days >= criteria["no_response_days"]:
                reasons.append(
                    {
                        "code": "no_response",
                        "detail": f"{(today - started_day).days}일째 응답이 없어요",
                    }
                )
    return reasons


def evaluate_give_up(
    store, goal_id: str, *, as_of: datetime | date | None = None
) -> dict[str, Any]:
    """기준을 확인해 맞으면 종료를 '제안'한다 (paused + give_up.triggered).

    사용자 확인 전에는 취소하지 않는다.
    """
    from app.tasks import lifecycle as lc

    now_dt = as_of if isinstance(as_of, datetime) else _now()
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=KST)
    if isinstance(as_of, date) and not isinstance(as_of, datetime):
        today = as_of
    else:
        today = now_dt.astimezone(KST).date()
    with store.lock:
        hit = lc.get_goal(store, goal_id)
        if hit is None:
            raise GoalToolError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")
        version, g = hit
        criteria = g.get("give_up_criteria")
        if not criteria or g.get("status") in lc.FINAL:
            return {"triggered": False, "reasons": [], "goal_id": goal_id}
        state = g.get("give_up") or {}
        if state.get("triggered"):
            return {
                "triggered": True,
                "reasons": state.get("reasons", []),
                "goal_id": goal_id,
                "already": True,
            }
        reasons = _evaluate_reasons(g, criteria, today)
        signature = ",".join(sorted(r["code"] for r in reasons))
        if not reasons or (state.get("declined_for") == signature):
            return {"triggered": False, "reasons": reasons, "goal_id": goal_id}
        prev_status = g.get("status")
        g["give_up"] = {
            "triggered": True,
            "reasons": reasons,
            "proposed_at": now_dt.isoformat(),
            "status": "proposed",
            "declined_for": state.get("declined_for"),
        }
        if prev_status != "paused":
            g["paused_from"] = prev_status
            g["status"] = "paused"
        g["updated_at"] = lc._iso(now_dt)
        lc._log(
            g,
            now_dt,
            "포기 기준에 닿았어요 — 그만 챙길지 물어볼게요: "
            + "; ".join(r["detail"] for r in reasons),
        )
        store.put_doc(lc.KIND, goal_id, g, expected_version=version)
    _notify_give_up(store, g, now_dt)
    return {
        "triggered": True,
        "reasons": reasons,
        "goal_id": goal_id,
        "goal": lc.view(g, version + 1),
    }


def _notify_give_up(store, g: dict[str, Any], at: datetime) -> None:
    from app.notifications import store as nstore

    if not (g.get("limits") or {}).get("notify", True):
        return
    nid = f"ntf-giveup-{g['goal_id']}-v{g.get('plan_version')}"
    rec = nstore.NotificationRecord(
        notification_id=nid,
        code="GIVE_UP_PROPOSAL",
        kind="confirm",
        title="맡긴 일, 그만 챙길까요?",
        body="; ".join(r["detail"] for r in (g.get("give_up") or {}).get("reasons", [])),
        target={"type": "goal", "goal_id": g["goal_id"]},
        created_at=at,
        meta={"reasons": (g.get("give_up") or {}).get("reasons", [])},
    )
    nstore.put_notification(store, rec)


def confirm_give_up(
    store, goal_id: str, *, accept: bool, version: int | None = None
) -> dict[str, Any]:
    from app.tasks import lifecycle as lc

    with store.lock:
        hit = lc.get_goal(store, goal_id)
        if hit is None:
            raise GoalToolError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")
        current, g = hit
        if version is not None and current != version:
            raise GoalToolError(
                409, "stale", "목표가 그새 바뀌었어요", {"current_version": current}
            )
        if g.get("status") in lc.FINAL:
            raise GoalToolError(409, "goal_finished", "이미 끝난 일이에요")
        state = g.get("give_up") or {}
        if not state.get("triggered"):
            raise GoalToolError(409, "no_give_up_proposal", "포기 제안이 없어요")
        now_dt = _now()
        reasons = state.get("reasons", [])
        signature = ",".join(sorted(r["code"] for r in reasons))
        if accept:
            g["status"] = "cancelled"
            g["next_check_on"] = None
            for s in g.get("steps", []):
                if s.get("status") not in ("done", "skipped"):
                    s["status"] = "cancelled"
            g["give_up"] = {**state, "status": "accepted", "accepted_at": now_dt.isoformat()}
            lc._log(g, now_dt, "포기 기준에 따라 맡긴 일을 정리했어요")
        else:
            restore = g.pop("paused_from", None) or "waiting_external"
            g["status"] = restore
            g["give_up"] = {
                **state,
                "triggered": False,
                "status": "declined",
                "declined_at": now_dt.isoformat(),
                "declined_for": signature,
            }
            lc._log(g, now_dt, "계속 챙기기로 했어요")
        g["updated_at"] = lc._iso(now_dt)
        store.put_doc(lc.KIND, goal_id, g, expected_version=current)
    return lc.view(g, current + 1)


def apply_give_up_criteria(store, *, as_of: datetime | date) -> dict[str, Any]:
    """tick에서 모든 목표의 포기 기준을 확인한다."""
    from app.tasks import lifecycle as lc

    proposed = 0
    checked = 0
    for g in lc.list_goals(store):
        if g.get("status") in lc.FINAL or g.get("status") == "paused":
            continue
        if not g.get("give_up_criteria"):
            continue
        checked += 1
        out = evaluate_give_up(store, g["goal_id"], as_of=as_of)
        if out.get("triggered") and not out.get("already"):
            proposed += 1
    return {"checked": checked, "proposed": proposed}


# ---------------------------------------------------------------- 05-09 재계획 알림 묶음


def _replan_state(store) -> dict[str, Any]:
    hit = store.get_doc(REPLAN_STATE, "state")
    return dict(hit[1]) if hit else {"notified": {}}


def _latest_replan(g: dict[str, Any]) -> str | None:
    reasons = g.get("replan_reasons") or []
    if not reasons:
        return None
    last = reasons[-1]
    if isinstance(last, dict):
        return str(last.get("reason") or last.get("version") or "")
    return str(last)


def dispatch_replan_bundle(store, *, as_of: datetime | date | None = None) -> dict[str, Any]:
    """여러 목표의 재계획을 알림 하나로 묶는다. 위험 상태(승인 필요·보류)는 묶지 않고 즉시 개별."""
    from app.notifications import store as nstore
    from app.tasks import lifecycle as lc
    from app.tasks import loan_goal as lg

    at = as_of if isinstance(as_of, datetime) else _now()
    if at.tzinfo is None:
        at = at.replace(tzinfo=KST)
    with store.lock:
        state = _replan_state(store)
        notified = dict(state.get("notified") or {})
        items: list[dict[str, Any]] = []
        urgent: list[dict[str, Any]] = []
        all_goals = [*lc.list_goals(store), *lg.list_all(store)]
        for g in sorted(all_goals, key=lambda x: x.get("goal_id", "")):
            gid = g.get("goal_id")
            pv = int(g.get("plan_version") or 0)
            if not gid or pv < 2:
                continue
            if notified.get(gid) == pv:
                continue
            reason = _latest_replan(g)
            if not reason:
                continue
            status = g.get("status")
            if status in lc.FINAL:
                notified[gid] = pv
                continue
            if status in URGENT_STATES:
                urgent.append(
                    {"goal_id": gid, "plan_version": pv, "reason": reason, "status": status}
                )
                notified[gid] = pv
                continue
            items.append(
                {
                    "goal_id": gid,
                    "title": g.get("title", "맡긴 일"),
                    "plan_version": pv,
                    "reason": reason,
                    "status": status,
                }
            )
            notified[gid] = pv
        notification_id = None
        created = False
        if items:
            key = "|".join(f"{x['goal_id']}:{x['plan_version']}" for x in items)
            digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
            notification_id = f"ntf-replan-bundle-{digest}"
            lines = [f"· {x['title']}: {x['reason']}" for x in items[:5]]
            if len(items) > 5:
                lines.append(f"· 외 {len(items) - 5}건")
            rec = nstore.NotificationRecord(
                notification_id=notification_id,
                code="REPLAN_BUNDLE",
                kind="info",
                title="여러 일의 계획이 바뀌었어요" if len(items) > 1 else "계획이 바뀌었어요",
                body="\n".join(lines),
                target={"type": "replan_bundle", "goal_ids": [x["goal_id"] for x in items]},
                created_at=at,
                meta={
                    "bundled": len(items),
                    "items": items,
                    "urgent_excluded": [u["goal_id"] for u in urgent],
                },
            )
            created = nstore.put_notification(store, rec)
        store.put_doc(
            REPLAN_STATE,
            "state",
            {
                "notified": notified,
                "last_bundle_notification_id": notification_id,
                "last_run_at": at.isoformat(),
                "last_bundled": len(items),
                "last_urgent": len(urgent),
            },
        )
    return {
        "bundle_notification_id": notification_id,
        "bundled": len(items),
        "created": created,
        "urgent_individual": urgent,
    }


# ---------------------------------------------------------------- 05-10 기록 내보내기


def _masked_goal(kind: str, version: int, g: dict[str, Any]) -> tuple[dict[str, Any], int]:
    from app.tasks import lifecycle as lc
    from app.tasks import loan_goal as lg

    view = lc.view(g, version) if kind == "goal" else lg.view(g)
    # history 는 view 에 남지만 내부 관측은 뺀다 (last_observed 등)
    masked, masks = ocr_guard.mask_deep(view)
    return masked, len(masks)


def _won(value: Any) -> str | None:
    try:
        return f"{int(value):,}원"
    except (TypeError, ValueError):
        return None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


_RECORD_LABEL = {
    "notice_received": "공지 접수",
    "decided": "판단",
    "draft_ready": "요청서 준비",
    "approved": "승인",
    "rejected": "거절",
    "invalidated": "무효",
    "edited": "본문 수정",
    "mock_sent": "모의 발송함 저장",
}


def _case_documents(store, masked: dict[str, Any]) -> list[dict[str, Any]]:
    """목표에 연결된 사건·이용권·환불 확인 문서를 읽기 전용으로 모은다 (값을 지어내지 않음)."""
    from app.passes import refund_check as rc

    docs: list[dict[str, Any]] = []
    for cid in masked.get("case_ids") or []:
        c = store.get_case(cid)
        if c is None:
            continue
        p = store.get_pass(c.pass_id)
        check = rc.get_check(store, c.case_id)
        docs.append(
            {
                "case_id": c.case_id,
                "pass_id": c.pass_id,
                "decision": str(c.decision.value),
                "summary": c.summary,
                "notice_type": (
                    str(c.classification.notice_type.value) if c.classification else None
                ),
                "created_at": _iso(c.created_at),
                "money": c.money.model_dump(mode="json") if c.money else None,
                "routes": [str(r.value) for r in c.routes],
                "draft_ids": list(c.draft_ids),
                "checklist": list(c.checklist),
                "pass": (
                    {
                        "business_name": p.business.name,
                        "branch": p.business.branch,
                        "product_name": p.contract.product_name,
                        "price": p.contract.price,
                        "total_sessions": p.contract.total_sessions,
                        "used_sessions": p.usage.used_sessions,
                        "expires_on": _iso(p.contract.expires_on),
                    }
                    if p is not None
                    else None
                ),
                "refund": (
                    {
                        "expected_refund_on": _iso(check.expected_refund_on),
                        "status": str(check.status.value),
                        "expected_refund_amount": check.expected_refund_amount,
                        "received_amount": check.received_amount,
                        "remaining_amount": check.remaining_amount,
                        "history": [h.model_dump(mode="json") for h in check.history][-20:],
                    }
                    if check is not None
                    else None
                ),
            }
        )
    return docs


def _approval_history(store, masked: dict[str, Any], case_docs: list[dict[str, Any]]):
    ids: list[str] = []
    for did in (masked.get("approval") or {}).get("draft_ids") or []:
        if did not in ids:
            ids.append(did)
    for cd in case_docs:
        for did in cd.get("draft_ids") or []:
            if did not in ids:
                ids.append(did)
    rows: list[dict[str, Any]] = []
    outbox_by_draft = {item.draft_id: item for item in store.list_outbox()}
    for did in ids:
        d = store.get_draft(did)
        if d is None:
            continue
        outbox = outbox_by_draft.get(did)
        rows.append(
            {
                "draft_id": did,
                "case_id": d.case_id,
                "route": str(d.route.value),
                "title": d.title,
                "status": str(d.status.value),
                "origin": str(d.origin.value),
                "created_at": _iso(d.created_at),
                "outbox_saved_at": _iso(getattr(outbox, "saved_at", None)),
                "citations": [c.model_dump(mode="json") for c in d.citations],
            }
        )
    return rows


def _case_records(store, case_docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cd in case_docs:
        for rec in store.list_records(cd["case_id"]):
            rows.append(
                {
                    "case_id": rec.case_id,
                    "kind": str(rec.kind.value),
                    "kind_label": _RECORD_LABEL.get(str(rec.kind.value), str(rec.kind.value)),
                    "at": _iso(rec.at),
                    "message": rec.message,
                }
            )
    rows.sort(key=lambda r: str(r.get("at") or ""))
    return rows[-60:]


def _evidence_rows(steps: list[dict[str, Any]], approvals: list[dict[str, Any]]):
    """단계별 도구 실행과 인용을 근거 목록으로. 실행하지 않은 도구·인용은 넣지 않는다."""
    rows: list[dict[str, Any]] = []
    for st in steps:
        for ev in st.get("evidence") or []:
            rows.append(
                {
                    "step": st.get("title") or st.get("kind"),
                    "tool": ev.get("tool"),
                    "ok": bool(ev.get("ok", True)),
                    "detail": "",
                }
            )
        result = st.get("result") or {}
        for cit in result.get("citations") or []:
            text = str(cit)
            source, _, article = text.partition(":")
            rows.append(
                {
                    "step": st.get("title") or st.get("kind"),
                    "tool": "citation",
                    "ok": bool(result.get("read_ok", True)),
                    "detail": f"{source} {article}".strip(),
                }
            )
    seen_cit = set()
    for ap in approvals:
        for c in ap.get("citations") or []:
            key = (c.get("source_id"), c.get("article"), c.get("quote"))
            if key in seen_cit:
                continue
            seen_cit.add(key)
            rows.append(
                {
                    "step": "요청서 근거",
                    "tool": "citation",
                    "ok": True,
                    "detail": (
                        f"{c.get('source_id', '')} {c.get('article', '')} — "
                        f"{str(c.get('quote') or '')[:160]}"
                    ).strip(),
                    "source_id": c.get("source_id"),
                    "article": c.get("article"),
                    "quote": c.get("quote"),
                    "source_version": c.get("source_version"),
                }
            )
    return rows


def _amounts_and_dates(case_docs: list[dict[str, Any]], masked: dict[str, Any]):
    amounts: list[dict[str, Any]] = []
    dates: list[dict[str, Any]] = []
    for cd in case_docs:
        money = cd.get("money") or {}
        if money.get("unused_value") is not None:
            amounts.append(
                {
                    "label": "남은 이용권 환산액",
                    "value": int(money["unused_value"]),
                    "source": f"사건 판단 금액 ({cd['case_id']})",
                }
            )
        if money.get("remaining_installment_principal") is not None:
            amounts.append(
                {
                    "label": "남은 할부 원금",
                    "value": int(money["remaining_installment_principal"]),
                    "source": f"사건 판단 금액 ({cd['case_id']})",
                }
            )
        p = cd.get("pass") or {}
        if p.get("price") is not None:
            amounts.append(
                {
                    "label": "계약 금액",
                    "value": int(p["price"]),
                    "source": f"이용권 계약 ({cd['pass_id']})",
                }
            )
        ref = cd.get("refund") or {}
        if ref.get("expected_refund_amount") is not None:
            amounts.append(
                {
                    "label": "예상 환불액",
                    "value": int(ref["expected_refund_amount"]),
                    "source": f"환불 확인 기록 ({cd['case_id']})",
                }
            )
        if ref.get("received_amount") is not None:
            amounts.append(
                {
                    "label": "받은 금액",
                    "value": int(ref["received_amount"]),
                    "source": f"환불 확인 기록 ({cd['case_id']})",
                }
            )
        if ref.get("remaining_amount") is not None:
            amounts.append(
                {
                    "label": "남은 환불액",
                    "value": int(ref["remaining_amount"]),
                    "source": f"환불 확인 기록 ({cd['case_id']})",
                }
            )
        if ref.get("expected_refund_on"):
            dates.append(
                {
                    "label": "환불 예정일",
                    "date": ref["expected_refund_on"],
                    "source": f"환불 확인 기록 ({cd['case_id']})",
                }
            )
        if money.get("next_billing_on"):
            dates.append(
                {
                    "label": "다음 결제일",
                    "date": str(money["next_billing_on"]),
                    "source": f"사건 판단 금액 ({cd['case_id']})",
                }
            )
        if p.get("expires_on"):
            dates.append(
                {
                    "label": "이용권 만료일",
                    "date": p["expires_on"],
                    "source": f"이용권 계약 ({cd['pass_id']})",
                }
            )
        if cd.get("created_at"):
            dates.append(
                {
                    "label": "사건 생성일",
                    "date": str(cd["created_at"])[:10],
                    "source": f"사건 ({cd['case_id']})",
                }
            )
    if masked.get("next_check_on"):
        dates.append(
            {
                "label": "다음 확인일",
                "date": str(masked["next_check_on"]),
                "source": "목표 기록",
            }
        )
    if masked.get("created_at"):
        dates.append(
            {"label": "맡긴 날", "date": str(masked["created_at"])[:10], "source": "목표 기록"}
        )
    if masked.get("completed_at"):
        dates.append(
            {"label": "마친 날", "date": str(masked["completed_at"])[:10], "source": "목표 기록"}
        )
    return amounts, dates


_STATUS_LABEL = {
    "waiting_approval": "승인 대기",
    "waiting_external": "상대 답변 대기",
    "running": "진행 중",
    "partial": "일부 받음",
    "replan_needed": "재계획 필요",
    "retrying": "다시 확인 중",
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


def build_export(store, goal_id: str, *, now_dt: datetime | None = None) -> dict[str, Any]:
    """목표 수행 기록 내보내기 (JSON·마크다운·HTML·PDF가 같은 구조를 쓴다).

    모든 값은 저장된 목표·사건·이용권·환불 확인·요청서·처리 기록에서 읽고, 개인정보는
    ocr_guard.mask_deep로 가린 뒤에 돌려준다. 확인되지 않은 사실·수행하지 않은 일은 넣지 않는다.
    """
    kind, version, g = _find_goal(store, goal_id)
    at = now_dt or _now()
    masked, mask_count = _masked_goal(kind, version, g)
    title = str(masked.get("title") or "맡긴 일")
    sections: list[dict[str, Any]] = []

    overview_labels = {
        "goal_id": "목표 ID",
        "kind": "종류",
        "title": "제목",
        "status": "상태",
        "plan_version": "계획 버전",
        "next_check_on": "다음 확인일",
        "created_at": "맡긴 시각",
        "updated_at": "마지막 갱신",
        "completed_at": "마친 시각",
    }
    overview = {
        "goal_id": goal_id,
        "kind": kind,
        "title": title,
        "status": masked.get("status"),
        "plan_version": masked.get("plan_version"),
        "next_check_on": masked.get("next_check_on"),
        "created_at": masked.get("created_at"),
        "updated_at": masked.get("updated_at"),
        "completed_at": masked.get("completed_at"),
    }

    def _overview_value(key: str, value: Any) -> str:
        if value is None:
            return "—"
        if key == "status":
            return f"{_STATUS_LABEL.get(str(value), str(value))} ({value})"
        if key.endswith("_at"):
            return str(value)[:19].replace("T", " ")
        return str(value)

    overview_rows = [
        [overview_labels.get(k, k), _overview_value(k, v)] for k, v in overview.items()
    ]
    sections.append(
        {
            "heading": "요약",
            "lines": [f"{k}: {v}" for k, v in overview.items()],
            "table": {"columns": ["항목", "값"], "rows": overview_rows},
        }
    )

    steps = masked.get("steps") or []
    step_lines: list[str] = []
    step_rows: list[list[str]] = []
    for s in steps:
        line = f"[{s.get('status')}] {s.get('title') or s.get('kind')}"
        if s.get("attempts"):
            line += f" (시도 {s.get('attempts')}회)"
        if s.get("error"):
            line += f" — {s.get('error')}"
        step_lines.append(line)
        tools = ", ".join(str(t) for t in (s.get("tools") or [])) or "—"
        ev_tools = (
            ", ".join(
                f"{e.get('tool')}({'ok' if e.get('ok', True) else '실패'})"
                for e in (s.get("evidence") or [])
            )
            or "—"
        )
        step_rows.append(
            [
                _STATUS_LABEL.get(str(s.get("status")), str(s.get("status") or "")),
                str(s.get("title") or s.get("kind") or ""),
                str(s.get("attempts") or 0),
                ev_tools if ev_tools != "—" else tools,
                str(s.get("error") or "—"),
            ]
        )
    sections.append(
        {
            "heading": "진행 단계",
            "lines": step_lines or ["진행 단계 기록이 없어요"],
            "table": {
                "columns": ["상태", "단계", "시도", "도구·실행", "오류"],
                "rows": step_rows,
            },
        }
    )

    case_docs = _case_documents(store, masked)
    approvals = _approval_history(store, masked, case_docs)
    records = _case_records(store, case_docs)
    evidence_rows = _evidence_rows(steps, approvals)
    amounts, dates = _amounts_and_dates(case_docs, masked)

    case_lines: list[str] = []
    for cd in case_docs:
        p = cd.get("pass") or {}
        loc = " ".join(x for x in (p.get("business_name"), p.get("branch")) if x)
        case_lines.append(
            f"{cd['case_id']} · {cd.get('decision')} · {cd.get('summary')}"
            + (f" · {loc} {p.get('product_name') or ''}".rstrip() if loc else "")
        )
    sections.append(
        {
            "heading": "사건 정보",
            "lines": case_lines or ["연결된 사건 기록이 없어요"],
            "table": {
                "columns": ["사건 ID", "판단", "요약", "가게·상품"],
                "rows": [
                    [
                        cd["case_id"],
                        str(cd.get("decision") or ""),
                        str(cd.get("summary") or ""),
                        " ".join(
                            x
                            for x in (
                                (cd.get("pass") or {}).get("business_name"),
                                (cd.get("pass") or {}).get("branch"),
                                (cd.get("pass") or {}).get("product_name"),
                            )
                            if x
                        )
                        or "—",
                    ]
                    for cd in case_docs
                ],
            },
        }
    )

    amount_lines = [f"{a['label']}: {_won(a['value'])} ({a['source']})" for a in amounts]
    date_lines = [f"{d['label']}: {d['date']} ({d['source']})" for d in dates]
    sections.append(
        {
            "heading": "금액·날짜",
            "lines": amount_lines + date_lines or ["금액·날짜 기록이 없어요"],
            "table": {
                "columns": ["구분", "항목", "값", "출처"],
                "rows": [["금액", a["label"], _won(a["value"]) or "", a["source"]] for a in amounts]
                + [["날짜", d["label"], d["date"], d["source"]] for d in dates],
            },
        }
    )

    ev_lines = [
        f"[{e['step']}] {e['tool']}{'' if e['ok'] else ' 실패'}"
        + (f" — {e['detail']}" if e.get("detail") else "")
        for e in evidence_rows
    ]
    sections.append(
        {
            "heading": "근거",
            "lines": ev_lines or ["기록된 근거 실행이 없어요"],
            "table": {
                "columns": ["단계", "도구·근거", "결과", "내용"],
                "rows": [
                    [
                        str(e["step"]),
                        str(e["tool"]),
                        "성공" if e["ok"] else "실패",
                        str(e.get("detail") or "—"),
                    ]
                    for e in evidence_rows
                ],
            },
        }
    )

    approval = masked.get("approval") or {}
    approval_lines = [
        f"요청서: {', '.join(approval.get('draft_ids') or []) or '없음'}",
        f"승인(모의 발송): {', '.join(approval.get('approved_draft_ids') or []) or '없음'}",
    ]
    if masked.get("policy"):
        approval_lines.append(f"정책: {masked.get('policy')}")
    for ap in approvals:
        approval_lines.append(
            f"{ap['draft_id']} · {ap['route']} · {_STATUS_LABEL.get(ap['status'], ap['status'])}"
            + (f" · 모의 발송함 {ap['outbox_saved_at'][:19]}" if ap.get("outbox_saved_at") else "")
        )
    sections.append(
        {
            "heading": "승인·정책",
            "lines": approval_lines,
            "table": {
                "columns": ["요청서", "경로", "상태", "만들어짐", "모의 발송함"],
                "rows": [
                    [
                        ap["draft_id"],
                        ap["route"],
                        _STATUS_LABEL.get(ap["status"], ap["status"]),
                        str(ap.get("created_at") or "—")[:19].replace("T", " "),
                        str(ap.get("outbox_saved_at") or "—")[:19].replace("T", " "),
                    ]
                    for ap in approvals
                ],
            },
        }
    )

    rec_lines = [
        f"{str(r.get('at') or '')[:19].replace('T', ' ')} · "
        f"{r.get('kind_label')} · {r.get('message')}"
        for r in records
    ]
    sections.append(
        {
            "heading": "처리 기록",
            "lines": rec_lines or ["처리 기록이 없어요"],
            "table": {
                "columns": ["시각", "종류", "내용"],
                "rows": [
                    [
                        str(r.get("at") or "")[:19].replace("T", " "),
                        str(r.get("kind_label") or r.get("kind") or ""),
                        str(r.get("message") or ""),
                    ]
                    for r in records
                ],
            },
        }
    )

    history = masked.get("history") or []
    hist_lines = []
    for h in history[-40:]:
        when = str(h.get("at") or "")[:19].replace("T", " ")
        hist_lines.append(f"{when} · {h.get('message')}")
    sections.append(
        {
            "heading": "타임라인",
            "lines": hist_lines or ["기록이 없어요"],
            "table": {
                "columns": ["시각", "내용"],
                "rows": [
                    [str(h.get("at") or "")[:19].replace("T", " "), str(h.get("message") or "")]
                    for h in history[-40:]
                ],
            },
        }
    )

    if masked.get("give_up_criteria") or masked.get("give_up"):
        sections.append(
            {
                "heading": "포기 기준",
                "lines": [
                    f"기준: {masked.get('give_up_criteria') or '미설정'}",
                    f"상태: {masked.get('give_up') or '없음'}",
                ],
            }
        )

    document: dict[str, Any] = {
        "title": title,
        "goal_id": goal_id,
        "kind": kind,
        "status": str(masked.get("status") or ""),
        "status_label": _STATUS_LABEL.get(str(masked.get("status") or ""), ""),
        "generated_at": at.astimezone(KST).isoformat(),
        "overview": overview_rows,
        "cases": case_docs,
        "steps": [
            {
                "status": s.get("status"),
                "status_label": _STATUS_LABEL.get(str(s.get("status")), str(s.get("status") or "")),
                "title": s.get("title") or s.get("kind"),
                "attempts": s.get("attempts") or 0,
                "error": s.get("error"),
                "tools": list(s.get("tools") or []),
                "evidence": list(s.get("evidence") or []),
            }
            for s in steps
        ],
        "evidence": evidence_rows,
        "approvals": approvals,
        "records": records,
        "timeline": [
            {
                "at": str(h.get("at") or "")[:19].replace("T", " "),
                "message": str(h.get("message") or ""),
            }
            for h in history[-40:]
        ],
        "amounts": amounts,
        "dates": dates,
        "give_up": {
            "criteria": masked.get("give_up_criteria"),
            "status": masked.get("give_up"),
        },
        "privacy": {"masked": False, "mask_count": 0},
        "disclaimer": (
            "이 문서는 기록 내보내기용이며 법적 효력 문서가 아니에요. "
            "화면·저장소에 기록된 사실만 담았어요."
        ),
    }
    document_masked, doc_masks = ocr_guard.mask_deep(document)
    total_masks = mask_count + len(doc_masks)
    document_masked["privacy"] = {"masked": total_masks > 0, "mask_count": total_masks}
    masked = {**masked, "privacy": {"masked": total_masks > 0, "mask_count": total_masks}}

    # 마크다운·HTML용 sections 안의 표도 마스킹된 문서 값으로 다시 만든다
    for sec in sections:
        if "table" not in sec:
            continue
        sec["rows"] = sec["table"].get("rows")
    sections_masked, sec_masks = ocr_guard.mask_deep(sections)
    total_masks += len(sec_masks)
    document_masked["privacy"] = {"masked": total_masks > 0, "mask_count": total_masks}
    sections = sections_masked

    lines_md = [
        f"# {document_masked['title']} — 목표 기록",
        "",
        f"- 내보낸 시각: {at.astimezone(KST).isoformat()}",
        f"- 목표 ID: {goal_id} ({kind})",
        "- 이 문서는 기록 내보내기용 초안이며 법적 효력 문서가 아니에요.",
        "",
    ]
    for sec in sections:
        lines_md.append(f"## {sec['heading']}")
        lines_md.append("")
        for line in sec["lines"]:
            lines_md.append(f"- {line}")
        lines_md.append("")
    markdown = "\n".join(lines_md).strip() + "\n"
    html_doc = (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        f"<title>{html_mod.escape(document_masked['title'])} — 목표 기록</title>"
        "<style>body{font-family:sans-serif;line-height:1.6;"
        "max-width:780px;margin:32px auto;padding:0 16px}"
        "h1{font-size:22px}h2{font-size:17px;margin-top:24px}li{margin:2px 0}</style></head><body>"
        + "".join(
            f"<h2>{html_mod.escape(sec['heading'])}</h2><ul>"
            + "".join(f"<li>{html_mod.escape(str(x))}</li>" for x in sec["lines"])
            + "</ul>"
            for sec in sections
        )
        + "</body></html>"
    )
    return {
        "report_version": "1.0",
        "goal_id": goal_id,
        "kind": kind,
        "generated_at": at.astimezone(KST).isoformat(),
        "sections": sections,
        "document": document_masked,
        "markdown": markdown,
        "html": html_doc,
        "privacy": document_masked["privacy"],
        "note": "개인정보는 마스킹했어요. PDF·마크다운·HTML로 내려받을 수 있어요",
    }

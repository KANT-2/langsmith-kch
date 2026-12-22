"""F. 사용자 피드백 기반 개인화.

- 추천 수락·거절·수정 이력을 recommendation_feedback 문서에 남긴다
- 같은 이용권·같은 종류의 추천을 반복해서 거절하면 다시 노출하지 않는다
  (1회 거절 7일 → 2회 연속 30일 → 3회 이상 조건이 바뀔 때까지 숨김)
- 기억 수정·삭제는 기존 Personal 기억 API(personal.service)를 그대로 쓰고, 삭제는 즉시 빠진다
- 개인화 중단(pause)·복구(resume): 중단하면 기억·선호를 추천에 쓰지 않는다
- 사용자별 격리: 모든 기록은 세션 저장소 안에만 있으므로 다른 세션에서 보이지 않는다
- 과거 선호보다 현재 확인된 사실(해결 기록 등)을 먼저 본다 (resolve_preferences)
- 선호가 바뀌면 그 이용권의 계획에 미치는 영향을 계산한다 (preference_change_impact)
- 피드백·수정값을 몰래 기억으로 학습하지 않는다 (자동 재학습·무단 추론 없음)
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.p0b.preferences_ext import recommendation_setting  # noqa: F401 — 기존 추천 끄기 설정과 별개
from app.personal import service as personal
from app.schemas import ResolutionKind
from app.v15.common import now_kst

FEEDBACK = "recommendation_feedback"  # doc_id = recommendation_id
SETTING = "personalization_setting"  # doc_id = "me"

ACTIONS = ("accepted", "rejected", "edited")
COOLDOWN_DAYS_LADDER = (7, 30, None)  # 거절 1회→7일, 2회 연속→30일, 3회 이상→숨김 유지


class FeedbackError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def _iso(dt: datetime | None = None) -> str:
    return (dt or now_kst()).isoformat()


def fingerprint(pass_id: str, kind: str) -> str:
    return f"{pass_id}|{kind}"


def _records(store) -> list[dict[str, Any]]:
    return [body for _id, _v, body in store.list_docs(FEEDBACK)]


def get_feedback_for(store, *, pass_id: str, kind: str) -> list[dict[str, Any]]:
    fp = fingerprint(pass_id, kind)
    return [r for r in _records(store) if r.get("fingerprint") == fp]


def record_feedback(
    store,
    *,
    recommendation_id: str,
    pass_id: str,
    kind: str = "deadline_action",
    action: str,
    edited_value: str | None = None,
    note: str | None = None,
    at: datetime | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if action not in ACTIONS:
        raise FeedbackError(422, "invalid_action", "action 은 accepted·rejected·edited 중 하나예요")
    if action == "edited" and not (edited_value or "").strip():
        raise FeedbackError(422, "edited_value_required", "수정한 내용(edited_value)이 필요해요")
    at = at or now_kst()
    with store.lock:
        hit = store.get_doc(FEEDBACK, recommendation_id)
        body = (
            dict(hit[1])
            if hit
            else {
                "recommendation_id": recommendation_id,
                "pass_id": pass_id,
                "kind": kind,
                "fingerprint": fingerprint(pass_id, kind),
                "created_at": _iso(at),
                "history": [],
                "consecutive_rejections": 0,
                "hidden_until": None,
                "hidden_until_changed_at": None,
            }
        )
        history = list(body.get("history") or [])
        event: dict[str, Any] = {"at": _iso(at), "action": action}
        if edited_value is not None:
            event["edited_value"] = edited_value.strip()[:500]
        if note:
            event["note"] = note.strip()[:300]
        if extra:
            # 호환 뷰(#101 등)가 응답을 다시 만들 때 쓰는 메타 — 판단·집계에는 쓰지 않는다
            event["extra"] = dict(extra)
        history.append(event)
        rejects = int(body.get("consecutive_rejections", 0))
        hidden_until = body.get("hidden_until")
        if action == "rejected":
            rejects += 1
            days = COOLDOWN_DAYS_LADDER[min(rejects, len(COOLDOWN_DAYS_LADDER)) - 1]
            hidden_until = None if days is None else (at + timedelta(days=days)).isoformat()
        elif action in ("accepted", "edited"):
            rejects = 0
            hidden_until = None
        if extra:
            body["compat"] = {**(body.get("compat") or {}), **extra}
        body.update(
            {
                "pass_id": pass_id,
                "kind": kind,
                "fingerprint": fingerprint(pass_id, kind),
                "last_action": action,
                "last_at": _iso(at),
                "edited_value": (edited_value.strip()[:500] if edited_value else None)
                if action == "edited"
                else body.get("edited_value"),
                "consecutive_rejections": rejects,
                "hidden_until": hidden_until,
                "updated_at": _iso(at),
                "history": history[-50:],
            }
        )
        store.put_doc(FEEDBACK, recommendation_id, body)
        return body


def _is_hidden(body: dict[str, Any], as_of: date) -> tuple[bool, str | None]:
    last = body.get("last_action")
    if last == "accepted":
        return True, "already_accepted"
    if last == "rejected":
        until = body.get("hidden_until")
        if until is None:  # 3회 이상 반복 거절 → 조건이 바뀔 때까지
            return True, "repeatedly_rejected"
        if as_of < date.fromisoformat(str(until)[:10]):
            return True, "rejected_cooldown"
    return False, None


def filter_recommendation(
    store, rec: dict[str, Any], *, as_of: date
) -> tuple[dict[str, Any] | None, str | None]:
    """추천 1건 → (보여 줄 추천 또는 None, 숨긴 까닭)."""
    pass_id = rec.get("pass_id")
    kind = rec.get("kind", "deadline_action")
    if not pass_id:
        return rec, None
    rows = get_feedback_for(store, pass_id=pass_id, kind=kind)
    if not rows:
        return rec, None
    latest = max(rows, key=lambda r: r.get("last_at") or "")
    hidden, reason = _is_hidden(latest, as_of)
    if hidden:
        return None, reason
    out = dict(rec)
    if latest.get("last_action") == "edited" and latest.get("edited_value"):
        out["edited"] = True
        out["edited_value"] = latest["edited_value"]
        out["suggestion_original"] = rec.get("suggestion")
        out["suggestion"] = latest["edited_value"]
    return out, None


def apply_to_recommendations(store, recs: list[dict[str, Any]], *, as_of: date):
    """개인화 설정과 거절 이력을 반영해 (보여 줄 것, 숨긴 것) 으로 나눈다."""
    if not personalization_active(store):
        hidden = [{**r, "hidden_reason": "personalization_paused"} for r in recs]
        return [], hidden
    shown: list[dict[str, Any]] = []
    hidden: list[dict[str, Any]] = []
    for r in recs:
        kept, reason = filter_recommendation(store, r, as_of=as_of)
        if kept is None:
            hidden.append({**r, "hidden_reason": reason})
        else:
            shown.append(kept)
    return shown, hidden


# ---------------------------------------------------------------- 개인화 중단·복구


def personalization_setting(store) -> dict[str, Any]:
    hit = store.get_doc(SETTING, "me")
    if hit is None:
        return {"enabled": True, "updated_at": None, "history": []}
    return dict(hit[1])


def personalization_active(store) -> bool:
    return bool(personalization_setting(store).get("enabled", True))


def set_personalization(store, enabled: bool, *, at: datetime | None = None) -> dict[str, Any]:
    at = at or now_kst()
    with store.lock:
        cur = personalization_setting(store)
        if bool(cur.get("enabled", True)) == bool(enabled):
            return cur
        body = {
            "enabled": bool(enabled),
            "updated_at": _iso(at),
            "history": [
                *(cur.get("history") or []),
                {
                    "at": _iso(at),
                    "enabled": bool(enabled),
                    "action": "resume" if enabled else "pause",
                },
            ][-20:],
        }
        store.put_doc(SETTING, "me", body)
        return body


# ---------------------------------------------------------------- 현재 확인 사실 우선


def resolve_preferences(store, pass_) -> dict[str, Any]:
    """과거의 확인된 선호보다 현재 확인된 사실(해결 기록·환불 확인)을 먼저 본다."""
    fact_goal: str | None = None
    fact_reason: str | None = None
    for r in pass_.resolutions:
        if r.kind is ResolutionKind.REFUND_RECEIVED and r.settles_all:
            fact_goal, fact_reason = "want_to_end", "환불을 다 받아 해결된 이용권이에요"
        elif r.kind is ResolutionKind.SUCCESSOR_ACCEPTED:
            fact_goal, fact_reason = "continue_using", "승계 업체에서 계속 이용하기로 했어요"
    if pass_.is_settled() and fact_goal is None:
        fact_goal, fact_reason = "want_to_end", "이용권 문제 전체가 해결됐어요"

    pref_goal, pref_confirmed = None, False
    try:
        prof = personal.get_profile(store)
    except Exception:  # noqa: BLE001
        prof = {}
    for pref in prof.get("preferences") or []:
        ref = pref.get("ref") or {}
        if (
            ref.get("kind") == "pass"
            and ref.get("ref_id") == pass_.pass_id
            and pref.get("confirmed_at")
        ):
            pref_goal, pref_confirmed = pref.get("goal"), True
            break

    if fact_goal is not None and pref_confirmed and pref_goal != fact_goal:
        return {
            "effective_goal": fact_goal,
            "source": "current_fact",
            "confirmed": True,
            "reason": (
                f"{fact_reason}. 예전에 확인한 선호({pref_goal})보다 현재 확인된 사실을 먼저 봐요"
            ),
            "superseded_preference": pref_goal,
        }
    if fact_goal is not None:
        return {
            "effective_goal": fact_goal,
            "source": "current_fact",
            "confirmed": True,
            "reason": fact_reason,
            "superseded_preference": None,
        }
    if pref_goal is not None:
        return {
            "effective_goal": pref_goal,
            "source": "confirmed_preference",
            "confirmed": True,
            "reason": "사용자가 직접 확인한 선호예요",
            "superseded_preference": None,
        }
    return {
        "effective_goal": None,
        "source": "none",
        "confirmed": False,
        "reason": "확인된 목표·선호가 없어 추천하지 않아요",
        "superseded_preference": None,
    }


def preference_change_impact(
    store, pass_id: str, *, old_goal: str | None, new_goal: str | None, as_of: date | None = None
) -> dict[str, Any]:
    """확인된 선호가 바뀌면 이 이용권의 계획에서 무엇이 달라지는지 계산한다."""
    as_of = as_of or now_kst().date()
    p = store.get_pass(pass_id)
    if p is None:
        raise FeedbackError(404, "pass_not_found", f"이용권 없음: {pass_id}")
    changed = old_goal != new_goal
    affected: list[dict[str, Any]] = []
    if changed and new_goal == "want_to_end":
        affected = [
            {
                "part": "recommendation",
                "detail": "추천이 '계속 이용(휴회·연장)' 대신 '환불·양도' 비교로 바뀌어요",
            },
            {"part": "alternatives_order", "detail": "환불·양도 대안을 먼저 보여 줘요"},
        ]
    elif changed and new_goal == "continue_using":
        affected = [
            {"part": "recommendation", "detail": "추천이 '환불' 대신 '휴회·연장' 비교로 바뀌어요"},
            {"part": "alternatives_order", "detail": "휴회·연장 대안을 먼저 보여 줘요"},
        ]
    return {
        "pass_id": pass_id,
        "as_of": as_of.isoformat(),
        "old_goal": old_goal,
        "new_goal": new_goal,
        "changed": changed,
        "affected": affected,
        # 선호 자체는 사용자가 고른 값이라 계획은 다음 계산에서 반영
        "applied_automatically": False,
    }


# ---------------------------------------------------------------- 기억 수정·삭제 (기존 API 재사용)


def list_personal_memories(store, *, pass_id: str | None = None) -> list[dict[str, Any]]:
    mems = personal.list_memories(store, pass_id=pass_id)
    return [m.model_dump(mode="json") for m in mems]


def edit_memory(store, memory_id: str, content: str) -> dict[str, Any]:
    mem = personal.update_memory(store, memory_id, {"content": content})
    return mem.model_dump(mode="json")


def delete_memory(store, memory_id: str) -> bool:
    return personal.delete_memory(store, memory_id)


def feedback_summary(store) -> dict[str, Any]:
    rows = _records(store)
    counts = {"accepted": 0, "rejected": 0, "edited": 0}
    for r in rows:
        for h in r.get("history") or []:
            if h.get("action") in counts:
                counts[h["action"]] += 1
    return {
        "total_recommendations": len(rows),
        "actions": counts,
        "personalization_enabled": personalization_active(store),
        "items": sorted(rows, key=lambda r: r.get("updated_at") or "", reverse=True),
    }


__all__ = [
    "ACTIONS",
    "COOLDOWN_DAYS_LADDER",
    "FEEDBACK",
    "FeedbackError",
    "SETTING",
    "apply_to_recommendations",
    "delete_memory",
    "edit_memory",
    "feedback_summary",
    "filter_recommendation",
    "fingerprint",
    "get_feedback_for",
    "list_personal_memories",
    "personalization_active",
    "personalization_setting",
    "preference_change_impact",
    "record_feedback",
    "resolve_preferences",
    "set_personalization",
]

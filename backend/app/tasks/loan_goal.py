"""차용 장기 목표 (05-07): '빌려준 돈을 끝까지 받기'를 맡기고 상환 완료까지 추적한다.

단계: 약속 조건 확인 → 확인된 목표·알림 → 상환 추적(부분 상환·기한 변경 재계획) → 완료 확인.
- 원장·잔액·완료 판정은 차용 서비스(app.loans.service)가 계산한 값만 쓴다(증빙 확인된 상환만)
- 상환 기한·조건 버전이 바뀌면 계획 버전을 올린다. 부분 상환은 남은 금액을 기록하고 계속 추적
- 완료(서버가 completed로 확인)되면 더 추적·알림하지 않는다. 취소하면 아무것도 하지 않는다
- 상대에게 보내는 문구는 기존 차용 결과물 승인 경로로만(여기서 보내지 않음). 모델 호출 없음
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.approval.store import VersionConflict

KIND = "loan_goal"
FINAL = ("completed", "cancelled")
PLAN = ("confirm_terms", "check_preferences", "track_repayment", "verify_completion")
TITLES = {
    "confirm_terms": "약속 조건 확인",
    "check_preferences": "목표·알림 확인",
    "track_repayment": "상환 추적",
    "verify_completion": "상환 완료 확인",
}


class LoanGoalError(Exception):
    def __init__(self, code: str, detail: str, status: int = 409) -> None:
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _steps() -> list[dict]:
    return [{"kind": k, "title": TITLES[k], "status": "pending", "result": {}} for k in PLAN]


def get(store, goal_id: str) -> tuple[int, dict] | None:
    return store.get_doc(KIND, goal_id)


def list_all(store) -> list[dict]:
    return [b for _, _, b in store.list_docs(KIND)]


def create(store, loan_id: str, *, now: datetime) -> dict:
    from app.loans import service as loans

    with store.lock:
        try:
            loans.get_loan(store, loan_id)
        except loans.LoanError as e:
            raise LoanGoalError("loan_not_found", "차용 약속을 찾지 못했어요", 404) from e
        for g in list_all(store):
            if g["loan_id"] == loan_id and g["status"] not in FINAL:
                return g  # 같은 약속에 진행 중인 목표는 하나
        goal = {
            "goal_id": f"lgoal-{uuid.uuid4().hex[:12]}",
            "loan_id": loan_id,
            "title": "빌려준 돈 끝까지 받기",
            "status": "running",
            "plan_version": 1,
            "steps": _steps(),
            "history": [{"at": _iso(now), "message": "할 일을 나눠 계획을 세웠어요"}],
            "replan_reasons": [],
            "observed": None,
            "created_at": _iso(now),
            "updated_at": _iso(now),
        }
        store.put_doc(KIND, goal["goal_id"], goal, expected_version=0)
    return advance(store, goal["goal_id"], now=now)


def _observe(store, loan_id: str) -> dict:
    from app.loans import service as loans

    loan = loans.get_loan(store, loan_id)
    pref = loans.get_pref(store, loan_id)
    return {
        "status": str(loan.status.value if hasattr(loan.status, "value") else loan.status),
        "principal": loan.principal,
        "due_on": loan.due_on.isoformat() if loan.due_on else None,
        "terms_version": loan.terms_version,
        "balance": loans.balance(loan),
        "confirmed_repayments": sum(
            1 for r in loan.repayments if str(getattr(r.status, "value", r.status)) == "confirmed"
        ),
        "goal": str(pref.goal) if pref and pref.goal and pref.confirmed_at else None,
        "reminder": loans._pref_view(pref)["reminder"],
    }


def _log(goal: dict, now: datetime, message: str) -> None:
    goal["history"] = (goal["history"] + [{"at": _iso(now), "message": message}])[-50:]


def advance(store, goal_id: str, *, now: datetime) -> dict:
    with store.lock:
        hit = get(store, goal_id)
        if hit is None:
            raise LoanGoalError("goal_not_found", "맡긴 일을 찾지 못했어요", 404)
        version, goal = hit
        if goal["status"] in FINAL:
            return goal
        obs = _observe(store, goal["loan_id"])
        prev = goal.get("observed")
        if prev == obs and goal["status"] not in ("running",):
            return goal  # 같은 관측 → 아무것도 다시 하지 않음
        if prev and (prev["due_on"], prev["terms_version"]) != (
            obs["due_on"],
            obs["terms_version"],
        ):
            goal["plan_version"] += 1
            reason = f"상환 조건이 바뀌었어요 (기한 {prev['due_on']} → {obs['due_on']})"
            goal["replan_reasons"].append(
                {"at": _iso(now), "version": goal["plan_version"], "reason": reason}
            )
            _log(goal, now, f"계획을 바꿨어요: {reason}")
            for s in goal["steps"]:
                if s["kind"] in ("track_repayment", "verify_completion"):
                    s.update(status="pending", result={})
        if (
            prev
            and obs["balance"] is not None
            and prev.get("balance") not in (None, obs["balance"])
        ):
            _log(goal, now, f"상환 확인 — 남은 금액 {obs['balance']:,}원")
        steps = {s["kind"]: s for s in goal["steps"]}
        status = "running"
        if obs["principal"] in (None, 0) or not obs["due_on"]:
            steps["confirm_terms"].update(
                status="blocked", result={"need": "원금과 상환일을 먼저 확인해 주세요"}
            )
            status = "on_hold"
        else:
            steps["confirm_terms"].update(
                status="done", result={"principal": obs["principal"], "due_on": obs["due_on"]}
            )
            steps["check_preferences"].update(
                status="done",
                result={
                    "goal": obs["goal"],
                    "reminder": obs["reminder"],
                    "note": None if obs["goal"] else "목표를 고르지 않아 추천은 만들지 않아요",
                },
            )
            if obs["status"] == "completed":
                steps["track_repayment"].update(status="done", result={"balance": 0})
                steps["verify_completion"].update(
                    status="done", result={"confirmed_repayments": obs["confirmed_repayments"]}
                )
                status = "completed"
            elif obs["status"] == "cancelled":
                status = "cancelled"
            elif obs["balance"] == 0:
                # 잔액 0이어도 양측 확인 전에는 완료가 아니다 (서버 완료 판정만 믿음)
                steps["track_repayment"].update(status="done", result={"balance": 0})
                steps["verify_completion"].update(
                    status="waiting_external",
                    result={"need": "양측이 같은 상환 기록을 확인해야 완료예요"},
                )
                status = "waiting_external"
            else:
                partial = (
                    obs["balance"] is not None
                    and obs["principal"]
                    and obs["balance"] < obs["principal"]
                )
                steps["track_repayment"].update(
                    status="waiting_external",
                    result={
                        "balance": obs["balance"],
                        "due_on": obs["due_on"],
                        "partial": bool(partial),
                    },
                )
                status = "partial" if partial else "waiting_external"
        goal["status"] = status
        goal["next_check_on"] = None if status in FINAL else obs["due_on"]
        if status == "completed":
            goal["completed_at"] = _iso(now)
            _log(goal, now, "상환 완료를 확인했어요. 이 일은 끝났어요")
        goal["observed"] = obs
        goal["updated_at"] = _iso(now)
        try:
            store.put_doc(KIND, goal_id, goal, expected_version=version)
        except VersionConflict:
            return get(store, goal_id)[1]
        return goal


def cancel(store, goal_id: str, *, now: datetime) -> dict:
    with store.lock:
        hit = get(store, goal_id)
        if hit is None:
            raise LoanGoalError("goal_not_found", "맡긴 일을 찾지 못했어요", 404)
        version, goal = hit
        if goal["status"] in FINAL:
            raise LoanGoalError("goal_finished", "이미 끝난 일이에요")
        goal["status"] = "cancelled"
        goal["next_check_on"] = None
        _log(goal, now, "맡긴 일을 취소했어요. 더 추적하지 않아요")
        goal["updated_at"] = _iso(now)
        store.put_doc(KIND, goal_id, goal, expected_version=version)
        return goal


def advance_all(store, *, as_of: datetime) -> dict:
    moved = 0
    for g in list_all(store):
        if g["status"] in FINAL:
            continue
        before = (g["status"], g["plan_version"])
        out = advance(store, g["goal_id"], now=as_of)
        moved += int((out["status"], out["plan_version"]) != before)
    return {"loan_goals_changed": moved}


def view(goal: dict) -> dict:
    out = {k: v for k, v in goal.items() if k != "observed"}
    out["progress"] = {
        "done": sum(s["status"] == "done" for s in goal["steps"]),
        "total": len(goal["steps"]),
    }
    blocked = next((s for s in goal["steps"] if s["status"] == "blocked"), None)
    out["needs_user_confirmation"] = goal["status"] == "on_hold"
    if goal["status"] == "on_hold":
        need = (blocked or {}).get("result", {}).get("need") or "약속 조건을 확인해 주세요"
        out["next_action"] = {
            "kind": "resolve_blocker",
            "label": str(need),
            "loan_id": goal.get("loan_id"),
            "step_id": (blocked or {}).get("kind"),
            "href": f"/loans/{goal['loan_id']}" if goal.get("loan_id") else None,
        }
    else:
        out["next_action"] = None
    return out


def as_api_error(e: LoanGoalError) -> tuple[int, dict[str, Any]]:
    return e.status, {"error": e.code, "detail": e.detail}

"""N02 AI 성과·업무 감소 측정 — 실측 카운터와 관측 표본만 집계한다.

- 표본(impact_sample)은 source="observed" 인 실사용 기록만 받는다. 합성(synthetic)은 422로 거절한다.
- 표본이 없으면 수치를 만들어 보여 주지 않는다: empty_state=true, work_reduction.available=false.
- 자동 카운터는 저장소에 실제로 쌓인 목표·도구 호출·요청서에서 센 값만 반환한다.
  '절약한 시간/클릭' 같은 환산 주장은 두 팔(manual·assisted) 표본이 모두 있을 때만 계산한다.
"""

from __future__ import annotations

import statistics
from datetime import datetime
from typing import Any

from app.approval.store import new_id
from app.approval.store import now as _now

SAMPLE = "impact_sample"
ARMS = ("manual", "assisted")
OUTCOMES = ("completed", "abandoned")


class ImpactError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def _parse_aware(value: Any, name: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value)
        except ValueError as e:
            raise ImpactError(422, "invalid_sample", f"{name} 형식이 올바르지 않아요") from e
    else:
        raise ImpactError(422, "invalid_sample", f"{name}이(가) 필요해요")
    if dt.tzinfo is None:
        raise ImpactError(422, "invalid_sample", f"{name}에는 시간대가 있어야 해요")
    return dt


def validate_sample(body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ImpactError(422, "invalid_sample", "표본 본문이 올바르지 않아요")
    source = body.get("source", "observed")
    if source != "observed":
        raise ImpactError(
            422,
            "synthetic_not_accepted",
            "합성·추정 표본은 실사용 성과로 넣을 수 없어요 (source=observed 만 허용)",
        )
    task = str(body.get("task") or body.get("task_kind") or "").strip()
    if not task or len(task) > 120:
        raise ImpactError(422, "invalid_sample", "task(어떤 일인지)는 1~120자로 적어 주세요")
    arm = body.get("arm")
    if arm not in ARMS:
        raise ImpactError(422, "invalid_sample", "arm은 manual 또는 assisted 여야 해요")
    outcome = body.get("outcome", "completed")
    if outcome not in OUTCOMES:
        raise ImpactError(422, "invalid_sample", "outcome은 completed 또는 abandoned 여야 해요")
    started = _parse_aware(body.get("started_at"), "started_at")
    completed = _parse_aware(body.get("completed_at"), "completed_at")
    if completed < started:
        raise ImpactError(422, "invalid_sample", "completed_at이 started_at보다 빨라요")
    duration_s = int((completed - started).total_seconds())
    if duration_s > 30 * 24 * 3600:
        raise ImpactError(422, "invalid_sample", "표본 기간이 30일을 넘어요")
    errors = body.get("errors", 0)
    clicks = body.get("user_clicks", body.get("clicks", 0))
    for label, v in (("errors", errors), ("user_clicks", clicks)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 1_000_000:
            raise ImpactError(422, "invalid_sample", f"{label}는 0 이상의 정수여야 해요")
    return {
        "sample_id": str(body.get("sample_id") or new_id("imp")),
        "task": task,
        "arm": arm,
        "outcome": outcome,
        "source": "observed",
        "started_at": started.isoformat(),
        "completed_at": completed.isoformat(),
        "duration_s": duration_s,
        "errors": errors,
        "user_clicks": clicks,
        "note": str(body.get("note") or "")[:300],
        "recorded_at": _now().isoformat(),
    }


def add_sample(store, body: dict[str, Any]) -> dict[str, Any]:
    sample = validate_sample(body)
    with store.lock:
        store.put_doc(SAMPLE, sample["sample_id"], sample, expected_version=0)
    return sample


def list_samples(store) -> list[dict[str, Any]]:
    rows = [body for _id, _v, body in store.list_docs(SAMPLE)]
    return sorted(rows, key=lambda r: r.get("started_at", ""))


def _aggregate_arm(rows: list[dict[str, Any]]) -> dict[str, Any]:
    durations = [r["duration_s"] for r in rows]
    errors = [r["errors"] for r in rows]
    clicks = [r["user_clicks"] for r in rows]
    completed = sum(1 for r in rows if r["outcome"] == "completed")
    return {
        "n": len(rows),
        "completed_n": completed,
        "completion_rate": round(completed / len(rows), 3),
        "mean_duration_s": round(statistics.mean(durations), 1),
        "median_duration_s": round(statistics.median(durations), 1),
        "total_errors": sum(errors),
        "mean_errors": round(statistics.mean(errors), 2),
        "total_user_clicks": sum(clicks),
        "mean_user_clicks": round(statistics.mean(clicks), 1),
    }


def ai_observed(store) -> dict[str, Any]:
    """저장소에 실제로 쌓인 목표·도구 실행에서 센 카운터 (환산·추정 없음)."""
    from app.tasks import lifecycle as lc
    from app.tasks import loan_goal as lg

    goals = lc.list_goals(store)
    loans = lg.list_all(store)
    steps_done = 0
    tool_calls = 0
    tool_success = 0
    tool_failures = 0
    replans = 0
    draft_ids: set[str] = set()
    for g in goals:
        for s in g.get("steps", []):
            if s.get("status") in ("done", "skipped"):
                steps_done += 1
            for a in s.get("evidence", []):
                if isinstance(a, dict) and "tool" in a and "ok" in a:
                    tool_calls += 1
                    tool_success += int(a.get("ok") is True)
                    tool_failures += int(a.get("ok") is not True)
        replans += len(g.get("replan_reasons") or [])
        for did in (g.get("approval") or {}).get("draft_ids") or []:
            draft_ids.add(did)
    for lg_item in loans:
        for s in lg_item.get("steps", []):
            if s.get("status") in ("done", "skipped"):
                steps_done += 1
    tracked = len(goals) + len(loans)
    completed = sum(1 for g in goals if g.get("status") == "completed") + sum(
        1 for g in loans if g.get("status") == "completed"
    )
    outbox_count = len(store.list_outbox())
    return {
        "has_data": tracked > 0,
        "tasks_tracked": tracked,
        "tasks_completed": completed,
        "steps_done": steps_done,
        "tool_calls": tool_calls,
        "tool_success": tool_success,
        "tool_failures": tool_failures,
        "replans": replans,
        "drafts_prepared": len(draft_ids),
        "mock_outbox_items": outbox_count,
        "source": "stored_goals_observed",
    }


def _work_reduction(arms: dict[str, dict[str, Any]], counts: dict[str, int]) -> dict[str, Any]:
    manual, assisted = arms.get("manual"), arms.get("assisted")
    if not manual or not assisted:
        return {
            "available": False,
            "reason": "manual과 assisted 두 팔의 실측 표본이 모두 있어야 비교해요",
            "sample_counts": counts,
        }
    return {
        "available": True,
        "sample_counts": counts,
        "manual_n": manual["n"],
        "assisted_n": assisted["n"],
        "duration_diff_s": round(manual["mean_duration_s"] - assisted["mean_duration_s"], 1),
        "errors_diff_mean": round(manual["mean_errors"] - assisted["mean_errors"], 2),
        "clicks_diff_mean": round(manual["mean_user_clicks"] - assisted["mean_user_clicks"], 1),
        "completion_rate_diff": round(manual["completion_rate"] - assisted["completion_rate"], 3),
        "note": "표본 수가 적으면 차이를 성과로 단정하지 말고 표본 수와 함께 읽어 주세요",
    }


def summary(store) -> dict[str, Any]:
    samples = list_samples(store)
    counts = {arm: sum(1 for s in samples if s.get("arm") == arm) for arm in ARMS}
    arms: dict[str, dict[str, Any]] = {}
    for arm in ARMS:
        rows = [s for s in samples if s.get("arm") == arm]
        if rows:
            arms[arm] = _aggregate_arm(rows)
    observed = ai_observed(store)
    empty = not samples and not observed["has_data"]
    return {
        "mode": "observed_only",
        "generated_at": _now().isoformat(),
        "has_data": not empty,
        "empty_state": empty,
        "message": (
            "아직 실사용 측정 데이터가 없어요. 표본이나 맡긴 일이 쌓이면 실측만 집계해 보여 드려요"
            if empty
            else "실측 기록만 집계했어요"
        ),
        "samples": {
            "total": len(samples),
            "sample_counts": counts,
            "by_arm": arms,
        },
        "ai_observed": observed,
        "work_reduction": _work_reduction(arms, counts),
        "claimed_savings": None,
        "note": "합성·추정 표본은 받지 않아요. 실사용 데이터가 없으면 수치를 비워 둡니다",
    }

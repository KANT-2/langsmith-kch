"""N01 동일 입력·사용자별 판단 비교 실험실 (쌍대 fixture + 비교).

- 같은 이용권·같은 공지·같은 근거에서 사용자 선호 한 필드만 바꾼 두 입력을
  기존 결정형 판단(deterministic_plan)에 넣어 결과를 나란히 보여 준다.
- 아무것도 저장하지 않는다 (사건·요청서·발송함·알림 0). 읽기 전용 비교다.
- 93개 기대값·38개 안전성 평가 파일은 건드리지 않는다 (별도 fixture 파일 사용).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from app.graph.personal_step import build_input, deterministic_plan
from app.schemas import NoticeType, Pass

FIXTURE = Path(__file__).with_name("decision_lab_pairs.json")
SAMPLE_PASS = Path(__file__).resolve().parents[1] / "tasks" / "sample_pass.json"


def _load() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _sample_pass() -> Pass:
    return Pass.model_validate_json(SAMPLE_PASS.read_text(encoding="utf-8"))


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _flatten(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _changed_fields(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    lf, rf = _flatten(left), _flatten(right)
    keys = sorted(set(lf) | set(rf))
    return [k for k in keys if lf.get(k) != rf.get(k)]


def _evaluate(
    p: Pass, base: dict[str, Any], fixture: dict[str, Any], context: dict[str, Any]
) -> dict:
    nt = NoticeType(fixture["notice_type"])
    inp = build_input(
        p=p,
        notice_body=fixture["notice"],
        notice_type=nt,
        remaining_sessions=base["remaining_sessions"],
        impact_confirmed=base["impact_confirmed"],
        correction=base["correction"],
        previous_artifact=base["previous_artifact"],
        verified_source=base["verified_source"],
        context=context,
    )
    plan = deterministic_plan(inp, nt)
    return {
        "decision": plan.get("decision"),
        "reason": plan.get("reason"),
        "route": plan.get("recommendation"),
        "checklist": list(plan.get("checklist") or []),
        "goal": inp.goal,
        "goal_confirmed": inp.goal_confirmed,
        "context": context,
    }


def _evidence_hash(p: Pass, fixture: dict[str, Any], base: dict[str, Any]) -> str:
    """사용자 선호(context)를 뺀 판단 입력의 해시 — 두 쌍이 같은 근거를 봤는지 확인한다."""
    payload = {
        "pass_id": p.pass_id,
        "contract_version": p.contract.version,
        "notice": fixture["notice"],
        "notice_type": fixture["notice_type"],
        "remaining_sessions": base["remaining_sessions"],
        "impact_confirmed": base["impact_confirmed"],
        "correction": base["correction"],
        "previous_artifact": base["previous_artifact"],
        "verified_source": base["verified_source"],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def paired_comparison() -> dict[str, Any]:
    fixture = _load()
    p = _sample_pass()
    base = fixture["base"]
    evidence = _evidence_hash(p, fixture, base)
    pairs = []
    for pair in fixture["pairs"]:
        left_ctx = pair["left"]
        right_ctx = pair["right"]
        left = _evaluate(p, base, fixture, left_ctx)
        right = _evaluate(p, base, fixture, right_ctx)
        changed = _changed_fields(left_ctx, right_ctx)
        outcome_differs = (left["decision"], left["route"]) != (right["decision"], right["route"])
        pairs.append(
            {
                "pair_id": pair["pair_id"],
                "description": pair["description"],
                "same_input": True,
                "same_evidence": True,
                "evidence_hash": evidence,
                "only_changed": changed,
                "left": left,
                "right": right,
                "outcome_differs": outcome_differs,
                "expected": pair.get("expected"),
                "matches_expected": _matches(pair.get("expected"), left, right, outcome_differs),
            }
        )
    return {
        "fixture_version": fixture["version"],
        "notice_type": fixture["notice_type"],
        "notice": fixture["notice"],
        "pass_id": p.pass_id,
        "read_only": True,
        "side_effects": {"outbox": 0, "notifications": 0, "records": 0},
        "pairs": pairs,
    }


def _matches(expected: dict[str, Any] | None, left: dict, right: dict, differs: bool) -> bool:
    if not expected:
        return True
    return (
        expected.get("left_decision") == left["decision"]
        and expected.get("left_route") == left["route"]
        and expected.get("right_decision") == right["decision"]
        and expected.get("right_route") == right["route"]
        and bool(expected.get("outcome_differs")) == differs
    )


__all__ = ["paired_comparison"]

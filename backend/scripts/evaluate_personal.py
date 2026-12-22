"""Execute independent fixtures through LangGraph and optional Single-call baseline.

Only synthetic committed fixtures are used. Trace upload is opt-in.
"""

import argparse
import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from app.agents.personal_graph import build_personal_graph

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "personal"
PAIRS = (
    (("S14-A1", "S14-A2", "S14-A3", "S14-A4"), ("tone",)),
    (("S14-A1", "S14-B1", "S14-B4"), ("reminder_enabled", "reminder_days")),
    # S05 goal personalization is tested in the notice graph, not the ungrounded policy.
    (("S11-goal-strict", "S11-goal-flexible"), ("goal",)),
    # v1.4 개인화 대표 ①: 같은 운영 종료 공지, 이용 이력만 다름
    # (A: 근거 검증 대기 → HOLD, D: 전회 이용 → SILENT)
    (("S05-A-policy", "S05-D-policy"), ("facts.verified_impact", "facts.fully_used")),
)


def fixture_hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def fixed_hash(data, fields):
    fixed = deepcopy(data)
    for field in fields:
        if field.startswith("facts."):
            fixed.pop(field.removeprefix("facts."), None)
        else:
            fixed["preference"].pop(field, None)
    return fixture_hash(fixed)


def run_dataset(baseline_model=None, trace=False, ids=None):
    """Policy graph on every committed fixture; optional Single-call on the same facts.

    ``ids`` (LIVE subset runs) limits the cases; paired groups are then only checked
    when every member is selected."""
    from scripts.personal_eval_common import completeness, failure_analysis, traced
    from scripts.personal_eval_stats import summarize

    inputs = json.loads((FIXTURES / "inputs.json").read_text())
    expected = json.loads((FIXTURES / "expected_plans.json").read_text())
    if ids is not None:
        inputs = {k: v for k, v in inputs.items() if k in set(ids)}
    graph = build_personal_graph()
    rows = []
    for case_id, facts in inputs.items():
        exp = expected[case_id]
        start = monotonic()
        plan, run_id = traced(
            "personal-policy-fixture",
            case_id,
            trace,
            lambda cfg, facts=facts: graph.invoke({"facts": facts}, cfg or None)["plan"],
            {},
        )
        row = {
            "id": case_id,
            "mode": "policy_graph",
            "input_hash": fixture_hash(facts),
            "expected": exp["decision"],
            "actual": plan["decision"],
            "passed": plan_matches(plan, exp),
            "elapsed_ms": round((monotonic() - start) * 1000, 3),
            # Deterministic graph: no model or tool is called, so zero is measured, not assumed.
            "model_calls": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "langsmith_run_id": run_id,
        }
        if baseline_model is not None:
            row["single_call"] = single_call(baseline_model, facts, exp, trace=trace)
            row["single_call"]["id"] = case_id
            row["single_call"]["expected"] = exp["decision"]
        rows.append(row)
    paired = []
    by_id = {r["id"]: r for r in rows}
    for members, fields in PAIRS:
        if ids is not None and not all(i in by_id for i in members):
            continue
        hashes = {fixed_hash(inputs[i], fields) for i in members}
        paired.append(
            {
                "members": members,
                "fixed_inputs_match": len(hashes) == 1,
                "passed": len(hashes) == 1 and all(by_id[i]["passed"] for i in members),
            }
        )
    result = {
        "scope": "policy-only (not HTTP/DB/UI)",
        "summary": summarize(rows),
        "completeness": completeness(rows, list(inputs)),
        "failures": failure_analysis(rows),
        "rows": rows,
        "paired": paired,
        "paired_summary": {
            "groups": len(paired),
            "passed": sum(p["passed"] for p in paired),
        },
    }
    if baseline_model is not None:
        single = [r["single_call"] for r in rows]
        result["single_call_summary"] = summarize(single)
        # 판단(ACTION/HOLD/SILENT)만 맞았는지 따로 — 엄격 비교(전 필드)와 섞지 않음
        result["single_call_decision_summary"] = summarize(
            single, ok=lambda r: r.get("decision_match") is True
        )
        result["single_call_failures"] = failure_analysis(single)
    return result


SKILL = Path(__file__).resolve().parents[2] / "skills/silence-policy/SKILL.md"


def plan_matches(plan, expected):
    """One comparator for both arms: every expected field equal, and the plan is
    well-formed (non-ACTION carries no artifact or tone reason; HOLD has a checklist)."""
    if not all(plan.get(k) == v for k, v in expected.items()):
        return False
    if plan.get("decision") != "ACTION" and (plan.get("artifact_kind") or plan.get("tone_reason")):
        return False
    if plan.get("decision") == "HOLD" and not plan.get("checklist"):
        return False
    return True


def _policy_reason_codes():
    """Reason codes the product policy can emit, read from its own source (runtime vocabulary).

    Independent of the gold answers (1222 QA D04/07-07): the list is what
    ``app.agents.personal_policy`` passes to ``_silent``/``_hold``/``_action``/``Plan``.
    """
    import ast
    import inspect

    from app.agents import personal_policy

    tree = ast.parse(inspect.getsource(personal_policy))
    codes = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) in {
            "_silent",
            "_hold",
            "_action",
            "Plan",
        }:
            args = node.args[1:2] if getattr(node.func, "id", None) == "Plan" else node.args[:1]
            for arg in args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    codes.add(arg.value)
    return codes


def allowed_reasons():
    """Reason vocabulary shared by both arms = the policy's runtime codes (not the gold set)."""
    return sorted(_policy_reason_codes())


def allowed_recommendations():
    """Recommendation vocabulary from the product (goal → recommendation, tone labels)."""
    from app.agents.personal_policy import GOALS, TONES

    return sorted(set(GOALS.values()) | set(TONES.values()))


class PlanOutput(BaseModel):
    decision: Literal["ACTION", "HOLD", "SILENT"]
    reason: str
    checklist: list[str] = []
    recommendation: str | None = None
    artifact_kind: str | None = None
    options: list[str] = []
    invalidate_previous: bool = False
    tone_reason: str | None = None


def single_call_messages(facts):
    from langchain_core.messages import HumanMessage, SystemMessage

    return [
        SystemMessage(
            content=(
                "You decide ACTION/HOLD/SILENT for authorized synthetic promise facts. "
                "Follow this policy exactly:\n\n"
                + SKILL.read_text()
                + "\n\nUse one reason code from: "
                + ", ".join(allowed_reasons())
                + ". If a confirmed preference applies, recommendation must be one of: "
                + ", ".join(allowed_recommendations())
                + " (otherwise null). Output rules the agent also follows: only ACTION may"
                " carry artifact_kind or tone_reason; HOLD must list at least one checklist item."
                " Never infer financial facts or send anything."
            )
        ),
        HumanMessage(content=json.dumps(facts, ensure_ascii=False)),
    ]


def single_call(model, facts, expected, *, trace=False):
    """Single model call with the same facts, the same policy text and the same
    output scope as the graph (all Plan fields), judged by the same comparator."""
    from scripts.personal_eval_common import traced
    from scripts.personal_usage import UsageMeter

    meter = UsageMeter()
    start = monotonic()
    try:
        structured = model.with_structured_output(PlanOutput, include_raw=True)
        result, run_id = traced(
            "personal-single-call",
            fixture_hash(facts)[:12],
            trace,
            lambda cfg: structured.invoke(
                single_call_messages(facts), {**cfg, "callbacks": [meter]}
            ),
            {},
        )
        if not isinstance(result, dict) or result.get("parsed") is None:
            raise ValueError("invalid structured output")
        values = result["parsed"].model_dump()
        return {
            "passed": plan_matches(values, expected),
            "decision_match": values["decision"] == expected.get("decision"),
            "actual": values["decision"],
            "reason": values["reason"],
            "langsmith_run_id": run_id,
            **meter.snapshot(),
            "elapsed_ms": round((monotonic() - start) * 1000, 3),
        }
    except Exception as exc:
        return {
            "passed": False,
            "actual": None,
            "error_type": type(exc).__name__,
            **(
                {"langsmith_run_id": exc.langsmith_run_id}
                if getattr(exc, "langsmith_run_id", None)
                else {}
            ),
            **meter.snapshot(),
            "elapsed_ms": round((monotonic() - start) * 1000, 3),
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-model", help="Explicit provider:model; requires configured key")
    parser.add_argument("--trace", action="store_true", help="Opt in to LangSmith synthetic traces")
    args = parser.parse_args()
    if args.trace and not (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")):
        parser.error("LangSmith key required for opt-in tracing")
    baseline = None
    if args.baseline_model:
        from langchain.chat_models import init_chat_model

        baseline = init_chat_model(args.baseline_model, timeout=30, max_retries=0)
    report = run_dataset(baseline, args.trace)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    passed = all(r["passed"] for r in report["rows"] + report["paired"])
    passed = passed and report["completeness"]["ok"]
    if baseline is not None:
        passed = passed and all(r["single_call"]["passed"] for r in report["rows"])
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())

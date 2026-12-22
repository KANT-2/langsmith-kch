"""Actual candidate classification against labelled synthetic messages (dev + holdout)."""

import argparse
import json
import os
from time import monotonic

from langchain_core.runnables import RunnableLambda

from app.agents.personal_classifier import classify_with_retry
from scripts.personal_eval_common import completeness, failure_analysis, load_cases, traced
from scripts.personal_eval_stats import group_summary, summarize
from scripts.personal_usage import UsageMeter

SYSTEM_PROMPT_HAS_NO_LABELS = True  # the classifier prompt is fixed; see test for leakage


def selected_cases(split="all", ids=None):
    cases = load_cases("classifier", split)
    return cases if ids is None else [c for c in cases if c["id"] in set(ids)]


def run(model, *, trace=False, split="all", ids=None):
    rows = []
    for case in selected_cases(split, ids):
        start = monotonic()
        meter = UsageMeter()
        row = {
            "id": case["id"],
            "split": case["split"],
            "tags": case.get("tags", []),
            "expected": case["expected"],
        }
        try:
            step = RunnableLambda(lambda text: classify_with_retry(text, model, usage={}))
            result, run_id = traced(
                "personal-classifier",
                case["id"],
                trace,
                lambda cfg, step=step, text=case["text"], meter=meter: step.invoke(
                    text, {**cfg, "callbacks": [meter]}
                ),
                {},
            )
            row.update(
                actual=result.category,
                langsmith_run_id=run_id,
                status="pass" if result.category == case["expected"] else "fail",
            )
        except Exception as exc:
            row.update(status="execution_error", error_type=type(exc).__name__, actual=None)
            if getattr(exc, "langsmith_run_id", None):
                row["langsmith_run_id"] = exc.langsmith_run_id
        row.update(meter.snapshot(), elapsed_ms=round((monotonic() - start) * 1000, 3))
        rows.append(row)
    return rows


def report(rows, *, split="all", ids=None):
    def ok(row):
        return row.get("status") == "pass"

    ids = [c["id"] for c in selected_cases(split, ids)]
    return {
        "scope": "synthetic candidate classification (labels by PM, not real user data)",
        "summary": summarize(rows, ok=ok),
        "by_split": group_summary(rows, "split", ok=ok),
        "by_expected": group_summary(rows, "expected", ok=ok),
        "by_tag": group_summary(rows, "tags", ok=ok),
        "completeness": completeness(rows, ids),
        "failures": failure_analysis(rows),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, help="Configured provider:model")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="all")
    args = parser.parse_args()
    if args.trace and not (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")):
        parser.error("LangSmith key required for opt-in tracing")
    from langchain.chat_models import init_chat_model

    model = init_chat_model(args.model, timeout=30, max_retries=0)
    out = report(run(model, trace=args.trace, split=args.split), split=args.split)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return int(out["summary"]["accuracy"] != 1.0 or not out["completeness"]["ok"])


if __name__ == "__main__":
    raise SystemExit(main())

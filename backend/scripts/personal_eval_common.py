"""Shared evaluation plumbing: fixture splits, tracing, completeness, failure analysis."""

import json
from collections import Counter
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/personal"
SPLITS = {
    "classifier": {"dev": "classification.json", "holdout": "classification_holdout.json"},
    "pipeline": {"dev": "pipeline.json", "holdout": "pipeline_holdout.json"},
}


def load_cases(kind, split):
    files = SPLITS[kind]
    names = list(files.values()) if split == "all" else [files[split]]
    cases = []
    for name in names:
        for case in json.loads((FIXTURES / name).read_text()):
            cases.append({**case, "split": "holdout" if "holdout" in name else "dev"})
    return cases


def traced(name, case_id, trace, fn, config):
    """Run fn(config); with ``trace`` the id is a real LangSmith run id, else None.

    No local placeholder ids are ever produced, so every reported id can be looked
    up in LangSmith.
    """
    if not trace:
        return fn(config), None
    from langsmith import trace as ls_trace
    from langsmith import tracing_context

    with tracing_context(enabled=True):
        with ls_trace(name, inputs={"case_id": case_id}) as run:
            try:
                out = fn(config)
            except Exception as exc:
                # The failed run still exists in LangSmith: keep its id on the error so the
                # row is reported (and verified as a failed run) instead of silently dropped.
                exc.langsmith_run_id = str(run.id)
                raise
            return out, str(run.id)


def completeness(rows, expected_ids, key="id"):
    """Every fixture case exactly once; empty, partial or duplicated runs fail."""
    seen = Counter(r.get(key) for r in rows)
    expected = list(expected_ids)
    missing = [i for i in expected if i not in seen]
    duplicates = sorted(i for i, n in seen.items() if n > 1)
    extra = sorted(str(i) for i in seen if i not in set(expected))
    ok = bool(expected) and not missing and not duplicates and not extra
    return {
        "ok": ok,
        "expected": len(expected),
        "observed": len(rows),
        "missing": missing,
        "duplicates": duplicates,
        "extra": extra,
    }


def failure_analysis(rows, *, expected_key="expected", actual_key="actual"):
    """Confusion pairs and error types for failed rows (pass rows excluded)."""
    failed = [r for r in rows if not (r.get("passed") is True or r.get("status") == "pass")]
    confusion = Counter(
        f"{r.get(expected_key)} -> {r.get(actual_key)}" for r in failed if not r.get("error_type")
    )
    errors = Counter(r["error_type"] for r in failed if r.get("error_type"))
    by_tag = Counter(t for r in failed for t in r.get("tags", []))
    return {
        "failed": len(failed),
        "confusion": dict(confusion.most_common()),
        "error_types": dict(errors.most_common()),
        "failed_by_tag": dict(by_tag.most_common()),
        "failed_ids": [r.get("id") for r in failed],
    }


def synthetic_grounding():
    """Search + selector over the SYNTHETIC corpus (not real law). Labelled in reports."""
    from app.agents.personal_grounding import from_search_results, rules_selector

    rows = json.loads((FIXTURES / "synthetic_corpus.json").read_text())
    evidence, rejected = from_search_results(rows)
    if rejected:
        raise ValueError(f"synthetic corpus rows rejected: {rejected}")

    def search(query):
        return list(evidence)

    return {"search": search, "citation_selector": rules_selector}

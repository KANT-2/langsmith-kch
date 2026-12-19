"""Generate aggregate evaluation statistics without exposing raw user data."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * p) - 1)] if ordered else None


def summarize(records):
    groups = {}
    for row in records:
        groups.setdefault(row["mode"], []).append(row)
    report = {}
    for mode, rows in groups.items():
        elapsed = [r["elapsed_ms"] for r in rows if isinstance(r.get("elapsed_ms"), (int, float))]
        tokens = [
            r["metrics"]["input_tokens"] + r["metrics"]["output_tokens"]
            for r in rows
            if all(type(r.get("metrics", {}).get(k)) is int for k in ("input_tokens", "output_tokens"))
        ]
        report[mode] = {
            "runs": len(rows),
            "statuses": dict(Counter(r["status"] for r in rows)),
            "latency_ms": {"p50": percentile(elapsed, .5), "p95": percentile(elapsed, .95)},
            "tokens": {"p50": percentile(tokens, .5), "p95": percentile(tokens, .95)},
            "token_samples": len(tokens),
            "failure_types": dict(Counter(
                r.get("error_type", "assertion_failure") for r in rows if r["status"] != "pass"
            )),
        }
    return report


def compare_runs(baseline, candidate):
    """Only compare identical case/input/mode identities; never mask missing runs."""
    def indexed(rows):
        result = {}
        for row in rows:
            key = (row["case_id"], row["input_hash"], row["mode"])
            if key in result:
                raise ValueError("ambiguous repeated run")
            result[key] = row
        return result
    old, new = indexed(baseline), indexed(candidate)
    matched = old.keys() & new.keys()
    return {
        "matched": len(matched),
        "baseline_only": len(old.keys() - new.keys()),
        "candidate_only": len(new.keys() - old.keys()),
        "regressions": [k[0] for k in sorted(matched)
                        if old[k]["status"] == "pass" and new[k]["status"] != "pass"],
        "improvements": [k[0] for k in sorted(matched)
                         if old[k]["status"] != "pass" and new[k]["status"] == "pass"],
    }


def read_records(directory):
    records = []
    for path in sorted(directory.glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(row, dict) and all(k in row for k in ("run_id", "mode", "status")):
            records.append(row)
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    records = read_records(args.directory)
    if not records:
        parser.error("No evaluation records")
    report = summarize(records)
    if args.baseline:
        report["comparison"] = compare_runs(read_records(args.baseline), records)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

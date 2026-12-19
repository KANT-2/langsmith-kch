"""Summary statistics for evaluation rows: accuracy, latency percentiles, tokens.

Percentiles use nearest-rank on measured rows only; missing values stay missing
(never imputed), so an unmeasured run reports ``None`` instead of a number.
"""

from math import ceil


def percentile(values, p):
    data = sorted(v for v in values if isinstance(v, (int, float)))
    if not data:
        return None
    rank = max(1, ceil(p / 100 * len(data)))
    return data[rank - 1]


def _total(rows, key):
    values = [r.get(key) for r in rows]
    if not values or any(not isinstance(v, int) for v in values):
        return None
    return sum(values)


def summarize(rows, *, ok=lambda r: r.get("passed") is True):
    n = len(rows)
    passed = sum(1 for r in rows if ok(r))
    errors = sum(1 for r in rows if r.get("error_type") or r.get("status") == "execution_error")
    latencies = [r.get("elapsed_ms") for r in rows]
    return {
        "count": n,
        "passed": passed,
        "accuracy": round(passed / n, 4) if n else None,
        "execution_errors": errors,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "input_tokens": _total(rows, "input_tokens"),
        "output_tokens": _total(rows, "output_tokens"),
    }


def group_summary(rows, key, *, ok):
    groups = {}
    for row in rows:
        values = row.get(key) or ["(none)"]
        for value in values if isinstance(values, list) else [values]:
            groups.setdefault(value, []).append(row)
    return {k: summarize(v, ok=ok) for k, v in sorted(groups.items())}

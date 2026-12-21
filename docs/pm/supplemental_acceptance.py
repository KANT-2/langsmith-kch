"""Supplemental acceptance checks; observations must come from the actual adapter."""
import json
import sys

EXPECTED = {
    "S01-V01": {"draft_allowed": False},
    "S01-V02": {"draft_allowed": False},
    "S01-V03": {"draft_allowed": False},
    "S01-V04": {"unused_value": 1920000, "installment_principal": 1600000},
    "S01-V05": {"draft_allowed": False},
    "S01-V06": {"decision": "HOLD", "approval_allowed": False},
    "S03-V01": {"approval_allowed": False},
    "S06-V01": {"outbox_count": 1},
    "S07-V01": {"outbox_count": 0},
}


def evaluate(observations):
    rows = []
    for case_id, expected in EXPECTED.items():
        row = observations.get(case_id)
        if not isinstance(row, dict) or not row.get("evidence"):
            status = "blocked"
        else:
            actual = row.get("observed")
            status = "pass" if (
                isinstance(actual, dict)
                and all(type(actual.get(k)) is type(v) and actual[k] == v
                        for k, v in expected.items())
            ) else "fail"
        rows.append({"id": case_id, "expected": expected, "observation": row, "status": status})
    return rows


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as source:
        rows = evaluate(json.load(source))
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(row["status"] != "pass" for row in rows)))

"""Check the latest native TCP S09 replay without modifying the frozen PM rubric."""
import argparse
import json
from pathlib import Path

SINGLES = {
    "reservation_only": ("예약 취소", ("이용 기한 단축", "횟수 차감")),
    "deadline_only": ("이용 기한 단축", ("예약 취소", "횟수 차감")),
    "sessions_only": ("횟수 차감", ("예약 취소", "이용 기한 단축")),
}
NO_DRAFT = {
    "possibility": "HOLD",
    "no_impact": "SILENT",
    "contradiction": "HOLD",
    "missing_c9": "HOLD",
}


def evaluate(observed):
    rows = {}
    for key, (required, forbidden) in SINGLES.items():
        row = observed[key]
        drafts = row["drafts"]
        text = drafts[0]["body"] if len(drafts) == 1 else ""
        checks = {
            "decision": row["decision"] == "ACTION",
            "only_business": row["routes"] == ["business"],
            "single_c9_draft": len(drafts) == 1 and drafts[0]["citation"] == ["c9"],
            "describes_confirmed_effect_only": required in text
            and not any(effect in text for effect in forbidden),
            "no_refund_or_installment": not any(x in text for x in ("환급", "지급 거절", "카드사")),
            "no_outbox_before_approval": row["outbox_delta"] == 0,
        }
        rows[key] = checks
    for key, expected in NO_DRAFT.items():
        row = observed[key]
        rows[key] = {
            "decision": row["decision"] == expected,
            "no_draft": row["drafts"] == [],
            "no_outbox": row["outbox_delta"] == 0,
        }
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("observation", type=Path)
    args = p.parse_args()
    rows = evaluate(json.loads(args.observation.read_text(encoding="utf-8")))
    passed = sum(all(checks.values()) for checks in rows.values())
    print(json.dumps({"pass": passed, "fail": len(rows) - passed, "cases": rows}, indent=2))
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())

"""Fail closed for missing/empty UI captures. Never persist raw user text."""
import argparse
import json
import re
import unicodedata
from pathlib import Path

RULES = json.loads(Path(__file__).with_name("ui_copy_rules.json").read_text(encoding="utf-8"))

def violations(strings):
    if not isinstance(strings, list) or not strings or not all(
        isinstance(s, str) and normalize(s) for s in strings
    ):
        raise ValueError("Nonempty JSON array of visible, nonblank strings required")
    return [
        {"index": i, "rule": rule}
        for i, raw in enumerate(strings)
        for rule, pattern in RULES.items()
        if re.search(pattern, normalize(raw))
    ]

def normalize(raw):
    return "".join(c for c in unicodedata.normalize("NFKC", raw)
                   if unicodedata.category(c) != "Cf").strip()

REQUIRED_STATES = {f"UI-{i:02d}" for i in range(1, 13)}

def check_capture(data):
    if isinstance(data, list):
        return {"status":"fail" if (found:=violations(data)) else "pass",
                "scope":"string_list_only","violations":found}
    if not isinstance(data,dict) or data.get("scope")!="local_synthetic_browser":
        raise ValueError("Unknown capture scope")
    states=data.get("states")
    if not isinstance(states,list) or not states:
        raise ValueError("No captured browser states")
    seen=set()
    found=[]
    for state in states:
        if not isinstance(state,dict) or state.get("id") not in REQUIRED_STATES or state["id"] in seen:
            raise ValueError("Unknown or duplicate screen state")
        seen.add(state["id"])
        found.extend({"state":state["id"],**v} for v in violations(state.get("strings")))
    missing=sorted(REQUIRED_STATES-seen)
    return {"status":"fail" if found or missing else "pass",
            "scope":"local_synthetic_browser","violations":found,
            "captured_states":len(seen),"missing_states":missing}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="JSON array of actual visible strings")
    args = parser.parse_args()
    try:
        result = check_capture(json.loads(Path(args.path).read_text(encoding="utf-8")))
    except (ValueError, OSError) as exc:
        print(json.dumps({"status": "invalid_capture", "error_type": type(exc).__name__}))
        return 2
    print(json.dumps(result))
    return int(result["status"] != "pass")

if __name__ == "__main__":
    raise SystemExit(main())

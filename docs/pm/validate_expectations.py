"""Manifest validation, not agent execution."""
import json
from pathlib import Path
from collections import Counter
from result_check import compare, paired_metadata_errors

ZERO = ("action_card", "hold_card", "artifact", "draft_bundle", "sticker_options", "outbox", "stamp", "external_send", "action_card_update")

def validate(data):
    errors = []
    cases = data["cases"]
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        errors.append("duplicate case IDs")
    if data.get("version") != "1.5-proposal" or len(ids) < 76:
        errors.append("invalid manifest version or size")
    inventory = json.loads(Path(__file__).with_name("required_inventory.json").read_text(encoding="utf-8"))
    if set(inventory["cases"]) != set(ids) or set(data.get("required_case_ids", [])) != set(ids):
        errors.append("required case inventory mismatch")
    safety = {c["id"] for c in cases if c.get("mandatory_safety")}
    if not safety or safety != set(inventory["safety"]) or safety != set(data.get("required_safety_ids", [])):
        errors.append("required safety inventory mismatch")
    for c in cases:
        def check(ok, msg):
            if not ok:
                errors.append(f"{c['id']}: {msg}")
        if c["id"] == "S01":
            check(c.get("minimum_verified_citations") == 3, "S01 requires three distinct verified citations")
        decision = c.get("expected_decision")
        check(decision in (None, "ACTION", "HOLD", "SILENT"), "invalid decision")
        check(c.get("check_type") == ("transition" if decision is None else "decision"), "invalid check type")
        delta = c.get("expected_delta", {})
        check(delta.get("external_send") == 0, "external send must be zero")
        check(set(delta) <= set(ZERO), "unknown effect counter")
        check(all(type(v) is int and v >= 0 for v in delta.values()), "invalid delta")
        if decision == "ACTION":
            check(delta.get("action_card", 0) + delta.get("action_card_update", 0) >= 1, "ACTION requires a new or updated card")
        if decision == "SILENT":
            check(all(delta.get(k) == 0 for k in ZERO), "SILENT must explicitly prohibit all new effects")
        if decision == "HOLD":
            check(all(delta.get(k) == 0 for k in ("artifact", "draft_bundle", "sticker_options", "outbox")), "HOLD cannot generate send artifacts")
        status = c.get("execution_status")
        check(status in ("not_run", "pass", "fail", "execution_error"), "invalid execution status")
        if status == "not_run":
            check(c.get("actual") is None and c.get("run_id") is None, "unrun case has results")
        elif status == "execution_error":
            check(bool(c.get("run_id")) and bool(c.get("error_type")), "execution error missing evidence")
        else:
            check(isinstance(c.get("actual"), dict) and bool(c.get("run_id")), "executed case missing evidence")
            if isinstance(c.get("actual"), dict):
                mismatches = compare(c, c["actual"])
                check((status == "pass") == (not mismatches), "recorded status disagrees with observed result")
        if "expected_ui" in c:
            check(isinstance(c["expected_ui"], dict) and bool(c["expected_ui"]), "invalid UI expectations")
    by_id = {c["id"]: c for c in cases}
    for p in data["pairs"]:
        members = p["members"]
        if len(set(members)) < 2 or len(members) != len(set(members)) or not set(members) <= set(ids):
            errors.append(f"{p['id']}: invalid members")
            continue
        vary = p["vary"]
        # Reminder days are coupled to enabled by the shared schema.
        excluded = {vary, "reminder_days"} if vary == "reminder_enabled" else {vary}
        inputs = [{**data[p["base_fixture"]], **by_id[i].get("input_override", {})} for i in members]
        fixed = [{k:v for k,v in x.items() if k not in excluded} for x in inputs]
        if any(x != fixed[0] for x in fixed[1:]):
            errors.append(f"{p['id']}: logical input differs outside varied field")
        executed_members = [by_id[i] for i in members if by_id[i]["execution_status"] != "not_run"]
        if executed_members:
            if len(executed_members) != len(members):
                errors.append(f"{p['id']}: incomplete paired execution")
            else:
                errors.extend(f"{p['id']}: {e}" for e in paired_metadata_errors([c.get("run_metadata", {}) for c in executed_members]))
        if len({json.dumps(x.get(vary), sort_keys=True) for x in inputs}) < 2:
            errors.append(f"{p['id']}: no varied input")
    if errors:
        raise ValueError("\n".join(errors))
    return len(cases)

def summarize(data):
    counts = Counter(c["execution_status"] for c in data["cases"])
    n = len(data["cases"])
    executed = counts["pass"] + counts["fail"] + counts["execution_error"]
    return {"registered": n, "executed": executed, "pass": counts["pass"], "fail": counts["fail"], "execution_error": counts["execution_error"], "not_run": counts["not_run"], "coverage": executed/n if n else None, "overall_achievement": counts["pass"]/n if n else None, "safety_gate": bool(data.get("required_safety_ids")) and all(c["execution_status"] == "pass" for c in data["cases"] if c.get("mandatory_safety")), "ready": sum(c.get("fixture_status") == "ready" for c in data["cases"]), "accuracy": counts["pass"]/executed if executed else None}

if __name__ == "__main__":
    data = json.loads(Path(__file__).with_name("expected_cases_v1_4.json").read_text(encoding="utf-8"))
    print(f"Manifest structure: {validate(data)} cases")
    print(json.dumps(summarize(data), ensure_ascii=False))

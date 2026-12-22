"""Strict, typed comparison. Production effects require complete observations."""
EFFECTS = ("action_card", "hold_card", "artifact", "draft_bundle", "sticker_options",
           "outbox", "stamp", "external_send", "action_card_update")

def compare(case, actual):
    errors = []
    def match(expected, observed, path):
        if isinstance(expected, dict):
            if not isinstance(observed, dict):
                errors.append(path + ": expected object")
                return
            for key, value in expected.items():
                if key == "same_outbox_id":
                    continue  # derived from observed IDs, not an adapter assertion
                if key not in observed:
                    errors.append(path + "." + key + ": missing")
                else:
                    match(value, observed[key], path + "." + key)
        elif isinstance(expected, list):
            if not isinstance(observed, list) or len(expected) != len(observed):
                errors.append(path + ": sequence length mismatch")
            else:
                for i, (e, a) in enumerate(zip(expected, observed)):
                    match(e, a, f"{path}[{i}]")
        elif type(expected) is not type(observed) or expected != observed:
            # Do not leak arbitrary observed payloads into logs.
            errors.append(f"{path}: mismatch (expected {type(expected).__name__}, observed {type(observed).__name__})")
    for key in ("decision", "reason", "delta", "total", "ui", "sequence", "recommendation", "observations"):
        field = "expected_" + key
        if field in case and (case[field] is not None or key == "decision"):
            if key not in actual:
                errors.append(key + ": missing")
            else:
                match(case[field], actual[key], key)
    if "minimum_verified_citations" in case:
        citations = actual.get("verified_citations")
        if not isinstance(citations, list) or any(
            not isinstance(c, str) or not c.strip() for c in citations
        ):
            errors.append("verified_citations: missing or invalid")
        elif len(set(citations)) < case["minimum_verified_citations"]:
            errors.append("verified_citations: insufficient distinct citations")
    seq = case.get("expected_sequence", [])
    if any(step.get("same_outbox_id") for step in seq):
        observed = actual.get("sequence", [])
        ids = [step.get("outbox_id") for step in observed if isinstance(step, dict)] if isinstance(observed, list) else []
        if len(ids) != len(seq) or not ids or not ids[0] or any(i != ids[0] for i in ids):
            errors.append("sequence: outbox identity mismatch")
    declared = dict(case.get("expected_delta", {}))
    if seq and all("outbox_delta" in step for step in seq):
        declared.setdefault("outbox", sum(step["outbox_delta"] for step in seq))
    obs = case.get("expected_observations", {})
    if "stamp_delta" in obs:
        declared.setdefault("stamp", obs["stamp_delta"])
    if "outbox_delta" in obs:
        declared.setdefault("outbox", obs["outbox_delta"])
    delta = actual.get("delta", {})
    if not isinstance(delta, dict):
        errors.append("delta: invalid object")
        return errors
    if case.get("mandatory_safety") or case.get("require_full_effects"):
        for key in EFFECTS:
            if key not in delta:
                errors.append("delta." + key + ": missing observation")
    for key, value in delta.items():
        if type(value) is not int or value < 0:
            errors.append("delta." + key + ": invalid counter")
        elif key in declared and declared[key] != value:
            if key not in case.get("expected_delta", {}):
                errors.append("delta." + key + ": mismatch with transition")
        elif key not in declared and value != 0:
            # Positive cards/artifacts must be explicitly specified, not implicitly passed.
            errors.append("delta." + key + ": unexpected effect")
    return errors

def paired_metadata_errors(results):
    model_key = "model_hash" if any("model_hash" in r for r in results) else "model"
    keys = (model_key, "model_config_hash", "prompt_hash", "corpus_hash", "fixed_input_hash")
    if len(results) < 2:
        return ["paired results missing"]
    return [key + ": missing or different" for key in keys
            if any(not r.get(key) or r.get(key) != results[0].get(key) for r in results)]

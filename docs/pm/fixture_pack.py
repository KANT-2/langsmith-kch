"""Materialize all 93 concrete acceptance input scenarios, independently of expected outcomes.

Symbolic operations form a host adapter contract, not a claim that all endpoints exist.
A host must expose implemented capabilities; the evaluator never fabricates observations.
"""
import argparse
import copy
import json
from pathlib import Path

from evaluation_runtime import validate_fixture

ROOT = Path(__file__).parent


def materialize(pack, required_ids):
    if pack.get("version") != 1 or set(pack["cases"]) != set(required_ids):
        raise ValueError("fixture inventory mismatch")
    result = {}
    for case_id, case in pack["cases"].items():
        fixture = copy.deepcopy(case)
        inp = fixture["input"]
        ref = inp.pop("agreement_ref")
        if ref != inp["agreement_kind"] or ref not in pack["base_agreements"]:
            raise ValueError("unknown agreement template")
        inp["agreement"] = copy.deepcopy(pack["base_agreements"][ref])
        def merge(target, changes):
            for key, value in changes.items():
                if isinstance(value, dict) and isinstance(target.get(key), dict):
                    merge(target[key], value)
                else:
                    target[key] = copy.deepcopy(value)
        merge(inp["agreement"], inp.pop("agreement_override", {}))
        ops = inp.get("operations")
        if not isinstance(ops, list) or not ops or any(
            not isinstance(o, dict) or set(o) != {"operation", "args"}
            or not isinstance(o["operation"], str) or not o["operation"]
            or not isinstance(o["args"], dict) for o in ops
        ):
            raise ValueError("invalid operation sequence")
        validate_fixture(fixture)
        result[case_id] = fixture
    return result


def readiness(fixtures, capabilities):
    known = set(capabilities)
    missing = {
        case_id: sorted({o["operation"] for o in fixture["input"]["operations"]} - known)
        for case_id, fixture in fixtures.items()
    }
    return {"input_prepared":len(fixtures),
            "host_capability_ready":sum(not m for m in missing.values()),
            "missing_operations":{k:v for k,v in missing.items() if v}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--capabilities", type=Path, help="Host-reported JSON array of implemented operation names")
    args = parser.parse_args()
    pack = json.loads((ROOT/"acceptance_inputs.json").read_text())
    ids = json.loads((ROOT/"required_inventory.json").read_text())["cases"]
    fixtures = materialize(pack, ids)
    caps = json.loads(args.capabilities.read_text()) if args.capabilities else []
    if not isinstance(caps,list) or any(not isinstance(c,str) for c in caps):
        parser.error("Capabilities must be a JSON array of operation names")
    args.output.write_text(json.dumps(fixtures,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(readiness(fixtures,caps),ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

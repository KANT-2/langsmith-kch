"""Independent evaluation runner; real adapter observations only."""
import argparse
import copy
import hashlib
import importlib
import json
import multiprocessing
import os
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4
from result_check import compare, paired_metadata_errors

METRICS = ("model_calls", "tool_calls", "input_tokens", "output_tokens")
LIMITS = {"calls": 12, "tokens": 20000, "elapsed_ms": 90000}
MODES = {"stub", "live", "replay", "policy_unit"}

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def paired_hash(fixture, varied_fields):
    fixed = copy.deepcopy(fixture)
    for field in varied_fields:
        keys = field.split(".")
        target = fixed
        for key in keys[:-1]:
            target = target.get(key, {}) if isinstance(target, dict) else {}
        if isinstance(target, dict):
            target.pop(keys[-1], None)
    return digest(fixed)

def validate_fixture(fixture):
    if not isinstance(fixture, dict) or not isinstance(fixture.get("input"), dict) or not fixture["input"]:
        raise ValueError("Executable fixture input required")
    if fixture.get("mode", "policy_unit") not in MODES:
        raise ValueError("Invalid mode")
    def contains_answer(value):
        if isinstance(value, dict):
            return any(k == "expected" or k.startswith("expected_") or contains_answer(v)
                       for k, v in value.items())
        if isinstance(value, list):
            return any(contains_answer(v) for v in value)
        return False
    if contains_answer(fixture):
        raise ValueError("Expected outputs cannot be passed to target")
    if not isinstance(fixture.get("vary", []), list) or not all(
        isinstance(x, str) and all(x.split(".")) for x in fixture.get("vary", [])
    ):
        raise ValueError("Invalid paired variation paths")

def commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None

def persist(record, output_dir):
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".run-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, directory / (record["run_id"] + ".json"))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def _worker(adapter_path, fixture, connection):
    """Run a local adapter in a disposable process; no expected output enters it."""
    try:
        module, function = adapter_path.split(":", 1)
        adapter = getattr(importlib.import_module(module), function)
        actual = adapter(fixture)
        connection.send(("ok", actual))
    except Exception as exc:
        connection.send(("error", type(exc).__name__))
    finally:
        connection.close()


class IsolatedAdapter:
    """Wall deadline on the local adapter process, not a remote server cancellation."""

    def __init__(self, adapter_path, timeout_seconds=90):
        self.adapter_path = adapter_path
        self.timeout_seconds = timeout_seconds

    def __call__(self, fixture):
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_worker, args=(self.adapter_path, fixture, child))
        process.start()
        child.close()
        try:
            if not parent.poll(self.timeout_seconds):
                raise TimeoutError("adapter wall deadline exceeded")
            try:
                status, value = parent.recv()
            except EOFError:
                raise RuntimeError("adapter process exited") from None
            if status != "ok":
                raise RuntimeError("adapter execution failed: " + value)
            return value
        finally:
            parent.close()
            if process.is_alive():
                process.terminate()
            process.join(timeout=1)
            if process.is_alive():
                process.kill()
                process.join()


def execution_evidence(actual, record):
    """Acceptance evidence must come from observed integration, not requested mode."""
    if record["mode"] not in {"live", "replay"}:
        return []
    proof = actual.get("execution_evidence")
    if not isinstance(proof, dict):
        return ["execution_evidence: missing"]
    errors = []
    if proof.get("mode") != record["mode"] or proof.get("scope") != "service":
        errors.append("execution_evidence: mode/scope mismatch")
    # Hashes are integration identifiers, not credentials or raw user content.
    for key in ("backend_commit", "fixture_hash"):
        value = proof.get(key)
        size = 40 if key == "backend_commit" else 64
        if not isinstance(value, str) or len(value) != size or any(
            c not in "0123456789abcdef" for c in value
        ):
            errors.append("execution_evidence: invalid " + key)
        else:
            record[key] = value
    if proof.get("fixture_hash") != record["input_hash"]:
        errors.append("execution_evidence: fixture hash mismatch")
    if record["mode"] == "replay" and proof.get("replay_id") is None:
        errors.append("execution_evidence: replay id missing")
    elif record["mode"] == "live" and proof.get("replay_id") is not None:
        errors.append("execution_evidence: unexpected replay id")
    return errors


def run_case(case, fixture, adapter, output_dir, *, evidence_reader=None):
    validate_fixture(fixture)
    start = time.monotonic()
    record = {"schema_version": 2, "run_id": str(uuid4()), "case_id": case["id"],
              "input_hash": digest(fixture), "commit": commit(),
              "mode": fixture.get("mode", "policy_unit")}
    try:
        actual = adapter(copy.deepcopy(fixture))
        if not isinstance(actual, dict):
            raise ValueError("Adapter must return observed object")
        errors = compare(case, actual)
        errors.extend(execution_evidence(actual, record))
        metrics = actual.get("metrics")
        if record["mode"] in {"live", "stub", "replay"} or case.get("mandatory_safety"):
            if not isinstance(metrics, dict) or any(type(metrics.get(k)) is not int or metrics[k] < 0 for k in METRICS):
                errors.append("metrics: missing or invalid counters")
        if isinstance(metrics, dict) and all(type(metrics.get(k)) is int and metrics[k] >= 0 for k in METRICS):
            record["metrics"] = {k: metrics[k] for k in METRICS}
            if record["mode"] == "live" and metrics["model_calls"] > 0:
                trace = actual.get("execution_evidence", {}).get("trace_id") if isinstance(actual.get("execution_evidence"), dict) else None
                from uuid import UUID
                try:
                    record["trace_id"] = str(UUID(trace))
                except (ValueError, TypeError, AttributeError):
                    errors.append("execution_evidence: live model trace id missing")
            if metrics["model_calls"] + metrics["tool_calls"] > LIMITS["calls"] or metrics["input_tokens"] + metrics["output_tokens"] > LIMITS["tokens"]:
                raise TimeoutError("execution budget exceeded")
        if (time.monotonic() - start) * 1000 > LIMITS["elapsed_ms"]:
            raise TimeoutError("wall budget exceeded")
        record["actual_hash"] = digest(actual)
        if record["mode"] in {"live", "replay"}:
            from evidence_verifier import verify_record
            proof = actual.get("execution_evidence")
            if evidence_reader is None or not isinstance(proof, dict):
                errors.append("independent evidence: reader or receipt missing")
            else:
                try:
                    from uuid import UUID
                    UUID(proof["service_run_id"])
                    observed = evidence_reader(proof, record)
                    proof_errors = verify_record(proof, record, observed, record.get("metrics"))
                    errors.extend(proof_errors)
                    record["independent_verified"] = not proof_errors
                except Exception as exc:
                    errors.append("independent evidence: " + type(exc).__name__)
        record.update(errors=errors, status="fail" if errors else "pass")
        metadata = actual.get("run_metadata", {})
        if isinstance(metadata, dict):
            for k in ("model_config_hash", "prompt_hash", "corpus_hash"):
                if isinstance(metadata.get(k), str) and len(metadata[k]) == 64 and all(c in "0123456789abcdef" for c in metadata[k]):
                    record[k] = metadata[k]
            if isinstance(metadata.get("model"), str):
                record["model_hash"] = digest(metadata["model"])
        record["fixed_input_hash"] = paired_hash(fixture["input"], fixture.get("vary", []))
    except Exception as exc:
        record.update(status="execution_error", error_type=type(exc).__name__)
    record["elapsed_ms"] = round((time.monotonic()-start)*1000, 3)
    persist(record, output_dir)
    return record

def evaluate_pairs(manifest, fixtures, records):
    """Verify actual pair membership and fixed inputs independently per pair.

    One case can belong to multiple pairs; never trust a fixture-supplied
    arbitrary exclusion list for an acceptance decision.
    """
    by_id = {r["case_id"]: r for r in records}
    results = []
    for pair in manifest.get("pairs", []):
        members = pair["members"]
        if any(member not in by_id for member in members):
            results.append({"id": pair["id"], "status": "not_run"})
            continue
        varied = [pair["vary"]]
        if pair["vary"] == "reminder_enabled":
            varied.append("reminder_days")
        # The manifest uses top-level policy fields. Adapters may nest them
        # beneath preference; allow either, but not ambiguous duplicate keys.
        errors = []
        metadata = []
        values = []
        for member in members:
            fixture = fixtures[member]
            actual = by_id[member]
            model_input = fixture["input"]
            pref = model_input.get("preference", {})
            pref = pref if isinstance(pref, dict) else {}
            paths = []
            for field in varied:
                if field in model_input and field in pref:
                    errors.append("ambiguous variation: " + field)
                if field in model_input:
                    paths.append(field)
                elif field in pref:
                    paths.append("preference." + field)
                else:
                    errors.append("missing variation: " + field)
            values.append(digest(model_input.get(varied[0], pref.get(varied[0]))))
            metadata.append({**actual, "fixed_input_hash": paired_hash(model_input, paths)})
            if actual["status"] != "pass":
                errors.append("member did not pass: " + member)
        if len(set(values)) < 2:
            errors.append("no varied input")
        if len({r["mode"] for r in metadata}) != 1:
            errors.append("mixed execution modes")
        errors.extend(paired_metadata_errors(metadata))
        results.append({"id": pair["id"], "status": "fail" if errors else "pass", "errors": errors})
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--fixtures", required=True)
    parser.add_argument("--adapter", required=True, help="module:function")
    parser.add_argument("--output", required=True)
    parser.add_argument("--evidence-reader", help="Independent receipt reader module:function")
    args = parser.parse_args()
    if ":" not in args.adapter:
        parser.error("Adapter must be module:function")
    adapter = IsolatedAdapter(args.adapter, LIMITS["elapsed_ms"]/1000)
    manifest = json.loads(Path(args.manifest).read_text())
    from validate_expectations import validate
    validate(manifest)
    cases = manifest["cases"]
    fixtures = json.loads(Path(args.fixtures).read_text())
    if not isinstance(fixtures, dict) or not fixtures:
        parser.error("No executable fixtures")
    unknown = set(fixtures) - {c["id"] for c in cases}
    if unknown:
        parser.error("Unregistered fixture IDs")
    for fixture in fixtures.values():
        validate_fixture(fixture)
    evidence_reader = None
    if args.evidence_reader:
        module, function = args.evidence_reader.split(":", 1)
        if module == args.adapter.split(":", 1)[0]:
            parser.error("Evidence reader must be independent of adapter")
        evidence_reader = getattr(importlib.import_module(module), function)
    records = []
    for case in cases:
        if case["id"] in fixtures:
            records.append(run_case(case, fixtures[case["id"]], adapter, args.output, evidence_reader=evidence_reader))
    counts = {s: sum(r["status"] == s for r in records) for s in ("pass", "fail", "execution_error")}
    counts["not_run"] = len(cases) - len(records)
    pairs = evaluate_pairs(manifest, fixtures, records)
    counts["pairs"] = pairs
    counts["fixture_inputs_ready"] = len(fixtures)
    # Policy-only and stub runs are useful independent evidence, not a full
    # service acceptance gate. Do not let these modes masquerade as live.
    counts["full_acceptance_pass"] = (
        counts["pass"] == len(cases)
        and all(p["status"] == "pass" for p in pairs)
        and all(r["mode"] in {"live", "replay"} and r.get("independent_verified") is True for r in records)
    )
    print(json.dumps(counts))
    return int(not counts["full_acceptance_pass"])

if __name__ == "__main__":
    raise SystemExit(main())

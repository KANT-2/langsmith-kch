"""Independent read-only acceptance evidence.

An authorized host supplies a separate evidence reader, not the adapter that
produces the evaluated output. No credentials or raw response are persisted.
"""
import json
import os
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from uuid import UUID


def verify_record(proof, record, observed, metrics):
    fields = ("mode", "scope", "backend_commit", "fixture_hash", "replay_id",
              "trace_id", "service_run_id")
    if not isinstance(observed, dict):
        return ["independent evidence: missing record"]
    errors = ["independent evidence: " + key + " mismatch"
              for key in fields if observed.get(key) != proof.get(key)]
    if observed.get("case_id") != record["case_id"]:
        errors.append("independent evidence: case mismatch")
    if observed.get("status") != "completed":
        errors.append("independent evidence: run not completed")
    if observed.get("metrics") != metrics:
        errors.append("independent evidence: metric mismatch")
    if observed.get("actual_hash") != record.get("actual_hash"):
        errors.append("independent evidence: output hash mismatch")
    return errors


def read_service_record(proof, record):
    """Read an independent service receipt and, for model runs, LangSmith trace."""
    base = os.environ.get("PM_EVIDENCE_URL", "")
    if urlparse(base).scheme != "https" or not urlparse(base).netloc:
        raise ValueError("HTTPS evidence endpoint required")
    run_id = str(UUID(proof["service_run_id"]))
    request = Request(base.rstrip("/") + "/" + quote(run_id))
    token = os.environ.get("PM_EVIDENCE_TOKEN")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    with urlopen(request, timeout=15) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("receipt too large")
    observed = json.loads(raw)
    if observed.get("metrics", {}).get("model_calls", 0):
        from langsmith import Client
        trace = Client().read_run(str(UUID(proof["trace_id"])))
        meta = trace.extra.get("metadata", {}) if trace.extra else {}
        if (trace.end_time is None or trace.error or
                str(trace.id) != proof["trace_id"] or
                meta.get("fixture_hash") != record["input_hash"] or
                meta.get("backend_commit") != proof["backend_commit"]):
            raise ValueError("LangSmith trace does not match receipt")
    return observed

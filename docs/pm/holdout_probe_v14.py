"""Independent-source negative control over an actual keyless localhost API.

A public case summary is not an original notice and is never paired to its
original contract. This tests only whether an unrelated synthetic agreement
acquires a draft. It cannot grade real-world entitlement or add to the 93 cases.
"""
import argparse
import json
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

from api_acceptance_v14 import start

HERE = Path(__file__).parent


def probe(backend, directory):
    root = Path(directory)
    source = json.loads((HERE / "independent_holdout_sources_v1_4.json").read_text())
    p = root / "fixtures"
    p.mkdir()
    fixture = backend / "tests/fixtures/pass_user_a.json"
    (p / "pass-a.json").write_bytes(fixture.read_bytes())
    app, base = start(backend, root)
    result = []
    try:
        with httpx.Client(base_url=base, trust_env=False, timeout=2) as probe_client:
            for _ in range(100):
                if app.poll() is not None:
                    raise RuntimeError("Local candidate exited")
                try:
                    health = probe_client.get("/health")
                    health.raise_for_status()
                except httpx.TransportError:
                    time.sleep(.1)
                    continue
                state = health.json()
                if state.get("openai_configured") is not False or state.get("langsmith_tracing") is not False:
                    raise RuntimeError("Refused configured provider")
                break
            else:
                raise TimeoutError("Local candidate did not start")
        for row in source["rows"]:
            with httpx.Client(base_url=base, trust_env=False, timeout=20) as client:
                client.post("/api/session").raise_for_status()
                accepted = client.post("/api/notices", json={
                    "pass_id": "pass-a", "channel": "manual", "body": row["event_summary"]
                })
                accepted.raise_for_status()
                loc = accepted.json()
                for url in (loc["stream_url"], loc["case_url"], loc["case_url"] + "/drafts", "/api/outbox"):
                    assert url.startswith("/api/") and not url.startswith("//")
                stream = client.get(loc["stream_url"])
                stream.raise_for_status()
                if "event: case.done" not in stream.text:
                    raise RuntimeError("Candidate did not emit completion")
                case = client.get(loc["case_url"]).raise_for_status().json()
                drafts = client.get(loc["case_url"] + "/drafts").raise_for_status().json()
                outbox = client.get("/api/outbox").raise_for_status().json()
                result.append({"id": row["id"], "source_group": row["group_id"],
                               "decision": case["decision"], "drafts": len(drafts),
                               "outbox": len(outbox), "bound_to_original_agreement": False,
                               "unrelated_agreement_negative_control_passed": not (drafts or outbox)})
    finally:
        app.terminate()
        try:
            app.wait(timeout=5)
        except subprocess.TimeoutExpired:
            app.kill()
            app.wait()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        rows = probe(args.backend.resolve(), directory)
    print(json.dumps({"scope": "unrelated synthetic agreement; not an accuracy evaluation",
                      "decision_counts": dict(Counter(row["decision"] for row in rows)),
                      "rows": rows}, ensure_ascii=False, indent=2))
    return int(not all(row["unrelated_agreement_negative_control_passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())

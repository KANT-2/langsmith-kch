"""Strict local TCP replay. Run with the integrated backend's Python."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from shutil import copyfile

import httpx

root = Path(os.environ["REPLAY_ROOT"]).resolve()
fixture = json.loads((root / "data/events/s01_closure.json").read_text())["sources"][
    "notices"
][0]
body = {
    "pass_id": "pass-a",
    **{
        k: fixture[k]
        for k in ("business_id", "branch_text", "body", "channel", "received_at")
    },
}
evidence = {}
with tempfile.TemporaryDirectory() as tmp:
    # Select the recorded S01 input, not S04's intentionally incomplete variant
    # which shares its pass_id. The app fixture loader presently overwrites duplicate ids.
    copyfile(root / "data/fixtures/pass_user_a.json", Path(tmp) / "pass_user_a.json")
    env = {
        **os.environ,
        "FIXTURES_DIR": tmp,
        "STUB_STEP_DELAY_S": "0",
        "ALLOW_INCOMPLETE_APPROVAL": "false",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
    }
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
    ):
        env[key] = ""
    env["PYTHONPATH"] = (
        str(root / "backend") + os.pathsep + str(Path(__file__).resolve().parent)
    )
    for label, port in (
        ("S01", 18931),
        ("S01-V06-scripted-invalid-writer-output", 18932),
    ):
        env["REPLAY_FORCE_WRITER_FAILURE"] = "1" if port == 18932 else "0"
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "replay_a:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=root / "backend",
            env=env,
            stdout=subprocess.DEVNULL,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False
            ) as c:
                for _ in range(100):
                    try:
                        health = c.get("/health").raise_for_status().json()
                        break
                    except httpx.ConnectError:
                        if proc.poll() is not None:
                            raise RuntimeError("replay API exited")
                        time.sleep(0.1)
                assert (
                    health["openai_configured"] is False
                    and health["langsmith_tracing"] is False
                )
                assert c.post("/api/session").status_code == 201
                assert c.get("/api/outbox").json() == []
                r = c.post("/api/notices", json=body)
                assert r.status_code == 202
                url = r.json()["case_url"]
                for _ in range(100):
                    result = c.get(url)
                    if result.status_code != 202:
                        break
                    time.sleep(0.05)
                case = result.raise_for_status().json()
                drafts = c.get(url + "/drafts").raise_for_status().json()
                zero = c.get("/api/outbox").raise_for_status().json()
                assert zero == []
                print(
                    f"{label}: {case['decision']} {case['reasons']} {len(drafts)} drafts",
                    file=sys.stderr,
                )
                assert case["money"]["unused_value"] == 1920000
                assert case["money"]["remaining_installment_principal"] == 1600000
                data = {
                    "decision": case["decision"],
                    "reasons": case["reasons"],
                    "drafts": len(drafts),
                    "unused_value": 1920000,
                    "remaining_installment_principal": 1600000,
                    "outbox_before_approval": len(zero),
                }
                if port == 18931:
                    assert case["decision"] == "ACTION" and {
                        d["route"] for d in drafts
                    } == {"business", "card_company"}
                    data["citation_ids"] = sorted(
                        {ref["citation_id"] for d in drafts for ref in d["citations"]}
                    )
                    assert len(data["citation_ids"]) == 3
                    assert [
                        c.post(
                            "/api/drafts/" + drafts[0]["draft_id"] + "/approve"
                        ).status_code
                        for _ in range(3)
                    ] == [200, 200, 200]
                    data["outbox_after_replay"] = len(
                        c.get("/api/outbox").raise_for_status().json()
                    )
                    assert data["outbox_after_replay"] == 1

                    # Start with a new session so the obsolete approval cannot see the previous outbox.
                    assert c.delete("/api/session").status_code in (200, 204)
                    assert c.post("/api/session").status_code == 201

                    def submit(payload):
                        acceptance = (
                            c.post("/api/notices", json=payload)
                            .raise_for_status()
                            .json()
                        )
                        for _ in range(100):
                            response = c.get(acceptance["case_url"])
                            if response.status_code != 202:
                                return acceptance, response.raise_for_status().json()
                            time.sleep(0.05)
                        raise RuntimeError("case did not finish")

                    original, initial = submit(body)
                    correction = json.loads(
                        (root / "data/events/s03_correction.json").read_text()
                    )["sources"]["notices"][1]
                    correction_payload = {
                        **body,
                        **{
                            k: correction[k] for k in ("body", "channel", "received_at")
                        },
                        "corrects_notice_id": original["notice_id"],
                    }
                    corrected, latest = submit(correction_payload)
                    assert (
                        latest["decision"] == "ACTION"
                        and latest["supersedes_case_id"] == original["case_id"]
                    )
                    assert "correction_received" in latest["reasons"]
                    assert len(latest["draft_ids"]) == 3
                    stale = c.post(
                        "/api/drafts/" + initial["draft_ids"][0] + "/approve"
                    )
                    assert stale.status_code == 409 and stale.json()["error"] == "stale"
                    _, duplicate = submit(correction_payload)
                    assert (
                        duplicate["decision"] == "SILENT"
                        and duplicate["draft_ids"] == []
                    )
                    assert c.get("/api/outbox").raise_for_status().json() == []
                    evidence["S03-verified-replay"] = {
                        "decision": latest["decision"],
                        "supersedes": True,
                        "old_draft_approval": 409,
                        "new_drafts": 3,
                        "same_correction_replay": "SILENT",
                        "replay_drafts": 0,
                        "outbox": 0,
                    }
                else:
                    assert (
                        case["decision"] == "HOLD"
                        and case["reasons"] == ["execution_failed"]
                        and drafts == []
                    )
                    data["outbox_after_replay"] = 0
                evidence[label] = data
        finally:
            proc.terminate()
            proc.wait(timeout=10)
print(json.dumps(evidence, ensure_ascii=False, indent=2))

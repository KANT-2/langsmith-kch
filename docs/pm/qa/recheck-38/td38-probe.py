import sys
from pathlib import Path
import json, tempfile, time, httpx
import os

repo = Path(sys.argv[1]).resolve()
os.environ["DATABASE_URL"] = ""
os.environ["TEST_DATABASE_URL"] = ""
sys.path.insert(0, str(repo / "docs/pm"))
import api_acceptance_v14 as h

h.STEPS = "from app.main import app"
import shutil

inputs = json.loads(h.INPUTS.read_text())
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    shutil.copytree(repo / "backend/tests/fixtures", t / "fixtures")
    proc, url = h.start(repo / "backend", t)
    try:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as c:
            for i in range(100):
                try:
                    hp = c.get("/health")
                    assert (
                        hp.status_code == 200
                        and hp.json()["openai_configured"] is False
                        and hp.json()["langsmith_tracing"] is False
                    )
                    break
                except httpx.TransportError:
                    time.sleep(0.15)
            else:
                raise RuntimeError((t / "server.log").read_text())

            def get(p):
                return c.get(p).raise_for_status().json()

            def notice(body, **kw):
                before = len(get("/api/outbox"))
                ids = (
                    c.post(
                        "/api/notices", json={**inputs["closure"], "body": body, **kw}
                    )
                    .raise_for_status()
                    .json()
                )
                assert (
                    "event: case.done"
                    in c.get(ids["stream_url"]).raise_for_status().text
                )
                case = get(ids["case_url"])
                ds = get(ids["case_url"] + "/drafts")
                return ids, case, ds, len(get("/api/outbox")) - before

            closure = inputs["closure"]["body"]
            fix = inputs["correction"]["body"]

            def report(case, ds, delta):
                return {
                    "decision": case["decision"],
                    "routes": case["routes"],
                    "reasons": case["reasons"],
                    "outbox_delta": delta,
                    "drafts": [
                        {
                            "title": d["title"],
                            "route": d["route"],
                            "citation": [x["article"] for x in d["citations"]],
                            "body": d["body"],
                        }
                        for d in ds
                    ],
                    "money": case["money"],
                }

            def approve(d):
                r = c.post("/api/drafts/" + d["draft_id"] + "/approve")
                return [r.status_code, r.json().get("error")]

            c.post("/api/session").raise_for_status()
            a, b, d, e = notice(closure)
            out = {"S01": report(b, d, e)}
            _, cc, dd, ee = notice(fix, corrects_notice_id=a["notice_id"])
            out["S03"] = report(cc, dd, ee) | {
                "supersedes": cc.get("supersedes_case_id") == b["case_id"],
                "prior_approve": [approve(g) for g in d],
                "new_approve": [approve(g) for g in dd for _ in range(2)],
                "outbox": len(get("/api/outbox")),
            }
            for i in inputs["suspension_tests"]:
                c.cookies.clear()
                c.post("/api/session").raise_for_status()
                _, b, d, e = notice(i["body"])
                out[i["id"]] = report(b, d, e) | {
                    "approve": [approve(g) for g in d for _ in range(2)],
                    "outbox": len(get("/api/outbox")),
                }
            print(json.dumps(out, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        proc.wait(timeout=10)

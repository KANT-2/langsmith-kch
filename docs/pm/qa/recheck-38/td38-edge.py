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
    f = json.loads((t / "fixtures/pass_user_a.json").read_text())
    f["pass_id"] = "pass-no-c9"
    f["contract"]["clauses"] = [
        v for v in f["contract"]["clauses"] if v["clause_id"] != "c9"
    ]
    (t / "fixtures/no_c9.json").write_text(json.dumps(f, ensure_ascii=False))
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

            bodies = {
                "reservation_only": "휴업합니다. 기존 예약이 모두 취소되었습니다.",
                "deadline_only": "휴업합니다. 이용 기한이 단축되기로 확정되었습니다.",
                "sessions_only": "휴업합니다. 남은 이용 횟수가 차감되기로 확정되었습니다.",
                "possibility": "휴업합니다. 이용 기한이 단축될 수 있습니다.",
                "no_impact": "하루 휴업합니다. 기존 예약과 이용 기한에 영향 없습니다.",
                "contradiction": "휴업합니다. 기존 예약은 유지됩니다. 기존 예약이 모두 취소되었습니다.",
                "missing_c9": "장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다.",
            }
            out = {}
            for key, body in bodies.items():
                c.cookies.clear()
                c.post("/api/session").raise_for_status()
                _, b, d, e = notice(
                    "A필라테스 연남점 공지: " + body,
                    pass_id="pass-no-c9"
                    if key == "missing_c9"
                    else inputs["closure"]["pass_id"],
                )
                out[key] = report(b, d, e)
            c.cookies.clear()
            c.post("/api/session").raise_for_status()
            a, b, d, e = notice(closure)
            _, b, d, e = notice(fix, corrects_notice_id=a["notice_id"])
            out["first_correction"] = report(b, d, e)
            _, b, d, e = notice(fix, corrects_notice_id=a["notice_id"])
            out["same_correction_replay"] = report(b, d, e)
            print(json.dumps(out, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        proc.wait(timeout=10)

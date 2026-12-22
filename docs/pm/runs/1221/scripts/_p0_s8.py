import json
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.main import app
from app.schemas import Pass
from scripts._p0_acceptance import FIX
K = ZoneInfo("Asia/Seoul")
p = Pass.model_validate(json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8")))
s = InMemoryStore(); s.passes[p.pass_id] = p
app.dependency_overrides[get_store] = lambda: s
app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, True, None
def show(tag, r):
    j = r.json()
    keep = {k: j.get(k) for k in ("status", "response", "expected_refund_on", "expected_refund_amount", "received_amount", "remaining_amount", "error", "detail")}
    steps = [(x["code"], x["kind"], x.get("available")) for x in j.get("next_steps_detail", [])]
    inst = j.get("installment_dispute")
    print(f"{tag:34} {r.status_code} {json.dumps(keep, ensure_ascii=False)} steps={steps} inst={inst}")
with TestClient(app) as c:
    acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."}).json()
    cid = acc["case_id"]; c.get(acc["case_url"])
    show("plan 12/10", c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"}))
    print("tick", c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"}).json()["count"])
    show("partial 2,000,000 (> 기준)", c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 2000000}))
    show("partial 800,000", c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 800000}))
    show("partial again 1,000,000 (합계?)", c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 1000000}))
    show("GET plan", c.get(f"/api/cases/{cid}/refund-plan"))
    show("replan 12/20", c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-20"}))
    print("tick", c.post("/api/passes/refund-checks", json={"as_of": "2026-12-21T09:00:00+09:00"}).json()["count"])
    show("partial 300,000 after replan", c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 300000}))
    show("GET plan", c.get(f"/api/cases/{cid}/refund-plan"))
    show("not_received", c.post(f"/api/cases/{cid}/refund-check", json={"response": "not_received"}))
    show("received", c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"}))
    show("GET plan", c.get(f"/api/cases/{cid}/refund-plan"))
    print("pass resolutions", [(r.kind, r.route, r.settles_all) for r in s.passes["pass-a"].resolutions])

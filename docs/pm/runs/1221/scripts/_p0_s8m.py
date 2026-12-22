import json
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.main import app
from app.schemas import Pass
from scripts._p0_acceptance import FIX
def fresh():
    p = Pass.model_validate(json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8")))
    s = InMemoryStore(); s.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: s
    app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, True, None
    return s
for approve in (False, True):
    fresh()
    with TestClient(app) as c:
        acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."}).json()
        cid = acc["case_id"]; c.get(acc["case_url"])
        if approve:
            for d in c.get(f"/api/cases/{cid}/drafts").json(): c.post(f"/api/drafts/{d['draft_id']}/approve")
        c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"})
        c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"})
        c.post(f"/api/cases/{cid}/refund-check", json={"response": "not_received"})
        r = c.post(f"/api/cases/{cid}/re-request")
        print("승인 후" if approve else "승인 전", "re-request", r.status_code, r.json().get("error"), r.json().get("detail", "")[:80] if isinstance(r.json().get("detail"), str) else "")
        ns = c.get("/api/notifications").json(); items = ns.get("items", ns) if isinstance(ns, dict) else ns
        print("   알림 코드:", [n["code"] for n in items])
fresh()
with TestClient(app) as c:
    acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."}).json()
    cid = acc["case_id"]; c.get(acc["case_url"])
    c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"})
    c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"})
    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "received", "received_amount": 1})
    j = r.json(); print("received + 1원 →", r.status_code, j.get("status"), "received", j.get("received_amount"), "remaining", j.get("remaining_amount"))

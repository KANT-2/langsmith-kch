import json
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.main import app
from app.schemas import Pass
from scripts._p0_acceptance import FIX
p = Pass.model_validate(json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8")))
s = InMemoryStore(); s.passes[p.pass_id] = p
app.dependency_overrides[get_store] = lambda: s
app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, True, None
with TestClient(app) as c:
    acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."}).json()
    cid = acc["case_id"]; c.get(acc["case_url"])
    c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"})
    c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"})
    print("partial", c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 800000}).json()["remaining_amount"])
    for body in ["A필라테스 연남점 안내: 12월 31일자로 폐업 처리되었습니다. 남은 회원권 환불은 개별 연락드립니다.",
                 "A필라테스 연남점: 환불 접수는 12월 28일까지 받습니다."]:
        a2 = c.post("/api/notices", json={"pass_id": "pass-a", "body": body}).json()
        k = c.get(a2["case_url"]).json()
        print(body[:30], "→", k.get("decision"), k.get("reasons"), "routes=", k.get("routes"), "excluded=", [(e["route"], e["reason"]) for e in k.get("excluded_routes", [])])

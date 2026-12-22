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
seen_n, seen_r = set(), set()
def delta(c, tag, cid):
    ns = c.get("/api/notifications").json()
    items = ns.get("items", ns) if isinstance(ns, dict) else ns
    newn = [n for n in items if n["notification_id"] not in seen_n]
    for n in newn: seen_n.add(n["notification_id"])
    rs = c.get(f"/api/records?case_id={cid}").json()
    newr = [r for r in rs if (r.get("record_id") or json.dumps(r, ensure_ascii=False)) not in seen_r]
    for r in newr: seen_r.add(r.get("record_id") or json.dumps(r, ensure_ascii=False))
    print(f"\n## {tag}")
    for n in newn: print(f"  알림 {n['code']} [{n['kind']}] {n['title']} | {n['body'][:70]} | target={n.get('target')}")
    for r in newr: print(f"  기록 {r.get('kind')} | {str(r.get('summary') or r.get('detail') or r.get('message'))[:90]}")
with TestClient(app) as c:
    acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."}).json()
    cid = acc["case_id"]; c.get(acc["case_url"]); delta(c, "공지 → ACTION", cid)
    c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"}); delta(c, "예정일 적기", cid)
    c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"}); delta(c, "예정일 경과 점검", cid)
    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 800000}).json()
    print("응답 codes:", r.get("codes"), "steps:", [x["code"] for x in r["next_steps_detail"]]); delta(c, "일부 80만", cid)
    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "not_received"}).json()
    print("응답 codes:", r.get("codes"), "steps:", [x["code"] for x in r["next_steps_detail"]]); delta(c, "못 받음", cid)
    r = c.post(f"/api/cases/{cid}/re-request"); print("re-request", r.status_code); delta(c, "A12 다시 요청서", cid)
    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "later"}).json(); print("later codes", r.get("codes")); delta(c, "나중에", cid)
    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"}).json(); print("received codes", r.get("codes")); delta(c, "다 받음", cid)
    print("\n전체 알림 수", len(seen_n))

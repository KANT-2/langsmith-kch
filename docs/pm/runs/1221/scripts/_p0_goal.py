import json
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from scripts._p0_acceptance import deep, FIX
from app.schemas import Pass
ev = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
res = {}
for goal in ["continue_using", "want_to_end", None]:
    base = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    p = Pass.model_validate(deep(base, {"payment": {"installment": {"months": 2, "paid_count": 2, "next_billing_on": None}}}))
    s = InMemoryStore(); s.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: s
    app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, False, ev
    with TestClient(app) as c:
        if goal: c.put(f"/api/passes/{p.pass_id}/preference", json={"goal": goal})
        acc = c.post("/api/notices", json={"pass_id": p.pass_id, "body": "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.", "channel": "group_chat"}).json()
        case = c.get(acc["case_url"]).json()
        ds = c.get(f"/api/cases/{case['case_id']}/drafts").json()
    res[str(goal)] = {"keys": sorted(case), "personal": {k: case[k] for k in case if "personal" in k or "recommend" in k or "goal" in k},
                      "summary": case.get("summary"), "checklist": case.get("checklist"), "draft": [(d["title"], d["body"][:400]) for d in ds]}
print(json.dumps(res, ensure_ascii=False, indent=1)[:6000])

import json
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass
from scripts._p0_acceptance import FIX, deep
ev = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
S09B = "A필라테스 연남점 공지: 장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다."
def run(tag, bodies, override=None):
    base = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    p = Pass.model_validate(deep(base, override or {}))
    s = InMemoryStore(); s.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: s
    app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, False, ev
    with TestClient(app) as c:
        for b in bodies:
            acc = c.post("/api/notices", json={"pass_id": p.pass_id, "body": b, "channel": "group_chat"}).json()
            k = c.get(acc["case_url"]).json()
            ds = c.get(f"/api/cases/{k['case_id']}/drafts").json()
            print(f"[{tag}] {b[:28]}… → {k.get('decision')} {k.get('reasons')} routes={k.get('routes')}")
            for d in ds:
                print("     draft", d["route"], "cites=", [(x["source_id"], x.get("article")) for x in d["citations"]], "missing=", d["missing_info"])
                print("     body:", d["body"][:260].replace("\n", " "))
            if k.get("checklist"): print("     checklist:", k["checklist"][:3])
run("S09-B 공식", [S09B])
run("S09-B 재생(같은 공지 2번)", [S09B, S09B])
run("예약 취소만 확정", ["A필라테스 연남점 공지: 장기 휴업합니다. 기존 예약은 모두 취소됩니다."])
run("c9 휴업 조항 없음", [S09B], {"contract": {"clauses": [{"clause_id": "c7", "title": "환불", "text": "(가상 계약서) 센터 사정으로 수업을 제공할 수 없게 된 경우 환급한다."}]}})
run("남은 횟수 0", [S09B], {"usage": {"used_sessions": 40}})

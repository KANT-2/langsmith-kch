import json, re, glob
from pathlib import Path
from scripts.p0_repro._common import client, notice, CLOSURE
SRC = {}
for f in glob.glob("../data/sources/**/*.json", recursive=True):
    d = json.loads(Path(f).read_text(encoding="utf-8"))
    for a in d.get("articles") or d.get("chunks") or []:
        SRC.setdefault(d["source_id"], {}).setdefault(a["article"], []).append(a["text"])
norm = lambda s: re.sub(r"\s+", "", s or "")
FIXD = Path("../data/fixtures")
cases = [
  ("A 폐업", "pass_user_a.json", CLOSURE, {}),
  ("B 폐업", "pass_user_b.json", CLOSURE.replace("A필라테스", "B"), None),
  ("C 폐업", "pass_user_c.json", None, None),
  ("D 폐업", "pass_user_d.json", None, None),
  ("A 휴업", "pass_user_a.json", "A필라테스 연남점 공지: 장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다.", {}),
  ("A 승계", "pass_user_a.json", "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.", {}),
]
import app.schemas as S
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
tot = bad = 0
for tag, fx, body, _ in cases:
    p = S.Pass.model_validate(json.loads((FIXD / fx).read_text(encoding="utf-8")))
    biz = p.business.name if hasattr(p, "business") and p.business else None
    body = body or f"안녕하세요 {biz or ''}입니다. 사정으로 12월 15일부로 운영을 종료합니다."
    st = InMemoryStore(); st.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: st
    app.state.store, app.state.step_delay, app.state.allow_incomplete = st, 0, False
    app.state.evidence = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
    with TestClient(app) as c:
        acc = c.post("/api/notices", json={"pass_id": p.pass_id, "body": body, "channel": "group_chat"}).json()
        k = c.get(acc["case_url"]).json()
        ds = c.get(f"/api/cases/{k['case_id']}/drafts").json()
    clauses = {cl.clause_id: cl.text for cl in (p.contract.clauses or [])}
    print(f"[{tag}] {p.pass_id} {k.get('decision')} {k.get('reasons')} drafts={len(ds)}")
    for d in ds:
        for x in d["citations"]:
            tot += 1
            sid, art, q = x["source_id"], x["article"], x["quote"]
            if sid.startswith("contract:"):
                txt = clauses.get(art); ok = txt is not None and norm(q) in norm(txt); where = "계약서"
            else:
                txts = SRC.get(sid, {}).get(art); ok = bool(txts) and any(norm(q) in norm(t) for t in txts); where = "원문"
            bad += not ok
            print(f"   {d['route']:13} {sid}:{art} {where}일치={ok} ver={x.get('source_version')} quote={q[:40]!r}")
print(f"\n인용 {tot}건 중 원문 불일치 {bad}건")

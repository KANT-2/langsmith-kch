import json, sys
from pathlib import Path
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass
D = Path(sys.argv[1])
src = json.loads((D / "x_src.json").read_text(encoding="utf-8"))
src["pass_id"] = "pass-x"; src.setdefault("member", {})["display_name"] = "사용자 X"
(D / "pass_user_x.json").write_text(json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
(D / "x_src.json").unlink()
for f in sorted(D.glob("pass_user_*.json")):
    try:
        p = Pass.model_validate_json(f.read_text(encoding="utf-8"))
        print("schema OK ", f.name, p.pass_id, p.payment.method, p.payment.installment, "used", p.usage.used_sessions, "/", p.contract.total_sessions)
    except Exception as e:
        print("schema FAIL", f.name, str(e)[:300])
s = InMemoryStore(); s.load_passes(D)
print("load_passes →", sorted(s.passes))
ev = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
app.dependency_overrides[get_store] = lambda: s
app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, False, ev
CL = "안녕하세요 {n}입니다. 사정으로 12월 15일부로 운영을 종료합니다."
with TestClient(app) as c:
    for pid in sorted(s.passes):
        p = s.passes[pid]
        body = CL.format(n=f"{p.business.name} {p.business.branch or ''}".strip())
        acc = c.post("/api/notices", json={"pass_id": pid, "body": body}).json()
        k = c.get(acc["case_url"]).json()
        ds = c.get(f"/api/cases/{k['case_id']}/drafts").json()
        print(f"{pid:8} {p.business.name} {p.business.branch} → {k.get('decision')} {k.get('reasons')} routes={k.get('routes')} money={ {a: b for a, b in (k.get('money') or {}).items() if b} } cites={[len(d['citations']) for d in ds]} missing={[d['missing_info'] for d in ds]}")

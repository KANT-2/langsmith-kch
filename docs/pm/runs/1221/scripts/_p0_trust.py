import json
from fastapi.testclient import TestClient
from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass
from scripts._p0_acceptance import FIX
ev = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
CL = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
RUMOR = "연남점 곧 문 닫는다는 얘기가 있던데 맞나요?"
RUMOR2 = "맘카페 글 보니 A필라테스 연남점 12월 15일에 운영 종료한대요."
def seq(tag, steps):
    p = Pass.model_validate(json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8")))
    s = InMemoryStore(); s.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: s
    app.state.store, app.state.step_delay, app.state.allow_incomplete, app.state.evidence = s, 0, False, ev
    out = []
    with TestClient(app) as c:
        for body, ch, tr in steps:
            j = {"pass_id": "pass-a", "body": body, "channel": ch}
            if tr: j["source_trust"] = tr
            r = c.post("/api/notices", json=j)
            if r.status_code != 202: out.append(f"{ch}/{tr}:{r.status_code}"); continue
            k = c.get(r.json()["case_url"]).json()
            out.append(f"{ch}/{tr or '기본'} → {k.get('decision')} {k.get('reasons')}")
        ns = c.get("/api/notifications").json(); items = ns.get("items", ns) if isinstance(ns, dict) else ns
    print(f"[{tag}]", " | ".join(out), "| 알림", [n["code"] for n in items])
for ch in ["manual", "group_chat", "sms", "email"]:
    seq(f"폐업 공지 채널={ch}", [(CL, ch, None)])
seq("폐업 공지 community 표시", [(CL, "manual", "community")])
seq("폐업 공지 sms 표시", [(CL, "manual", "sms")])
seq("커뮤니티 뒤 공식", [(CL, "manual", "community"), (CL, "group_chat", None)])
seq("공식 뒤 커뮤니티", [(CL, "group_chat", None), (CL, "manual", "community")])
seq("커뮤니티 같은 글 2번", [(CL, "manual", "community"), (CL, "manual", "community")])
seq("소문 질문 manual(기본=공식)", [(RUMOR, "manual", None)])
seq("맘카페 전언 manual(기본=공식)", [(RUMOR2, "manual", None)])
seq("맘카페 전언 community", [(RUMOR2, "manual", "community")])

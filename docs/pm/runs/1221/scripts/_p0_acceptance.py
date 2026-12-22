"""P0 검증용 (커밋 안 함): docs/pm/acceptance_inputs.json 의 입력을 실제 API(TestClient)로 돌리고
expected_cases_v1_4.json 기대값과 나란히 적는다. 배포 설정: 근거 필수, 키 없음(규칙 모드), data/sources 근거.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass, Resolution, ResolutionKind, Route

ROOT = Path(__file__).resolve().parents[2]
PM = ROOT / "docs" / "pm"
FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
KST = ZoneInfo("Asia/Seoul")
IDS = sys.argv[1].split(",") if len(sys.argv) > 1 else [
    "S03", "S05-A", "S05-B", "S05-C", "S05-D", "S05-goal-continue", "S05-goal-end",
    "S08-A", "S08-B", "S08-B-new", "S09-A", "S09-B", "S09-C"]


def deep(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = deep(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def run_case(cid: str, spec: dict, evidence) -> dict:
    inp = spec["input"]
    base = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    p = Pass.model_validate(deep(base, inp.get("agreement_override") or {}))
    store = InMemoryStore()
    store.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: store
    app.state.store, app.state.step_delay = store, 0
    app.state.allow_incomplete = False
    app.state.evidence = evidence
    log, notices, cases = [], [], []
    with TestClient(app) as c:
        if inp.get("preference"):
            r = c.put(f"/api/passes/{p.pass_id}/preference", json={"goal": inp["preference"]["goal"]})
            log.append(f"preference goal={inp['preference']['goal']} → {r.status_code}")
        for op in inp["operations"]:
            a = op.get("args", {})
            if op["operation"] == "submit_notice":
                body = {"pass_id": p.pass_id, "body": a["body"], "channel": a.get("channel", "manual")}
                if a.get("corrects") == "previous_notice":
                    body["corrects_notice_id"] = notices[-1]
                r = c.post("/api/notices", json=body)
                if r.status_code != 202:
                    log.append(f"notice → {r.status_code} {r.text[:120]}")
                    continue
                acc = r.json()
                notices.append(acc["notice_id"])
                case = c.get(acc["case_url"]).json()
                ds = c.get(f"/api/cases/{case['case_id']}/drafts").json()
                cases.append((case, ds))
                log.append(f"notice → {case.get('decision')} {case.get('reasons')} routes={case.get('routes')} drafts={[d['route'] + ':' + d['status'] for d in ds]}")
            elif op["operation"] == "record_route_resolution":
                kind = ResolutionKind.INSTALLMENT_STOPPED if a["route"] == "card_company" else ResolutionKind.REFUND_RECEIVED
                cur = store.passes[p.pass_id]
                store.passes[p.pass_id] = cur.model_copy(update={"resolutions": [*cur.resolutions, Resolution(
                    kind=kind, route=Route(a["route"]), recorded_at=datetime.now(KST))]})
                log.append(f"resolution {a['route']}={kind.value} (저장소에 직접 기록 · API 없음)")
            elif op["operation"] == "approve":
                target = cases[0][1] if a.get("artifact_selector_override") == "original" else cases[-1][1]
                for d in target:
                    r = c.post(f"/api/drafts/{d['draft_id']}/approve")
                    log.append(f"approve {'원래' if target is cases[0][1] else '최신'} {d['route']} → {r.status_code} {r.json().get('error', '')}")
            else:
                log.append(f"{op['operation']} → 이 스크립트는 실행 안 함")
        outbox = c.get("/api/outbox").json()
    app.dependency_overrides.pop(get_store, None)
    last, ds = cases[-1] if cases else ({}, [])
    return {"id": cid, "actual_decision": last.get("decision"), "reasons": last.get("reasons"),
            "routes": last.get("routes"), "new_drafts": len([d for d in ds if d["status"] == "pending"]),
            "outbox": len(outbox), "log": log,
            "draft_titles": [d.get("title") for d in ds], "checklist": last.get("checklist")}


def main() -> None:
    inputs = json.loads((PM / "acceptance_inputs.json").read_text(encoding="utf-8"))["cases"]
    exp = {c["id"]: c for c in json.loads((PM / "expected_cases_v1_4.json").read_text(encoding="utf-8"))["cases"]}
    ev = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
    rows = []
    for cid in IDS:
        r = run_case(cid, inputs[cid], ev)
        e = exp[cid]
        r["expected_decision"], r["expected_delta"], r["assertion"] = e["expected_decision"], e.get("expected_delta"), e.get("assertion")
        r["match"] = r["actual_decision"] == e["expected_decision"]
        rows.append(r)
        print(f"{cid:18} 기대 {e['expected_decision']:6} 실제 {str(r['actual_decision']):6} {'OK ' if r['match'] else 'DIFF'} reasons={r['reasons']} routes={r['routes']} 새초안={r['new_drafts']} 발송={r['outbox']}")
        for line in r["log"]:
            print("      ·", line)
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if out:
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

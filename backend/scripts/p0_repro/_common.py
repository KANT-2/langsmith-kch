"""P0 재현 공용 도구. 연습용 자료(tests/fixtures/pass_user_a.json)만 쓰고, 키 없이 규칙 모드로 돈다.

각 스크립트는 '기대(나경님 12/21 결정 기준)'와 '실제'를 나란히 찍고, 마지막 줄에
  재현됨 (버그 있음)  또는  고쳐짐
을 출력한다. 백엔드 수정 후 같은 명령으로 다시 돌리면 된다.
"""

from __future__ import annotations

import copy
import json
from contextlib import contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass

FIX = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
KST = ZoneInfo("Asia/Seoul")
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."


def deep(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = deep(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@contextmanager
def client(override: dict | None = None, *, grounded: bool = False):
    """pass-a 하나만 있는 새 세션. grounded=True면 배포처럼 근거 필수 + data/sources 근거."""
    base = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    p = Pass.model_validate(deep(base, override or {}))
    store = InMemoryStore()
    store.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: store
    app.state.store, app.state.step_delay = store, 0
    app.state.allow_incomplete = not grounded
    app.state.evidence = (
        EvidenceFinder(get_settings().rag_sources_dir, embedder=None) if grounded else None
    )
    try:
        with TestClient(app) as c:
            yield c, store
    finally:
        app.dependency_overrides.pop(get_store, None)


def notice(c: TestClient, body: str, channel: str = "group_chat", **extra) -> dict:
    acc = c.post(
        "/api/notices", json={"pass_id": "pass-a", "body": body, "channel": channel, **extra}
    ).json()
    case = c.get(acc["case_url"]).json()
    case["_drafts"] = c.get(f"/api/cases/{case['case_id']}/drafts").json()
    return case


def due_refund(
    c: TestClient, case_id: str, on: str = "2026-12-10", tick: str = "2026-12-11T09:00:00+09:00"
) -> None:
    """예정일을 적고, 그 다음 날 점검 tick을 돌려 H9 확인을 연다."""
    c.put(f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": on})
    c.post("/api/passes/refund-checks", json={"as_of": tick})


def won(v) -> str:
    return "None" if v is None else f"{int(v):,}원"


def verdict(ok: bool) -> None:
    print("\n=> " + ("고쳐짐" if ok else "재현됨 (버그 있음)"))

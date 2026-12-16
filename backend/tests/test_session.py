"""게스트 세션 격리 (점유표 #8, 기획안 v1.4 31장 12/17 배포 조건).

세션이 없으면 401, 다른 세션의 사건·요청서·발송함은 보이지도 바뀌지도 않는다.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session import COOKIE, SessionRegistry

FIX = Path(__file__).parent / "fixtures"
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."


@pytest.fixture
def registry():
    old = app.state.sessions, app.state.step_delay, app.state.allow_incomplete
    app.state.sessions = SessionRegistry(FIX, ttl_s=3600, max_sessions=10)
    app.state.step_delay, app.state.allow_incomplete = 0, True
    yield app.state.sessions
    app.state.sessions, app.state.step_delay, app.state.allow_incomplete = old


def guest() -> TestClient:
    c = TestClient(app)
    r = c.post("/api/session")
    assert r.status_code == 201 and r.json()["created"] is True
    return c


def finished_case(c: TestClient) -> dict:
    acc = c.post("/api/notices", json={"pass_id": "pass-a", "body": CLOSURE}).json()
    case = c.get(acc["case_url"])
    assert case.status_code == 200, case.text
    return case.json()


PROTECTED = [
    ("get", "/api/passes"),
    ("post", "/api/notices"),
    ("get", "/api/cases/x"),
    ("get", "/api/cases/x/drafts"),
    ("get", "/api/cases/x/stream"),
    ("get", "/api/drafts/x"),
    ("post", "/api/drafts/x/approve"),
    ("post", "/api/drafts/x/reject"),
    ("put", "/api/drafts/x"),
    ("get", "/api/outbox"),
    ("get", "/api/records"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_no_session_is_401_before_anything_else(registry, method, path):
    r = getattr(TestClient(app), method)(path)
    assert r.status_code == 401, (path, r.status_code)


def test_forged_cookie_is_401(registry):
    c = TestClient(app, cookies={COOKIE: "made-up"})
    assert c.get("/api/passes").status_code == 401


def test_health_and_session_start_are_public(registry):
    c = TestClient(app)
    assert c.get("/health").status_code == 200
    assert c.post("/api/session").status_code == 201


def test_cookie_is_httponly_and_session_is_reused(registry):
    c = TestClient(app)
    r = c.post("/api/session")
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header
    again = c.post("/api/session")
    assert again.status_code == 200 and again.json()["created"] is False
    assert len(registry) == 1


def test_new_session_starts_with_example_passes(registry):
    passes = guest().get("/api/passes").json()
    assert "pass-a" in {p["pass_id"] for p in passes}


def test_sessions_cannot_see_or_touch_each_other(registry):
    a, b = guest(), guest()
    case = finished_case(a)
    draft_id = case["draft_ids"][0]

    assert b.get(f"/api/cases/{case['case_id']}").status_code == 404
    assert b.get(f"/api/cases/{case['case_id']}/drafts").status_code == 404
    assert b.get(f"/api/cases/{case['case_id']}/stream").status_code == 404
    assert b.get(f"/api/drafts/{draft_id}").status_code == 404
    for verb in ("approve", "reject"):
        assert b.post(f"/api/drafts/{draft_id}/{verb}").status_code == 404
    assert b.put(f"/api/drafts/{draft_id}", json={"body": "바꿈"}).status_code == 404
    assert b.get("/api/records").json() == []

    # A의 요청서는 그대로이고, A가 승인해도 B의 발송함은 비어 있음
    assert a.get(f"/api/drafts/{draft_id}").json()["status"] == "pending_approval"
    assert a.post(f"/api/drafts/{draft_id}/approve").status_code == 200
    assert len(a.get("/api/outbox").json()) == 1
    assert b.get("/api/outbox").json() == []


def test_same_pass_id_in_two_sessions_is_separate_data(registry):
    a, b = guest(), guest()
    finished_case(a)
    assert a.get("/api/records").json() and b.get("/api/records").json() == []


def test_end_session_deletes_data_and_cookie(registry):
    c = guest()
    finished_case(c)
    r = c.delete("/api/session")
    assert r.status_code == 204 and len(registry) == 0
    assert c.get("/api/passes").status_code == 401
    assert c.delete("/api/session").status_code == 204  # 다시 불러도 괜찮음


def test_expired_session_is_401(registry):
    t = [0.0]
    app.state.sessions = SessionRegistry(FIX, ttl_s=60, max_sessions=10, clock=lambda: t[0])
    c = guest()
    t[0] = 59
    assert c.get("/api/passes").status_code == 200  # 사용하면 연장
    t[0] = 59 + 61
    assert c.get("/api/passes").status_code == 401
    assert len(app.state.sessions) == 0


def test_oldest_idle_session_is_dropped_over_cap(registry):
    t = [0.0]
    app.state.sessions = SessionRegistry(FIX, ttl_s=3600, max_sessions=2, clock=lambda: t[0])
    first = guest()
    t[0] = 1
    second = guest()
    t[0] = 2
    assert first.get("/api/passes").status_code == 200  # first를 최근에 씀 → second가 가장 오래됨
    t[0] = 3
    guest()
    assert len(app.state.sessions) == 2
    assert first.get("/api/passes").status_code == 200
    assert second.get("/api/passes").status_code == 401


def test_session_ids_are_unguessable(registry):
    ids = {SessionRegistry(FIX, 60, 10).create()[0] for _ in range(20)}
    assert len(ids) == 20 and all(len(i) >= 40 for i in ids)

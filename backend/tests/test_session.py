"""게스트 세션 저장소 (app/session.py). 팀 feat/tech-session-isolation과 같은 바깥 모양."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session import COOKIE, CapacityFull, SessionCreateLimiter, SessionRegistry, owner_for


@pytest.fixture
def registry():
    st = app.state
    old = st.sessions, st.session_limiter
    st.sessions = SessionRegistry(ttl_s=3600, max_sessions=10)
    st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    yield st.sessions
    st.sessions, st.session_limiter = old


def test_cookie_is_httponly_server_made_and_reused(registry):
    c = TestClient(app)
    r = c.post("/api/session")
    assert r.status_code == 201 and r.json()["created"] is True
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header
    assert "max-age" not in header and "expires" not in header
    assert len(c.cookies[COOKIE]) >= 40  # token_urlsafe(32)
    again = c.post("/api/session")
    assert again.status_code == 200 and again.json()["created"] is False
    assert len(registry) == 1


def test_forged_cookie_gets_a_new_session_not_the_forged_one(registry):
    r = TestClient(app, cookies={COOKIE: "user_a"}).post("/api/session")
    assert r.status_code == 201
    assert r.cookies[COOKIE] not in ("", "user_a")


def test_owner_for_is_stable_and_not_the_session_id():
    assert owner_for("s1") == owner_for("s1") != owner_for("s2")
    assert "s1" not in owner_for("s1") and owner_for("s1").startswith("guest-")


def test_delete_session_notifies_listeners(registry):
    dropped = []
    registry.add_drop_listener(dropped.append)
    c = TestClient(app)
    c.post("/api/session")
    who = owner_for(c.cookies[COOKIE])
    assert c.delete("/api/session").status_code == 204
    assert dropped == [who] and len(registry) == 0


def test_expiry_used_and_fresh_ttl():
    t = [0.0]
    dropped = []
    reg = SessionRegistry(ttl_s=100, max_sessions=10, fresh_ttl_s=10, clock=lambda: t[0])
    reg.add_drop_listener(dropped.append)
    used, _ = reg.create()
    fresh, _ = reg.create()
    assert reg.get(used) is not None
    t[0] = 11  # 안 쓴 세션만 짧게 만료
    assert reg.get(used) is not None and reg.get(fresh) is None
    t[0] = 112
    assert reg.get(used) is None
    assert dropped == [owner_for(fresh), owner_for(used)]


def test_capacity_full_does_not_evict_live_sessions():
    reg = SessionRegistry(ttl_s=100, max_sessions=2)
    a, _ = reg.create()
    reg.create()
    with pytest.raises(CapacityFull):
        reg.create()
    assert reg.get(a) is not None


def test_capacity_full_is_503(registry):
    app.state.sessions = SessionRegistry(ttl_s=100, max_sessions=0)
    r = TestClient(app).post("/api/session")
    assert r.status_code == 503 and r.headers["retry-after"] == "60"


def test_create_rate_limit_is_429(registry):
    app.state.session_limiter = SessionCreateLimiter(limit=1, window_s=600)
    assert TestClient(app).post("/api/session").status_code == 201
    r = TestClient(app).post("/api/session")
    assert r.status_code == 429 and r.headers["retry-after"] == "60"

"""계정·OAuth 로그인·게스트 데이터 승계·게스트 하위 호환 (Wave 1 / 06)."""

import json
import urllib.parse
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.models import OAuthIdentity
from app.auth.provider import (
    GOOGLE_TOKEN_URL,
    GoogleOAuthProvider,
    StubOAuthProvider,
    make_provider,
)
from app.main import app
from app.session import (
    COOKIE,
    PgSessionRegistry,
    SessionCreateLimiter,
    SessionRegistry,
)

FIX = Path(__file__).parent / "fixtures"


class _Resp:
    def __init__(self, obj):
        self.data = json.dumps(obj).encode()

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture(params=["memory", "pg"])
def auth_env(request):
    """같은 계정 규칙을 메모리·Postgres 양쪽에서 (Postgres는 TEST_DATABASE_URL이 있을 때만)."""
    if request.param == "memory":
        reg = SessionRegistry(FIX, ttl_s=3600, max_sessions=20)
    else:
        pool = request.getfixturevalue("pg_pool")
        with pool.connection() as conn:
            conn.execute("TRUNCATE users CASCADE")
        reg = PgSessionRegistry(pool, FIX, ttl_s=3600, max_sessions=20)
    st = app.state
    old = (
        st.sessions,
        st.session_limiter,
        st.oauth_provider,
        getattr(st, "step_delay", None),
        getattr(st, "allow_incomplete", None),
    )
    st.sessions = reg
    st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    st.oauth_provider = StubOAuthProvider()
    st.step_delay, st.allow_incomplete = 0, True
    try:
        yield reg, request.param
    finally:
        st.sessions, st.session_limiter, st.oauth_provider, st.step_delay, st.allow_incomplete = old


def guest() -> TestClient:
    c = TestClient(app)
    r = c.post("/api/session")
    assert r.status_code == 201, r.text
    return c


def test_guest_me_and_guest_flow_unchanged(auth_env):
    c = guest()
    me = c.get("/api/me").json()
    assert me == {
        "authenticated": False,
        "user": None,
        "user_id": None,
        "email": None,
        "name": None,
    }
    assert "pass-a" in {p["pass_id"] for p in c.get("/api/passes").json()}
    # 세션 없이는 여전히 401 (게스트 흐름 하위 호환)
    assert TestClient(app).get("/api/passes").status_code == 401
    assert TestClient(app).get("/api/me").status_code == 401


def test_stub_login_keeps_guest_data_and_shows_me(auth_env):
    reg, _mode = auth_env
    c = guest()
    made = c.post("/api/memories", json={"scope": "global", "content": "게스트 때 적은 기억"})
    assert made.status_code == 201
    c.patch("/api/personal/profile", json={"display_name": "나경", "expected_version": 0})

    r = c.get("/api/auth/google/login", follow_redirects=True)
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["authenticated"] is True
    assert me["email"] == "stub@example.local" and me["user_id"].startswith("usr-")
    assert str(r.url).endswith("/api/me")

    # 게스트 세션에서 만든 데이터가 로그인 후에도 이어진다
    mems = c.get("/api/memories").json()
    assert [m["content"] for m in mems] == ["게스트 때 적은 기억"]
    assert c.get("/api/personal/profile").json()["display_name"] == "나경"
    assert reg.account_counts() == (1, 1)
    assert reg.user_for_session(c.cookies.get(COOKIE)).user_id == me["user_id"]


def test_logout_then_relogin_restores_user_data(auth_env):
    reg, _mode = auth_env
    c = guest()
    first = c.get("/api/auth/google/login", follow_redirects=True).json()
    uid = first["user_id"]
    made = c.post(
        "/api/memories", json={"scope": "global", "content": "계정에 남을 기억", "confirmed": True}
    )
    assert made.status_code == 201

    out = c.post("/api/auth/logout")
    assert out.status_code == 200 and out.json()["logged_out"] is True
    assert COOKIE not in c.cookies
    assert c.get("/api/me").status_code == 401

    # 새 기기(새 게스트 쿠키)로 같은 계정에 로그인 → 이전 데이터 승계
    c2 = guest()
    second = c2.get("/api/auth/google/login", follow_redirects=True).json()
    assert second["authenticated"] is True and second["user_id"] == uid
    assert [m["content"] for m in c2.get("/api/memories").json()] == ["계정에 남을 기억"]
    assert reg.account_counts() == (1, 1)


def test_new_guest_data_merges_into_existing_account(auth_env):
    c1 = guest()
    c1.get("/api/auth/google/login", follow_redirects=True)
    c1.post("/api/memories", json={"scope": "global", "content": "먼저 저장"})
    c1.post("/api/auth/logout")

    c2 = guest()
    made = c2.post("/api/memories", json={"scope": "global", "content": "새 세션에서 저장"})
    assert made.status_code == 201
    c2.get("/api/auth/google/login", follow_redirects=True)
    contents = {m["content"] for m in c2.get("/api/memories").json()}
    assert contents == {"먼저 저장", "새 세션에서 저장"}


def test_other_account_does_not_steal_session_data(auth_env):
    reg, _mode = auth_env
    sid, store = reg.create()
    with store.lock:
        store.put_doc("memory", "m-secret", {"content": "A의 기억"})
    user_a, sid_a = reg.login_with_oauth(
        sid, OAuthIdentity(provider="stub", subject="alice", email="a@example.local")
    )
    user_b, sid_b = reg.login_with_oauth(
        sid_a, OAuthIdentity(provider="stub", subject="bob", email="b@example.local")
    )
    assert user_a.user_id != user_b.user_id and sid_a != sid_b
    assert reg.get(sid_b).get_doc("memory", "m-secret") is None
    assert reg.get(sid_a).get_doc("memory", "m-secret") is not None
    assert reg.user_for_session(sid_a).user_id == user_a.user_id
    assert reg.user_for_session(sid_b).user_id == user_b.user_id


def test_invalid_oauth_state_and_denied(auth_env):
    c = TestClient(app)
    bad = c.get("/api/auth/google/callback?code=stub:x:y&state=bad")
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_state"
    denied = c.get("/api/auth/google/callback?error=access_denied&state=bad")
    assert denied.status_code == 400 and denied.json()["error"] == "oauth_denied"


def test_login_without_guest_session_creates_one(auth_env):
    reg, _mode = auth_env
    c = TestClient(app)
    r = c.get("/api/auth/google/login", follow_redirects=True)
    assert r.status_code == 200 and r.json()["authenticated"] is True
    assert c.cookies.get(COOKIE) and reg.user_for_session(c.cookies.get(COOKIE)) is not None
    assert "pass-a" in {p["pass_id"] for p in c.get("/api/passes").json()}


def test_google_provider_adapter_without_network():
    calls = []

    def opener(req, timeout=None):
        calls.append(req)
        if req.full_url == GOOGLE_TOKEN_URL:
            return _Resp({"access_token": "tok-1"})
        return _Resp({"sub": "g-123", "email": "g@example.com", "name": "지"})

    p = GoogleOAuthProvider("client-id", "client-secret", opener=opener)
    url = p.authorization_url("state-1", "https://api.example.com/api/auth/google/callback")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["client_id"] == ["client-id"] and q["state"] == ["state-1"]
    assert q["redirect_uri"] == ["https://api.example.com/api/auth/google/callback"]
    assert "openid" in q["scope"][0] and "email" in q["scope"][0]

    ident = p.exchange_code("code-1", "https://api.example.com/api/auth/google/callback")
    assert ident == OAuthIdentity(
        provider="google", subject="g-123", email="g@example.com", name="지"
    )
    assert len(calls) == 2 and calls[0].method == "POST"
    assert b"code-1" in calls[0].data and b"client-secret" in calls[0].data


def test_make_provider_switches_between_stub_and_google():
    class S:
        auth_provider = "auto"
        google_oauth_client_id = ""
        google_oauth_client_secret = ""
        stub_oauth_subject = "u"
        stub_oauth_email = "u@example.local"
        stub_oauth_name = "유"

    assert isinstance(make_provider(S()), StubOAuthProvider)
    S.google_oauth_client_id = "id"
    assert isinstance(make_provider(S()), StubOAuthProvider)
    S.google_oauth_client_secret = "secret"
    assert isinstance(make_provider(S()), GoogleOAuthProvider)
    S.auth_provider = "stub"
    assert isinstance(make_provider(S()), StubOAuthProvider)

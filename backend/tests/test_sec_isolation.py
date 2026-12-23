"""운영 보안 검증 ③ 사용자별 세션·데이터·외부 연결 격리 (가상 데이터, 네트워크 없음).

- 로그인하면 쿠키가 새 로그인 토큰으로 바뀌고, 로그인 전 게스트 세션 ID로는 계정을 열 수 없다
- 로그아웃하면 그 토큰은 서버에서 무효, 마지막 사용 후 ttl이 지나도 무효
- 계정 세션의 내부 ID는 쿠키로 쓸 수 없고, 토큰은 해시로만 저장한다
- 계정은 (provider, subject)로만 찾는다 (같은 이메일·다른 subject = 다른 계정)
- 게스트 A·B는 서로의 이용권·사건·요청서·기억·연결 토큰·MCP 서버를 ID로도 못 본다
"""

import pytest
from fastapi.testclient import TestClient

from app.auth.models import OAuthIdentity
from app.config import get_settings
from app.main import app
from app.session import COOKIE, PgSessionRegistry, SessionRegistry, token_hash
from tests.test_auth import FIX, guest
from tests.test_auth import auth_env as auth_env  # 메모리·Postgres 양쪽 fixture
from tests.test_flow import notice
from tests.test_passes_api import create

ALICE = OAuthIdentity(provider="stub", subject="alice", email="a@example.local")


def _canonical_sid(reg, user_id: str) -> str:
    if isinstance(reg, SessionRegistry):
        return reg._user_sessions[user_id]
    with reg.pool.connection() as conn:
        return conn.execute(
            "SELECT session_id FROM sessions WHERE user_id = %s", (user_id,)
        ).fetchone()[0]


def _with_cookie(value: str) -> TestClient:
    c = TestClient(app)
    c.cookies.set(COOKIE, value)
    return c


def test_login_rotates_cookie_and_guest_id_cannot_open_account(auth_env):
    reg, _mode = auth_env
    c = guest()
    guest_sid = c.cookies.get(COOKIE)
    c.post("/api/memories", json={"scope": "global", "content": "로그인 전 기억"})
    me = c.get("/api/auth/google/login", follow_redirects=True).json()
    assert me["authenticated"] is True
    token = c.cookies.get(COOKIE)
    assert token and token != guest_sid  # 세션 고정 방지: 로그인하면 쿠키 값이 바뀐다

    # 로그인 전에 알려진(심어진) 게스트 ID로는 계정 세션도, 그 데이터도 열리지 않는다
    stale = _with_cookie(guest_sid)
    assert stale.get("/api/me").status_code == 401
    assert stale.get("/api/memories").status_code == 401
    assert reg.user_for_session(guest_sid) is None
    # 새 토큰은 게스트 때 데이터를 그대로 잇는다
    assert [m["content"] for m in c.get("/api/memories").json()] == ["로그인 전 기억"]


def test_logout_revokes_login_token_server_side(auth_env):
    reg, _mode = auth_env
    c = guest()
    c.get("/api/auth/google/login", follow_redirects=True)
    token = c.cookies.get(COOKIE)
    assert _with_cookie(token).get("/api/me").json()["authenticated"] is True

    assert c.post("/api/auth/logout").json() == {"logged_out": True}
    replay = _with_cookie(token)  # 훔친 쿠키를 로그아웃 뒤에 다시 써 본다
    assert replay.get("/api/me").status_code == 401
    assert replay.get("/api/passes").status_code == 401
    assert reg.user_for_session(token) is None
    assert reg.logout(token) is False  # 두 번째 로그아웃은 지울 것이 없다


def test_account_session_internal_id_is_not_a_cookie(auth_env):
    reg, _mode = auth_env
    c = guest()
    uid = c.get("/api/auth/google/login", follow_redirects=True).json()["user_id"]
    c.post("/api/memories", json={"scope": "global", "content": "계정 기억"})
    canonical = _canonical_sid(reg, uid)
    assert canonical != c.cookies.get(COOKIE)

    raw = _with_cookie(canonical)
    assert raw.get("/api/me").status_code == 401
    assert raw.get("/api/memories").status_code == 401
    assert raw.post("/api/auth/logout").status_code == 200  # 지울 토큰이 없을 뿐
    assert raw.delete("/api/session").status_code == 204  # 계정 데이터는 지우지 못한다
    # 진짜 사용자의 토큰과 데이터는 그대로다 (캐시한 저장소가 닫히지 않음)
    assert [m["content"] for m in c.get("/api/memories").json()] == ["계정 기억"]
    assert reg.drop(canonical) is False


def test_login_tokens_are_stored_hashed(auth_env):
    reg, _mode = auth_env
    sid, _ = reg.create()
    _user, token = reg.login_with_oauth(sid, ALICE)
    if isinstance(reg, SessionRegistry):
        stored = set(reg._logins)
    else:
        with reg.pool.connection() as conn:
            stored = {r[0] for r in conn.execute("SELECT token_hash FROM session_logins")}
    assert token not in stored and token_hash(token) in stored


@pytest.mark.parametrize("mode", ["memory", "pg"])
def test_login_token_expires_after_idle_ttl(mode, request):
    now = [1000.0]
    if mode == "memory":
        reg = SessionRegistry(FIX, ttl_s=100, max_sessions=20, clock=lambda: now[0])
    else:
        pool = request.getfixturevalue("pg_pool")
        with pool.connection() as conn:
            conn.execute("TRUNCATE users CASCADE")
        reg = PgSessionRegistry(pool, FIX, ttl_s=100, max_sessions=20, clock=lambda: now[0])
    user, token = reg.login_with_oauth(None, ALICE)
    store = reg.get(token)
    with store.lock:
        store.put_doc("memory", "m-1", {"content": "남을 기억"})
    now[0] += 99
    assert reg.get(token) is not None  # 쓰면 연장 (sliding)
    now[0] += 99
    assert reg.get(token) is not None
    now[0] += 100
    assert reg.get(token) is None and reg.user_for_session(token) is None
    # 데이터는 계정에 남아 다시 로그인하면 이어 쓴다
    again, token2 = reg.login_with_oauth(None, ALICE)
    assert again.user_id == user.user_id and token2 != token
    assert reg.get(token2).get_doc("memory", "m-1") is not None


def test_two_devices_get_distinct_tokens_and_logout_is_per_device(auth_env):
    reg, _mode = auth_env
    a, b = guest(), guest()
    uid_a = a.get("/api/auth/google/login", follow_redirects=True).json()["user_id"]
    uid_b = b.get("/api/auth/google/login", follow_redirects=True).json()["user_id"]
    assert uid_a == uid_b and a.cookies.get(COOKIE) != b.cookies.get(COOKIE)
    a.post("/api/auth/logout")
    assert b.get("/api/me").json()["authenticated"] is True


def test_same_email_different_subject_is_a_different_account(auth_env):
    reg, _mode = auth_env
    first, t1 = reg.login_with_oauth(None, ALICE)
    store = reg.get(t1)
    with store.lock:
        store.put_doc("memory", "m-a", {"content": "앞사람 기억"})
    # 같은 주소가 다른 사람(다른 subject)에게 다시 발급된 경우
    other, t2 = reg.login_with_oauth(
        None, OAuthIdentity(provider="stub", subject="alice-reissued", email="a@example.local")
    )
    assert other.user_id != first.user_id
    assert reg.get(t2).get_doc("memory", "m-a") is None
    assert reg.account_counts() == (2, 2)


# ---------------- 쿠키 속성 ----------------


def _cookie_attrs(response, name: str) -> str:
    for raw in response.headers.get_list("set-cookie"):
        if raw.startswith(f"{name}="):
            return raw.lower()
    raise AssertionError(f"{name} 쿠키 없음: {response.headers.get_list('set-cookie')}")


@pytest.fixture
def secure_cookies(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "session_cookie_secure", True)
    monkeypatch.setattr(s, "session_cookie_samesite", "lax")
    return s


def test_session_and_login_cookies_are_httponly_secure_samesite(auth_env, secure_cookies):
    c = TestClient(app)
    r = c.post("/api/session")
    attrs = _cookie_attrs(r, COOKIE)
    for flag in ("httponly", "secure", "samesite=lax", "path=/"):
        assert flag in attrs, attrs
    assert "max-age" not in attrs and "expires" not in attrs  # 브라우저 세션 쿠키

    login = c.get("/api/auth/google/login", follow_redirects=False)
    state_attrs = _cookie_attrs(login, "kch_oauth_state")
    for flag in ("httponly", "secure", "samesite=lax", "max-age=600"):
        assert flag in state_attrs, state_attrs
    # 시험 클라이언트는 http라 Secure 쿠키를 다시 보내지 않으니 직접 넣는다
    raw_state = login.headers.get_list("set-cookie")[0].split(";")[0].split("=", 1)[1]
    cb = TestClient(app)
    cb.cookies.set("kch_oauth_state", raw_state)
    done = cb.get(login.headers["location"], follow_redirects=False)
    assert done.status_code == 302, done.text
    for flag in ("httponly", "secure", "samesite=lax"):
        assert flag in _cookie_attrs(done, COOKIE)


# ---------------- 게스트 A·B 데이터 격리 (IDOR) ----------------


def test_refund_plan_and_check_are_session_scoped(auth_env):
    a, b = guest(), guest()
    case_id = notice(a)["case"]["case_id"]
    path = f"/api/cases/{case_id}/refund-plan"
    plan = {"expected_refund_on": "2025-01-01"}
    assert a.put(path, json=plan).status_code == 200
    assert b.post("/api/passes/refund-checks").status_code == 200
    assert a.get(path).json()["checked_event_id"] is None
    assert b.get(path).status_code == 404
    assert b.put(path, json={"expected_refund_on": "2025-02-01"}).status_code == 404
    assert a.post("/api/passes/refund-checks").status_code == 200
    assert a.get(path).json()["checked_event_id"]
    reply = {"response": "partial", "received_amount": 400000}
    assert b.post(f"/api/cases/{case_id}/refund-check", json=reply).status_code == 404
    assert a.get(path).json()["received_amount"] is None


def test_guest_b_cannot_reach_guest_a_objects_by_id(auth_env):
    a = guest()  # 실제 세션 저장소 (dependency override 없음)
    create(a, pass_id="pass-a-only")
    case = notice(a)["case"]
    assert case["draft_ids"], case
    draft_id = case["draft_ids"][0]
    mem = a.post("/api/memories", json={"scope": "global", "content": "A만의 기억"}).json()
    mcp = a.post(
        "/api/connectors/mcp/servers",
        json={
            "name": "a-only",
            "url": "stub://a-only",
            "tools": [{"name": "get_status", "risk": "read"}],
            "auth_token": "a-mcp-secret-0000-1111",
        },
    ).json()
    r = a.get("/api/connectors/google/connect", follow_redirects=False)
    assert a.get(r.headers["location"], follow_redirects=False).status_code == 302
    assert a.get("/api/connectors/status").json()["connectors"][0]["connected"] is True

    b = guest()
    probes = [
        ("get", f"/api/cases/{case['case_id']}", None),
        ("get", f"/api/cases/{case['case_id']}/drafts", None),
        ("get", f"/api/drafts/{draft_id}", None),
        ("post", f"/api/drafts/{draft_id}/approve", {}),
        ("post", f"/api/drafts/{draft_id}/reject", {}),
        ("get", "/api/passes/pass-a-only", None),
        (
            "patch",
            "/api/passes/pass-a-only",
            {"expected_version": 1, "usage": {"used_sessions": 9}},
        ),
        ("post", "/api/passes/pass-a-only/usage", {"used_sessions": 9}),
        ("patch", f"/api/memories/{mem['memory_id']}", {"content": "B가 고침"}),
        ("delete", f"/api/memories/{mem['memory_id']}", None),
        ("delete", f"/api/connectors/mcp/servers/{mcp['server_id']}", None),
        ("post", f"/api/connectors/mcp/{mcp['server_id']}/call", {"tool": "get_status"}),
        ("delete", "/api/connectors/google", None),
    ]
    for method, path, body in probes:
        kw = {"json": body} if body is not None else {}
        got = getattr(b, method)(path, **kw)
        assert got.status_code in (404, 409), (method, path, got.status_code, got.text)
    b_cases = {c["case_id"] for c in b.get("/api/cases").json()}
    assert case["case_id"] not in b_cases
    assert b.get("/api/memories").json() == []
    assert b.get("/api/connectors/mcp/servers").json()["servers"] == []
    b_status = b.get("/api/connectors/status").json()["connectors"][0]
    assert b_status["connected"] is False and b_status["token_masked"] is None
    for path in ("/api/connectors/calendar/events", "/api/connectors/drive/files"):
        assert b.get(path).json()["error"] == "not_connected"
    # A의 것은 그대로 남아 있다
    assert a.get(f"/api/drafts/{draft_id}").status_code == 200
    assert a.get("/api/passes/pass-a-only").json()["usage"]["used_sessions"] == 2
    assert [m["content"] for m in a.get("/api/memories").json()] == ["A만의 기억"]
    assert len(a.get("/api/connectors/mcp/servers").json()["servers"]) == 1
    assert a.get("/api/connectors/status").json()["connectors"][0]["connected"] is True


def test_session_ids_are_unguessable(auth_env):
    reg, _mode = auth_env
    sids = {reg.create()[0] for _ in range(5)}
    assert len(sids) == 5 and all(len(s) >= 43 for s in sids)  # token_urlsafe(32) = 256비트

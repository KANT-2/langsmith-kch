"""계정 자체 삭제 (DELETE /api/account) — 본인 소유 데이터 전부 삭제 + 타 사용자 격리.

- 로그인한 사용자만 삭제할 수 있다 (게스트·세션 없음 401 login_required)
- 본인 소유 세션 데이터(이용권·공지·사건·요청서·기록·문서·기억·연결 토큰)·로그인 토큰·
  users·oauth_accounts를 실제로 지운다 (메모리·Postgres 같은 규칙)
- 저장된 Google 연결 토큰은 권한 철회(revoke)를 먼저 시도하고, 실패해도 삭제는 계속한다
- 다른 사용자의 데이터는 건드리지 않는다
"""

from fastapi.testclient import TestClient

from app.auth.provider import StubOAuthProvider
from app.main import app
from app.session import COOKIE, PgSessionRegistry, SessionRegistry
from tests.test_auth import auth_env as auth_env  # noqa: F401 — 메모리·Postgres 양쪽 fixture
from tests.test_auth import guest
from tests.test_flow import notice
from tests.test_passes_api import create

OWNED_TABLES = (
    "sessions",
    "session_logins",
    "users",
    "oauth_accounts",
    "passes",
    "notices",
    "notice_dedup",
    "pass_state",
    "cases",
    "drafts",
    "outbox",
    "records",
    "runs",
    "docs",
)


def _memory(c: TestClient, content: str):
    return c.post("/api/memories", json={"scope": "global", "content": content})


def _connect_google(c: TestClient) -> None:
    r = c.get("/api/connectors/google/connect", follow_redirects=False)
    assert r.status_code == 302, r.text
    done = c.get(r.headers["location"], follow_redirects=False)
    assert done.status_code == 302, done.text
    assert c.get("/api/connectors/status").json()["connectors"][0]["connected"] is True


class _Revoker:
    """workspace provider의 revoke만 흉내 낸다 (성공·실패 모두 시험)."""

    def __init__(self, *, result: bool = True, error: Exception | None = None) -> None:
        self.calls: list[str] = []
        self.result = result
        self.error = error

    def revoke(self, token: str) -> bool:
        self.calls.append(token)
        if self.error is not None:
            raise self.error
        return self.result


def test_delete_account_removes_all_owned_data(auth_env):
    reg, mode = auth_env
    c = guest()
    # 이용권·사건·요청서·기록·기억·연결 토큰까지 실제 데이터를 만든다
    create(c, pass_id="pass-del-1")
    case = notice(c)["case"]
    assert case["draft_ids"]
    assert _memory(c, "삭제될 기억").status_code == 201
    # 로그인하면서 게스트 때 만든 데이터가 계정 세션으로 승계된다
    c.get("/api/auth/google/login", follow_redirects=True)
    _connect_google(c)
    me = c.get("/api/me").json()
    assert me["authenticated"] is True and me["user_id"].startswith("usr-")
    assert reg.account_counts() == (1, 1)

    res = c.delete("/api/account")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["deleted"] is True
    assert body["user_id"] == me["user_id"]
    assert body["sessions"] == 1 and body["oauth_accounts"] == 1
    assert body["revoke_attempted"] is True and body["tokens_revoked"] is True
    assert COOKIE not in c.cookies

    # 지운 뒤에는 같은 쿠키로 아무것도 못 본다
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/passes").status_code == 401
    assert reg.account_counts() == (0, 0)

    if isinstance(reg, SessionRegistry):
        assert reg._sessions == {}
        assert reg._users == {}
        assert reg._oauth == {}
        assert reg._logins == {}
        assert reg._user_sessions == {}
    else:
        assert isinstance(reg, PgSessionRegistry)
        with reg.pool.connection() as conn:
            for table in OWNED_TABLES:
                count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                assert count == 0, f"{mode}:{table}에 행이 남았다"


def test_guest_or_missing_session_cannot_delete_account(auth_env):
    reg, _mode = auth_env
    g = guest()
    assert _memory(g, "게스트 기억").status_code == 201

    res = g.delete("/api/account")
    assert res.status_code == 401 and res.json()["error"] == "login_required"
    # 게스트 데이터는 그대로다
    assert [m["content"] for m in g.get("/api/memories").json()] == ["게스트 기억"]
    assert reg.account_counts() == (0, 0)

    nobody = TestClient(app)
    assert nobody.delete("/api/account").status_code == 401


def test_delete_account_keeps_other_users_intact(auth_env):
    reg, _mode = auth_env
    a = guest()
    a.get("/api/auth/google/login", follow_redirects=True)
    uid_a = a.get("/api/me").json()["user_id"]
    assert _memory(a, "A의 기억").status_code == 201

    st = app.state
    old_provider = st.oauth_provider
    st.oauth_provider = StubOAuthProvider(subject="bob", email="b@example.local")
    try:
        b = guest()
        b.get("/api/auth/google/login", follow_redirects=True)
        uid_b = b.get("/api/me").json()["user_id"]
    finally:
        st.oauth_provider = old_provider
    assert _memory(b, "B의 기억").status_code == 201
    assert uid_a != uid_b and reg.account_counts() == (2, 2)
    token_b = b.cookies.get(COOKIE)
    assert token_b

    res = a.delete("/api/account")
    assert res.status_code == 200, res.text
    assert res.json()["user_id"] == uid_a and res.json()["oauth_accounts"] == 1
    assert reg.account_counts() == (1, 1)

    # A의 쿠키·계정은 끝났고, B의 세션·데이터·계정은 그대로다
    assert a.get("/api/me").status_code == 401
    assert b.get("/api/me").json()["user_id"] == uid_b
    assert [m["content"] for m in b.get("/api/memories").json()] == ["B의 기억"]
    assert reg.user_for_session(token_b).user_id == uid_b
    assert "pass-a" in {p["pass_id"] for p in b.get("/api/passes").json()}


def test_delete_account_attempts_revoke_and_deletes_even_when_revoke_fails(auth_env):
    reg, _mode = auth_env
    c = guest()
    c.get("/api/auth/google/login", follow_redirects=True)
    _connect_google(c)
    uid = c.get("/api/me").json()["user_id"]

    failing = _Revoker(error=RuntimeError("google revoke down"))
    st = app.state
    old_ws = st.workspace_provider
    st.workspace_provider = failing
    try:
        res = c.delete("/api/account")
    finally:
        st.workspace_provider = old_ws
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["deleted"] is True and body["user_id"] == uid
    # 철회는 refresh token으로 시도했고 실패해도 데이터·계정은 지워졌다
    assert failing.calls == ["stub-google-refresh-token-0001"]
    assert body["revoke_attempted"] is True and body["tokens_revoked"] is False
    assert reg.account_counts() == (0, 0)
    assert c.get("/api/me").status_code == 401


def test_delete_account_without_connector_token_skips_revoke(auth_env):
    reg, _mode = auth_env
    c = guest()
    c.get("/api/auth/google/login", follow_redirects=True)
    res = c.delete("/api/account")
    assert res.status_code == 200, res.text
    assert res.json()["revoke_attempted"] is False
    assert reg.account_counts() == (0, 0)


def test_delete_account_invalidates_all_devices_and_relogin_is_fresh(auth_env):
    reg, _mode = auth_env
    a = guest()
    a.get("/api/auth/google/login", follow_redirects=True)
    uid = a.get("/api/me").json()["user_id"]
    assert _memory(a, "지워질 기억").status_code == 201

    b = guest()  # 같은 계정으로 두 번째 기기 로그인
    b.get("/api/auth/google/login", follow_redirects=True)
    assert b.get("/api/me").json()["user_id"] == uid
    assert a.cookies.get(COOKIE) != b.cookies.get(COOKIE)
    token_b = b.cookies.get(COOKIE)

    assert a.delete("/api/account").status_code == 200
    # 다른 기기의 로그인 토큰도 함께 무효
    assert reg.user_for_session(token_b) is None
    assert b.get("/api/me").status_code == 401
    assert reg.account_counts() == (0, 0)

    # 같은 Google 신원으로 다시 로그인하면 새 계정이고 예전 데이터는 없다
    fresh = guest()
    me = fresh.get("/api/auth/google/login", follow_redirects=True).json()
    assert me["authenticated"] is True and me["user_id"] != uid
    assert fresh.get("/api/memories").json() == []
    assert reg.account_counts() == (1, 1)

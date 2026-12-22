"""운영 보안 검증 ① Google OAuth 인증 흐름·callback (가짜 opener, 네트워크·실제 키 없음).

로그인(/api/auth/google/*)과 데이터 연결(/api/connectors/google/*) 두 흐름 모두:
- state는 HttpOnly 쿠키와 일치해야 하고, 성공하면 지워져 같은 state를 다시 못 쓴다
- PKCE(S256): 동의 화면 주소에 code_challenge, 토큰 교환에 같은 verifier
- error 파라미터는 JSON 400 (HTML 반사·리다이렉트 없음)
- 성공 뒤 이동 주소는 설정값만 쓴다 (쿼리로 넘긴 주소로 가지 않음 = open redirect 없음)
- redirect_uri는 APP_BASE_URL로 고정 (Host 헤더를 바꿔도 따라가지 않음)
- OAuth 키가 없는데 google provider면 503 (빈 client_id로 Google에 보내지 않음)
"""

import base64
import hashlib
import json
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from app.auth.models import OAuthIdentity
from app.auth.provider import (
    GOOGLE_TOKEN_URL,
    GoogleOAuthProvider,
    OAuthError,
    StubOAuthProvider,
)
from app.config import get_settings
from app.connectors.google import GoogleWorkspaceProvider, WorkspaceError
from app.main import app
from app.session import COOKIE
from tests.test_auth import auth_env as auth_env  # 메모리·Postgres 양쪽 fixture
from tests.test_auth import guest

LOGIN = ("/api/auth/google/login", "/api/auth/google/callback", "kch_oauth_state")
CONNECT = (
    "/api/connectors/google/connect",
    "/api/connectors/google/callback",
    "kch_connector_state",
)


class _Resp:
    def __init__(self, obj):
        self.data = json.dumps(obj).encode()

    def read(self, n: int = -1):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _q(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class RecordingStub(StubOAuthProvider):
    """stub 콜백 모양 + 받은 PKCE 값을 기록한다."""

    def __init__(self) -> None:
        super().__init__()
        self.challenges: list[str | None] = []
        self.verifiers: list[str | None] = []

    def authorization_url(self, state, redirect_uri, code_challenge=None):
        self.challenges.append(code_challenge)
        return super().authorization_url(state, redirect_uri, code_challenge)

    def exchange_code(self, code, redirect_uri, code_verifier=None):
        self.verifiers.append(code_verifier)
        return super().exchange_code(code, redirect_uri, code_verifier)


# ---------------- 로그인 흐름 ----------------


def test_login_sends_pkce_s256_and_exchanges_with_matching_verifier(auth_env):
    stub = RecordingStub()
    app.state.oauth_provider = stub  # auth_env가 끝나면 되돌린다
    c = guest()
    r = c.get(LOGIN[0], follow_redirects=False)
    assert r.status_code == 302
    raw = c.cookies.get(LOGIN[2])
    state, _, verifier = raw.partition(".")
    assert _q(r.headers["location"])["state"] == state
    assert 43 <= len(verifier) <= 128
    assert stub.challenges == [_s256(verifier)]
    done = c.get(r.headers["location"], follow_redirects=False)
    assert done.status_code == 302, done.text
    assert stub.verifiers == [verifier]
    assert LOGIN[2] not in c.cookies  # 성공하면 state 쿠키를 지운다


@pytest.mark.parametrize("flow", [LOGIN, CONNECT], ids=["login", "connect"])
def test_callback_state_checks(auth_env, flow):
    start, callback, cookie = flow
    c = guest()
    r = c.get(start, follow_redirects=False)
    loc = r.headers["location"]
    q = _q(loc)
    raw = c.cookies.get(cookie)

    def call(params: dict, cookie_value: str | None):
        x = guest()
        if cookie_value is not None:
            x.cookies.set(cookie, cookie_value)
        return x.get(f"{callback}?{urllib.parse.urlencode(params)}", follow_redirects=False)

    good = {"code": q["code"], "state": q["state"]}
    assert call(good, None).json()["error"] == "invalid_state"  # 쿠키 없음 (다른 브라우저)
    assert call({**good, "state": "forged"}, raw).json()["error"] == "invalid_state"
    assert call({"code": q["code"]}, raw).json()["error"] == "invalid_state"  # state 없음
    # PKCE verifier가 빠진 예전 모양 쿠키는 받지 않는다
    assert call(good, q["state"]).json()["error"] == "invalid_state"
    assert call({"state": q["state"]}, raw).json()["error"] == "missing_code"

    ok = c.get(loc, follow_redirects=False)
    assert ok.status_code == 302, ok.text
    assert cookie not in c.cookies
    replay = c.get(loc, follow_redirects=False)  # 같은 state 재사용
    assert replay.status_code == 400 and replay.json()["error"] == "invalid_state"


@pytest.mark.parametrize("flow", [LOGIN, CONNECT], ids=["login", "connect"])
def test_callback_error_param_is_json_and_not_redirected(auth_env, flow):
    _start, callback, _cookie = flow
    payload = "<script>alert(1)</script>"
    r = guest().get(
        f"{callback}?error={urllib.parse.quote(payload)}&state=x", follow_redirects=False
    )
    assert r.status_code == 400 and r.json()["error"] == "oauth_denied"
    assert r.headers["content-type"].startswith("application/json")
    assert "location" not in r.headers


@pytest.mark.parametrize("flow", [LOGIN, CONNECT], ids=["login", "connect"])
def test_success_redirect_ignores_query_supplied_targets(auth_env, flow, monkeypatch):
    start, _callback, _cookie = flow
    s = get_settings()
    monkeypatch.setattr(s, "auth_success_redirect", "https://app.example.org/home")
    monkeypatch.setattr(s, "connector_success_redirect", "https://app.example.org/connected")
    c = guest()
    loc = c.get(f"{start}?next=https://evil.example", follow_redirects=False).headers["location"]
    evil = loc + "&next=https://evil.example&redirect_uri=https://evil.example"
    done = c.get(evil, follow_redirects=False)
    assert done.status_code == 302, done.text
    assert done.headers["location"] in (
        "https://app.example.org/home",
        "https://app.example.org/connected",
    )


@pytest.mark.parametrize("flow", [LOGIN, CONNECT], ids=["login", "connect"])
def test_redirect_uri_is_pinned_to_app_base_url(auth_env, flow, monkeypatch):
    start, callback, _cookie = flow
    monkeypatch.setattr(get_settings(), "app_base_url", "https://api.example.org")
    c = guest()
    r = c.get(start, headers={"host": "evil.example"}, follow_redirects=False)
    # stub은 redirect_uri로 바로 돌아온다: 돌아올 주소가 APP_BASE_URL이어야 한다
    assert r.headers["location"].startswith(f"https://api.example.org{callback}?")


def test_google_provider_without_credentials_is_503_not_a_redirect(auth_env):
    app.state.oauth_provider = GoogleOAuthProvider("", "")
    c = guest()
    r = c.get(LOGIN[0], follow_redirects=False)
    assert r.status_code == 503 and r.json()["error"] == "oauth_not_configured"
    assert "accounts.google.com" not in r.headers.get("location", "")
    c.cookies.set(LOGIN[2], "state1.verifier1")
    cb = c.get(f"{LOGIN[1]}?code=x&state=state1", follow_redirects=False)
    assert cb.status_code == 503 and cb.json()["error"] == "oauth_not_configured"
    with pytest.raises(OAuthError) as e:
        GoogleOAuthProvider("", "").exchange_code("code", "https://x/cb", "v")
    assert e.value.status == 503


def test_workspace_without_credentials_is_503(auth_env):
    app.state.workspace_provider = GoogleWorkspaceProvider("", "")  # conftest가 되돌린다
    c = guest()
    r = c.get(CONNECT[0], follow_redirects=False)
    assert r.status_code == 503 and r.json()["error"] == "oauth_not_configured"
    with pytest.raises(WorkspaceError) as e:
        GoogleWorkspaceProvider("", "").exchange_code("code", "https://x/cb", "v")
    assert e.value.status == 503


# ---------------- Google 어댑터 (가짜 opener) ----------------


def test_google_login_adapter_sends_pkce_and_never_echoes_secret():
    calls = []

    def opener(req, timeout=None):
        calls.append(req)
        if req.full_url == GOOGLE_TOKEN_URL:
            return _Resp({"access_token": "fake-access"})
        return _Resp({"sub": "g-1", "email": "g@example.com"})

    p = GoogleOAuthProvider("cid", "fake-client-secret", opener=opener)
    url = p.authorization_url("st", "https://api.example.org/api/auth/google/callback", "chal")
    q = _q(url)
    assert q["code_challenge"] == "chal" and q["code_challenge_method"] == "S256"
    assert "fake-client-secret" not in url  # 비밀은 브라우저로 가는 주소에 없다
    ident = p.exchange_code("code-1", "https://api.example.org/api/auth/google/callback", "ver-1")
    assert ident == OAuthIdentity(provider="google", subject="g-1", email="g@example.com")
    form = urllib.parse.parse_qs(calls[0].data.decode())
    assert form["code_verifier"] == ["ver-1"] and form["grant_type"] == ["authorization_code"]

    def http_error(req, timeout=None):
        import urllib.error

        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, None)

    with pytest.raises(OAuthError) as e:
        GoogleOAuthProvider("cid", "fake-client-secret", opener=http_error).exchange_code(
            "c", "https://x/cb", "v"
        )
    assert "fake-client-secret" not in str(e.value) and e.value.status == 502


def test_google_workspace_adapter_sends_pkce():
    calls = []

    def opener(req, timeout=None):
        calls.append(req)
        return _Resp({"access_token": "fake-ws-access", "expires_in": 3600, "scope": "a b"})

    p = GoogleWorkspaceProvider("cid", "fake-client-secret", opener=opener)
    q = _q(p.authorization_url("st", "https://api.example.org/cb", "chal"))
    assert q["code_challenge"] == "chal" and q["code_challenge_method"] == "S256"
    assert q["access_type"] == "offline" and "readonly" in q["scope"]
    assert all("readonly" in sc for sc in q["scope"].split())  # 읽기 전용 스코프만
    p.exchange_code("code-1", "https://api.example.org/cb", "ver-1")
    form = urllib.parse.parse_qs(calls[0].data.decode())
    assert form["code_verifier"] == ["ver-1"]


def test_production_never_uses_stub_login(monkeypatch):
    from app.config import Settings

    cfg = Settings(
        _env_file=None,
        production_mode=True,
        database_url="postgresql://fake.invalid/db",
        session_cookie_secure=True,
        auth_provider="stub",
        app_base_url="https://api.example.org",
        google_oauth_client_id="test",
        google_oauth_client_secret="a" * 32,
        connector_token_key="b" * 32,
    )
    with pytest.raises(RuntimeError):
        cfg.validate_deployment()
    with pytest.raises(RuntimeError):
        cfg.model_copy(update={"auth_provider": "auto"}).validate_deployment()


def test_logout_clears_cookie_with_same_flags(auth_env, monkeypatch):
    monkeypatch.setattr(get_settings(), "session_cookie_secure", True)
    c = TestClient(app)
    c.post("/api/session")
    out = c.post("/api/auth/logout")
    raw = [h for h in out.headers.get_list("set-cookie") if h.startswith(f"{COOKIE}=")][0]
    low = raw.lower()
    assert "max-age=0" in low and "httponly" in low and "secure" in low

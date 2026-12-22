"""카카오 로그인: 어댑터(네트워크 없이) · 켜짐/꺼짐 · 실제 콜백 흐름 · 버튼 상태 API."""

import json
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.auth.provider import (
    KAKAO_TOKEN_URL,
    KAKAO_USERINFO_URL,
    GoogleOAuthProvider,
    KakaoOAuthProvider,
    StubOAuthProvider,
    make_kakao_provider,
)
from app.main import app
from app.session import COOKIE, SessionCreateLimiter, SessionRegistry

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


def _fake_kakao(seen: list, *, email_ok: bool = True):
    def opener(req, timeout=None):
        seen.append(req)
        if req.full_url == KAKAO_TOKEN_URL:
            return _Resp({"access_token": "kakao-at", "token_type": "bearer"})
        assert req.full_url == KAKAO_USERINFO_URL
        assert req.headers["Authorization"] == "Bearer kakao-at"
        return _Resp(
            {
                "id": 4242,
                "kakao_account": {
                    "profile": {
                        "nickname": "민지",
                        "profile_image_url": "https://k.kakaocdn.net/p.jpg",
                    },
                    "email": "minji@kakao.example",
                    "is_email_valid": email_ok,
                    "is_email_verified": email_ok,
                },
            }
        )

    return opener


def test_kakao_adapter_without_network():
    seen: list = []
    p = KakaoOAuthProvider("rest-key", "secret", opener=_fake_kakao(seen))
    url = p.authorization_url("st", "http://api.test/api/auth/kakao/callback", "chal")
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert url.startswith("https://kauth.kakao.com/oauth/authorize?")
    assert q["client_id"] == ["rest-key"] and q["response_type"] == ["code"]
    assert q["state"] == ["st"] and q["code_challenge_method"] == ["S256"]
    assert "secret" not in url  # Client Secret은 주소에 싣지 않는다

    ident = p.exchange_code("code-1", "http://api.test/api/auth/kakao/callback", "ver")
    assert (ident.provider, ident.subject, ident.name) == ("kakao", "4242", "민지")
    assert ident.email == "minji@kakao.example"
    form = urllib.parse.parse_qs(seen[0].data.decode())
    assert form["grant_type"] == ["authorization_code"] and form["client_secret"] == ["secret"]
    assert form["code_verifier"] == ["ver"] and form["code"] == ["code-1"]


def test_kakao_unverified_email_is_dropped_and_secret_optional():
    seen: list = []
    p = KakaoOAuthProvider("rest-key", "", opener=_fake_kakao(seen, email_ok=False))
    ident = p.exchange_code("c", "http://api.test/cb")
    assert ident.email is None and ident.subject == "4242"
    assert "client_secret" not in urllib.parse.parse_qs(seen[0].data.decode())


def test_make_kakao_provider_needs_flag_and_key():
    base = {"auth_provider": "auto", "kakao_client_secret": ""}
    # 로컬 검색용 키만 있으면 로그인은 꺼진 채로 둔다
    assert (
        make_kakao_provider(
            SimpleNamespace(**base, kakao_rest_api_key="k", kakao_login_enabled=False)
        )
        is None
    )
    assert (
        make_kakao_provider(
            SimpleNamespace(**base, kakao_rest_api_key="", kakao_login_enabled=True)
        )
        is None
    )
    on = make_kakao_provider(
        SimpleNamespace(**base, kakao_rest_api_key="k", kakao_login_enabled=True)
    )
    assert isinstance(on, KakaoOAuthProvider) and on.configured
    stub = make_kakao_provider(
        SimpleNamespace(
            auth_provider="stub",
            stub_oauth_subject="s",
            stub_oauth_email="e@x",
            stub_oauth_name="n",
        )
    )
    assert isinstance(stub, StubOAuthProvider)


@pytest.fixture
def env():
    st = app.state
    old = (st.sessions, st.session_limiter, st.oauth_provider, st.kakao_provider)
    st.sessions = SessionRegistry(FIX, ttl_s=3600, max_sessions=20)
    st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    try:
        yield st
    finally:
        st.sessions, st.session_limiter, st.oauth_provider, st.kakao_provider = old


def test_providers_endpoint_reports_demo_and_real(env):
    env.oauth_provider, env.kakao_provider = StubOAuthProvider(), None
    c = TestClient(app)
    assert c.get("/api/auth/providers").json() == {"google": False, "kakao": False, "stub": True}
    # 꺼져 있으면 카카오 경로는 503 (가짜 로그인으로 넘기지 않음)
    assert c.get("/api/auth/kakao/login", follow_redirects=False).status_code == 503

    env.oauth_provider = GoogleOAuthProvider("cid", "secret")
    env.kakao_provider = KakaoOAuthProvider("rest-key", "secret", opener=_fake_kakao([]))
    body = c.get("/api/auth/providers").json()
    assert body == {"google": True, "kakao": True, "stub": False}
    assert "rest-key" not in json.dumps(body)


def test_kakao_login_callback_creates_kakao_account(env):
    env.oauth_provider = StubOAuthProvider()
    env.kakao_provider = KakaoOAuthProvider("rest-key", "secret", opener=_fake_kakao([]))
    c = TestClient(app)
    assert c.post("/api/session").status_code == 201
    r = c.get("/api/auth/kakao/login", follow_redirects=False)
    assert r.status_code == 302
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers["location"]).query)
    assert q["redirect_uri"][0].endswith("/api/auth/kakao/callback")

    bad = c.get(
        "/api/auth/kakao/callback", params={"code": "x", "state": "wrong"}, follow_redirects=False
    )
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_state"

    done = c.get(
        "/api/auth/kakao/callback",
        params={"code": "x", "state": q["state"][0]},
        follow_redirects=True,
    )
    assert done.status_code == 200, done.text
    me = done.json()
    assert me["authenticated"] is True and me["name"] == "민지"
    assert me["user"]["provider"] == "kakao"
    assert env.sessions.user_for_session(c.cookies.get(COOKIE)).user_id == me["user_id"]

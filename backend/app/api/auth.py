"""계정 로그인 (Wave 1 / 06).

흐름:
  GET  /api/auth/google/login     → provider 동의 화면(로컬은 stub)으로 302
  GET  /api/auth/google/callback  → 코드 교환 → 계정 연결 → 게스트 데이터 승계 → 세션 쿠키
  GET  /api/auth/kakao/login      → 카카오 동의 화면 (KAKAO_LOGIN_ENABLED·REST API 키가 있을 때만)
  GET  /api/auth/kakao/callback   → Google과 같은 흐름 (state·PKCE 확인 → 계정 연결 → 세션 쿠키)
  GET  /api/auth/providers        → 화면이 어떤 로그인 버튼을 실제로 켤지 (키 값은 내보내지 않음)
  POST /api/auth/logout           → 쿠키 끊기 (사용자 데이터는 계정에 남음)
  GET  /api/me                    → 지금 로그인한 사용자 (게스트면 authenticated=false)

게스트 흐름은 그대로다. 로그인하지 않으면 예전처럼 kch_session 쿠키 하나로 동작한다.
"""

import secrets

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from app.auth import (
    OAuthError,
    StubOAuthProvider,
    make_kakao_provider,
    make_provider,
    new_pkce_pair,
)
from app.config import get_settings
from app.session import COOKIE

from .deps import Store

router = APIRouter(prefix="/api", tags=["auth"])

STATE_COOKIE = "kch_oauth_state"
NOT_CONFIGURED = {"error": "oauth_not_configured", "detail": "로그인 설정이 아직 없어요"}


def split_state_cookie(raw: str) -> tuple[str, str]:
    """state 쿠키 = "<state>.<PKCE verifier>". 둘 다 token_urlsafe라 '.'이 들어가지 않는다."""
    state, _, verifier = raw.partition(".")
    return state, verifier


def _base_url(request: Request) -> str:
    s = get_settings()
    return (s.app_base_url or str(request.base_url)).rstrip("/")


def _callback_url(request: Request, name: str = "google") -> str:
    """로그인 OAuth redirect_uri. 운영에서는 https·APP_BASE_URL origin만 허용한다."""
    from app.connectors.google import validate_redirect_uri

    s = get_settings()
    url = f"{_base_url(request)}/api/auth/{name}/callback"
    return validate_redirect_uri(
        url, production=bool(s.production_mode), app_base_url=s.app_base_url
    )


def _provider(request: Request):
    return getattr(request.app.state, "oauth_provider", None) or make_provider(get_settings())


def _kakao_provider(request: Request):
    """카카오는 꺼져 있으면 None. app.state.kakao_provider가 있으면 그것(테스트 주입)을 쓴다."""
    st = request.app.state
    if hasattr(st, "kakao_provider"):
        return st.kakao_provider
    return make_kakao_provider(get_settings())


def _real(provider, name: str) -> bool:
    """stub이 아닌 실제 provider가 설정돼 있는가 (화면 버튼을 켤지)."""
    return bool(
        provider is not None
        and getattr(provider, "configured", True)
        and not isinstance(provider, StubOAuthProvider)
        and getattr(provider, "name", "") == name
    )


def _set_cookie(response: Response, key: str, value: str, *, max_age: int | None = None) -> None:
    s = get_settings()
    response.set_cookie(
        key,
        value,
        max_age=max_age,
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
        path="/",
    )


def _clear_cookie(response: Response, key: str) -> None:
    s = get_settings()
    response.delete_cookie(
        key,
        path="/",
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
    )


@router.get("/auth/providers")
def providers(request: Request):
    """로그인 버튼 상태. true = 누르면 실제 회사 로그인으로 간다. stub·꺼짐은 false(데모)."""
    kakao = _kakao_provider(request)
    return {
        "google": _real(_provider(request), "google"),
        "kakao": _real(kakao, "kakao"),
        "stub": isinstance(_provider(request), StubOAuthProvider),
    }


@router.get("/auth/google/login")
def google_login(request: Request):
    return _login(request, _provider(request), "google")


@router.get("/auth/kakao/login")
def kakao_login(request: Request):
    return _login(request, _kakao_provider(request), "kakao")


@router.get("/auth/google/callback")
def google_callback(request: Request):
    return _callback(request, _provider(request), "google")


@router.get("/auth/kakao/callback")
def kakao_callback(request: Request):
    return _callback(request, _kakao_provider(request), "kakao")


def _login(request: Request, provider, name: str):
    """OAuth 동의 화면으로 보낸다. state·PKCE verifier는 HttpOnly 쿠키에 (CSRF·코드 주입 방지)."""
    if provider is None or not getattr(provider, "configured", True):
        return JSONResponse(NOT_CONFIGURED, status_code=503)
    state = secrets.token_urlsafe(24)
    verifier, challenge = new_pkce_pair()
    from app.connectors.google import WorkspaceError

    try:
        callback = _callback_url(request, name)
    except WorkspaceError as e:
        return JSONResponse({"error": e.code, "detail": str(e)}, status_code=e.status)
    url = provider.authorization_url(state, callback, challenge)
    response = RedirectResponse(url, status_code=302)
    _set_cookie(response, STATE_COOKIE, f"{state}.{verifier}", max_age=600)
    return response


def _callback(request: Request, provider, name: str):
    """provider 콜백. state 확인 → 코드 교환 → 계정 연결 → 기준 세션 쿠키 설정."""
    q = request.query_params
    if err := q.get("error"):
        return JSONResponse(
            {"error": "oauth_denied", "detail": f"로그인이 취소됐거나 거부됐어요: {err}"},
            status_code=400,
        )
    state = q.get("state") or ""
    cookie_state, verifier = split_state_cookie(request.cookies.get(STATE_COOKIE) or "")
    if (
        not state
        or not cookie_state
        or not verifier
        or not secrets.compare_digest(state, cookie_state)
    ):
        return JSONResponse(
            {"error": "invalid_state", "detail": "로그인 요청이 만료됐거나 올바르지 않아요"},
            status_code=400,
        )
    code = q.get("code")
    if not code:
        return JSONResponse(
            {"error": "missing_code", "detail": "인가 코드가 없어요"}, status_code=400
        )
    if provider is None or not getattr(provider, "configured", True):
        return JSONResponse(NOT_CONFIGURED, status_code=503)
    from app.connectors.google import WorkspaceError

    try:
        identity = provider.exchange_code(code, _callback_url(request, name), verifier)
    except WorkspaceError as e:
        return JSONResponse({"error": e.code, "detail": str(e)}, status_code=e.status)
    except OAuthError as e:
        return JSONResponse({"error": "oauth_failed", "detail": str(e)}, status_code=e.status)

    reg = request.app.state.sessions
    try:
        _user, session_id = reg.login_with_oauth(request.cookies.get(COOKIE), identity)
    except Exception as e:  # CapacityFull 등
        code_name = "capacity_full" if type(e).__name__ == "CapacityFull" else "login_failed"
        return JSONResponse(
            {"error": code_name, "detail": "지금은 로그인 세션을 만들 수 없어요"},
            status_code=503,
        )

    s = get_settings()
    target = s.auth_success_redirect or f"{_base_url(request)}/api/me"
    response = RedirectResponse(target, status_code=302)
    _set_cookie(response, COOKIE, session_id)
    _clear_cookie(response, STATE_COOKIE)
    return response


@router.post("/auth/logout")
def logout(request: Request):
    """로그아웃. 사용자 데이터는 계정에 남겨 두고 쿠키만 끊는다."""
    sid = request.cookies.get(COOKIE)
    if sid:
        request.app.state.sessions.logout(sid)
    response = JSONResponse({"logged_out": True})
    _clear_cookie(response, COOKIE)
    return response


@router.get("/me")
def me(request: Request, store: Store):
    """지금 세션의 주인. 게스트도 200을 돌려준다 (화면이 로그인 버튼을 그릴 수 있게)."""
    sid = request.cookies.get(COOKIE)
    user = request.app.state.sessions.user_for_session(sid)
    if user is None:
        return {
            "authenticated": False,
            "user": None,
            "user_id": None,
            "email": None,
            "name": None,
        }
    return {
        "authenticated": True,
        "user": user.public(),
        "user_id": user.user_id,
        "email": user.email,
        "name": user.name,
    }

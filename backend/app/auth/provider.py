"""OAuth/OIDC provider 어댑터.

- GoogleOAuthProvider: 실제 Google OAuth 2.0 코드 흐름 (계정은 읽기만, 토큰은 저장하지 않음)
- StubOAuthProvider: 로컬·테스트에서 Google 동의 화면 없이 같은 콜백 흐름을 돈다
- `GOOGLE_OAUTH_CLIENT_ID`와 `GOOGLE_OAUTH_CLIENT_SECRET`이 모두 있으면 Google,
  아니면(또는 AUTH_PROVIDER=stub) stub을 쓴다. 외부 패키지 없이 표준 라이브러리만 쓴다.
"""

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from app.auth.models import OAuthIdentity

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
KAKAO_AUTH_URL = "https://kauth.kakao.com/oauth/authorize"
KAKAO_TOKEN_URL = "https://kauth.kakao.com/oauth/token"
KAKAO_USERINFO_URL = "https://kapi.kakao.com/v2/user/me"


def new_pkce_pair() -> tuple[str, str]:
    """PKCE (RFC 7636) S256: (code_verifier, code_challenge). 가로챈 인가 코드만으로는 못 쓴다."""
    verifier = secrets.token_urlsafe(48)  # 64자 (43~128자 허용)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class OAuthError(Exception):
    """provider 응답 오류 (잘못된 코드·토큰 교환 실패 등)."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


class OAuthProvider(ABC):
    name = "provider"

    configured = True  # 실제 provider는 client id·secret이 있을 때만 True

    @abstractmethod
    def authorization_url(
        self, state: str, redirect_uri: str, code_challenge: str | None = None
    ) -> str: ...

    @abstractmethod
    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> OAuthIdentity: ...


class GoogleOAuthProvider(OAuthProvider):
    name = "google"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        scopes: tuple[str, ...] = ("openid", "email", "profile"),
        timeout_s: float = 10.0,
        opener: Any = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.scopes = scopes
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen

    @property
    def configured(self) -> bool:  # type: ignore[override]
        return bool(self.client_id.strip() and self.client_secret.strip())

    def authorization_url(
        self, state: str, redirect_uri: str, code_challenge: str | None = None
    ) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.scopes),
            "state": state,
            "access_type": "online",
            "prompt": "select_account",
        }
        if code_challenge:
            params |= {"code_challenge": code_challenge, "code_challenge_method": "S256"}
        return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"

    def _json(self, req: urllib.request.Request) -> dict:
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise OAuthError(f"Google OAuth 오류 ({e.code})", 502) from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise OAuthError("Google OAuth 서버에 연결하지 못했어요", 502) from e

    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> OAuthIdentity:
        if not code:
            raise OAuthError("인가 코드가 없어요", 400)
        if not self.configured:
            raise OAuthError("Google OAuth 설정이 없어요", 503)
        form = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            form["code_verifier"] = code_verifier
        body = urllib.parse.urlencode(form).encode("utf-8")
        token_req = urllib.request.Request(
            GOOGLE_TOKEN_URL,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        token = self._json(token_req)
        access_token = token.get("access_token")
        if not access_token:
            raise OAuthError("Google 액세스 토큰을 받지 못했어요", 502)
        info_req = urllib.request.Request(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        info = self._json(info_req)
        subject = info.get("sub")
        if not subject:
            raise OAuthError("Google 사용자 식별자를 받지 못했어요", 502)
        return OAuthIdentity(
            provider="google",
            subject=str(subject),
            email=info.get("email"),
            name=info.get("name"),
            picture=info.get("picture"),
        )


class KakaoOAuthProvider(OAuthProvider):
    """카카오 로그인 (REST API 인가 코드 흐름). 계정 신원만 읽고 토큰은 저장하지 않는다.

    client_id = 카카오 앱 REST API 키 (카카오 로컬 검색과 같은 앱·같은 키를 쓸 수 있다).
    client_secret = [카카오 로그인 > 보안] Client Secret. 켜져 있으면 토큰 요청에 꼭 필요하다.
    이메일은 사용자가 동의했고 카카오가 유효·인증됐다고 한 값만 쓴다 (없어도 로그인은 된다).
    """

    name = "kakao"

    def __init__(
        self,
        client_id: str,
        client_secret: str = "",
        *,
        timeout_s: float = 10.0,
        opener: Any = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen

    @property
    def configured(self) -> bool:  # type: ignore[override]
        return bool(self.client_id.strip())

    def authorization_url(
        self, state: str, redirect_uri: str, code_challenge: str | None = None
    ) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
        }
        if code_challenge:
            params |= {"code_challenge": code_challenge, "code_challenge_method": "S256"}
        return f"{KAKAO_AUTH_URL}?{urllib.parse.urlencode(params)}"

    def _json(self, req: urllib.request.Request) -> dict:
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise OAuthError(f"카카오 로그인 오류 ({e.code})", 502) from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise OAuthError("카카오 로그인 서버에 연결하지 못했어요", 502) from e

    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> OAuthIdentity:
        if not code:
            raise OAuthError("인가 코드가 없어요", 400)
        if not self.configured:
            raise OAuthError("카카오 로그인 설정이 없어요", 503)
        form = {
            "grant_type": "authorization_code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "code": code,
        }
        if self.client_secret.strip():
            form["client_secret"] = self.client_secret
        if code_verifier:
            form["code_verifier"] = code_verifier
        token_req = urllib.request.Request(
            KAKAO_TOKEN_URL,
            data=urllib.parse.urlencode(form).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
            method="POST",
        )
        access_token = self._json(token_req).get("access_token")
        if not access_token:
            raise OAuthError("카카오 액세스 토큰을 받지 못했어요", 502)
        info = self._json(
            urllib.request.Request(
                KAKAO_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
            )
        )
        subject = info.get("id")
        if subject in (None, ""):
            raise OAuthError("카카오 사용자 식별자를 받지 못했어요", 502)
        account = info.get("kakao_account") or {}
        profile = account.get("profile") or {}
        email = account.get("email")
        if not (email and account.get("is_email_valid") and account.get("is_email_verified")):
            email = None
        return OAuthIdentity(
            provider="kakao",
            subject=str(subject),
            email=email,
            name=profile.get("nickname"),
            picture=profile.get("profile_image_url"),
        )


class StubOAuthProvider(OAuthProvider):
    """로컬·테스트용. login → callback 리다이렉트가 실제 provider와 같은 모양이다.

    code는 `stub` 또는 `stub:<subject>:<email>` 모양을 받는다. 같은 subject면 같은 계정이다.
    """

    name = "stub"

    def __init__(
        self,
        *,
        subject: str = "stub-user",
        email: str = "stub@example.local",
        name: str = "테스트 사용자",
    ) -> None:
        self.subject = subject
        self.email = email
        self.name = name

    def authorization_url(
        self, state: str, redirect_uri: str, code_challenge: str | None = None
    ) -> str:
        query = urllib.parse.urlencode(
            {"code": f"stub:{self.subject}:{self.email}", "state": state}
        )
        sep = "&" if "?" in redirect_uri else "?"
        return f"{redirect_uri}{sep}{query}"

    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> OAuthIdentity:
        if not code:
            raise OAuthError("인가 코드가 없어요", 400)
        parts = code.split(":", 2)
        subject = parts[1] if len(parts) >= 2 and parts[0] == "stub" and parts[1] else self.subject
        email = parts[2] if len(parts) == 3 and parts[2] else self.email
        if subject == self.subject and email == self.email:
            name = self.name
        else:
            name = f"사용자 {subject}"
        return OAuthIdentity(provider="stub", subject=subject, email=email or None, name=name)


def make_provider(settings: Any) -> OAuthProvider:
    mode = str(getattr(settings, "auth_provider", "auto") or "auto").lower()
    cid = getattr(settings, "google_oauth_client_id", "") or ""
    secret = getattr(settings, "google_oauth_client_secret", "") or ""
    if mode == "stub":
        return StubOAuthProvider(
            subject=getattr(settings, "stub_oauth_subject", "stub-user"),
            email=getattr(settings, "stub_oauth_email", "stub@example.local"),
            name=getattr(settings, "stub_oauth_name", "테스트 사용자"),
        )
    if mode == "google" or (mode == "auto" and cid and secret):
        return GoogleOAuthProvider(cid, secret)
    return StubOAuthProvider(
        subject=getattr(settings, "stub_oauth_subject", "stub-user"),
        email=getattr(settings, "stub_oauth_email", "stub@example.local"),
        name=getattr(settings, "stub_oauth_name", "테스트 사용자"),
    )


def make_kakao_provider(settings: Any) -> OAuthProvider | None:
    """카카오 로그인 provider. KAKAO_LOGIN_ENABLED가 켜져 있고 REST API 키가 있을 때만 만든다.

    같은 REST API 키를 카카오 로컬 검색에도 쓰므로, 키만 있다고 로그인 버튼을 켜지 않는다
    (카카오 콘솔에서 카카오 로그인을 켜고 Redirect URI를 등록한 뒤 이 값을 켠다).
    AUTH_PROVIDER=stub 이면 로컬·테스트용 stub으로 같은 흐름을 돈다.
    """
    mode = str(getattr(settings, "auth_provider", "auto") or "auto").lower()
    if mode == "stub":
        return StubOAuthProvider(
            subject=getattr(settings, "stub_oauth_subject", "stub-user"),
            email=getattr(settings, "stub_oauth_email", "stub@example.local"),
            name=getattr(settings, "stub_oauth_name", "테스트 사용자"),
        )
    key = str(getattr(settings, "kakao_rest_api_key", "") or "").strip()
    if not getattr(settings, "kakao_login_enabled", False) or not key:
        return None
    return KakaoOAuthProvider(key, str(getattr(settings, "kakao_client_secret", "") or ""))

"""계정·OAuth 어댑터 (Wave 1 / 06).

- models.py   OAuthIdentity, User
- provider.py GoogleOAuthProvider, KakaoOAuthProvider, StubOAuthProvider, make_provider
- session.py  SessionRegistry/PgSessionRegistry의 계정 연결 (user_for_session, login_with_oauth)
"""

from .models import OAuthIdentity, User
from .provider import (
    GoogleOAuthProvider,
    KakaoOAuthProvider,
    OAuthError,
    OAuthProvider,
    StubOAuthProvider,
    make_kakao_provider,
    make_provider,
    new_pkce_pair,
)

__all__ = [
    "GoogleOAuthProvider",
    "KakaoOAuthProvider",
    "OAuthError",
    "OAuthIdentity",
    "OAuthProvider",
    "StubOAuthProvider",
    "User",
    "make_kakao_provider",
    "make_provider",
    "new_pkce_pair",
]

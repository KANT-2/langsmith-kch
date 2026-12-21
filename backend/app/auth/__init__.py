"""계정·OAuth 어댑터 (Wave 1 / 06).

- models.py   OAuthIdentity, User
- provider.py GoogleOAuthProvider, StubOAuthProvider, make_provider
- session.py  SessionRegistry/PgSessionRegistry의 계정 연결 (user_for_session, login_with_oauth)
"""

from .models import OAuthIdentity, User
from .provider import (
    GoogleOAuthProvider,
    OAuthError,
    OAuthProvider,
    StubOAuthProvider,
    make_provider,
    new_pkce_pair,
)

__all__ = [
    "GoogleOAuthProvider",
    "OAuthError",
    "OAuthIdentity",
    "OAuthProvider",
    "StubOAuthProvider",
    "User",
    "make_provider",
    "new_pkce_pair",
]

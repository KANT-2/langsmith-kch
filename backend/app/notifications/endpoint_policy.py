"""Web Push 구독 주소 정책 (SSRF 방지).

브라우저 Push API가 돌려주는 주소는 정해진 푸시 서비스뿐이라, 서버가 아무 https 주소로나
POST하게 두지 않는다. 등록할 때와 보낼 때 모두 검사한다(이미 저장된 옛 구독도 막힘).

- https만, 포트는 기본(443)만, 사용자 정보(user:pass@) 금지
- 호스트는 IP 리터럴 금지, 알려진 푸시 서비스 도메인(또는 그 하위 도메인)만
- 이름 기반 허용 목록이라 DNS 재해석으로 내부 주소를 가리키게 만드는 우회도 막힌다
  (공격자가 이 도메인들의 DNS를 바꿀 수 없음). 발송은 리디렉트를 따라가지 않는다.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

# Chrome·Edge(FCM), Firefox(autopush), Safari(Apple), 구형 Edge(WNS)
DEFAULT_PUSH_HOSTS: tuple[str, ...] = (
    "fcm.googleapis.com",
    "android.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "push.apple.com",
    "notify.windows.com",
)


class PushEndpointRejected(ValueError):
    pass


def _host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    return any(host == a or host.endswith("." + a) for a in allowed)


def check_push_endpoint(endpoint: str, allowed: tuple[str, ...] | None = None) -> str:
    """허용되면 그대로 돌려주고, 아니면 PushEndpointRejected (사유 코드만, 주소는 안 담음)."""
    allowed = tuple(allowed or DEFAULT_PUSH_HOSTS)
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError as e:
        raise PushEndpointRejected("malformed") from e
    if parts.scheme != "https":
        raise PushEndpointRejected("scheme")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise PushEndpointRejected("userinfo")
    if port not in (None, 443):
        raise PushEndpointRejected("port")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise PushEndpointRejected("host")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise PushEndpointRejected("ip_literal")
    if not _host_allowed(host, allowed):
        raise PushEndpointRejected("host_not_allowed")
    return endpoint

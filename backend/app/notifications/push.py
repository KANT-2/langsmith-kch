"""Web Push 발송 (VAPID · Wave 3 / 09).

- VAPID 공개키/개인키/주체는 env `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT`
  (app/config.py Settings). 키가 없으면 발송하지 않고 인앱 폴백으로 돌려준다
- 실제 발송은 `pywebpush`를 쓰는 PyWebPushTransport. 테스트는 transport를 바꿔 끼워
  보낸 payload를 검증하고, 실패·키 미설정 시 인앱 폴백을 확인한다
- 실패(404/410)한 구독은 지운다. 그 밖의 실패도 알림은 인앱 알림함에 그대로 남는다
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from app.approval.store import KST, now
from app.notifications import catalog as cat
from app.notifications import store as nstore
from app.notifications.endpoint_policy import PushEndpointRejected, check_push_endpoint

DEFAULT_SUBJECT = "mailto:admin@example.com"


@dataclass(frozen=True)
class VapidConfig:
    public_key: str = ""
    private_key: str = ""
    subject: str = DEFAULT_SUBJECT

    @property
    def configured(self) -> bool:
        return bool(self.public_key and self.private_key)


class PushTransport(Protocol):
    """구독 하나에 payload를 보낸다. 결과는 {"ok": bool, "status_code": int|None, "error": str}."""

    def send(self, subscription: dict, payload: dict, vapid: VapidConfig) -> dict: ...


def _no_redirect_session():
    """리디렉트를 따라가지 않는 requests 세션 (허용 도메인 밖으로 끌려가지 않게)."""
    import requests

    session = requests.Session()
    session.max_redirects = 0
    return session


class PyWebPushTransport:
    """pywebpush 기반 실제 발송. 네트워크·키 오류는 예외 대신 결과 dict로 돌려준다."""

    def send(self, subscription: dict, payload: dict, vapid: VapidConfig) -> dict:
        try:
            from pywebpush import webpush
        except Exception as e:  # pragma: no cover - 의존성이 없을 때
            return {"ok": False, "status_code": None, "error": f"pywebpush_import:{e}"}
        info = {
            "endpoint": subscription["endpoint"],
            "keys": subscription["keys"],
        }
        if subscription.get("expiration_time") is not None:
            info["expirationTime"] = subscription["expiration_time"]
        try:
            webpush(
                subscription_info=info,
                requests_session=_no_redirect_session(),
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=vapid.private_key,
                vapid_claims={"sub": vapid.subject},
                timeout=10,
            )
            return {"ok": True, "status_code": 201, "error": None}
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            return {"ok": False, "status_code": status, "error": type(e).__name__}


def vapid_config(settings: Any = None) -> VapidConfig:
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    return VapidConfig(
        public_key=getattr(settings, "vapid_public_key", "") or "",
        private_key=getattr(settings, "vapid_private_key", "") or "",
        subject=getattr(settings, "vapid_subject", "") or DEFAULT_SUBJECT,
    )


def push_capable(code: str) -> bool:
    """카탈로그 채널이 인앱 전용이 아니면 푸시를 시도한다 (인앱 알림함에는 항상 남는다)."""
    e = cat.CATALOG.get(code)
    return e is not None and e.channel != "인앱"


def payload_for(item: dict) -> dict:
    """서비스 워커에 넘기는 payload. 잠금화면 상세 숨김은 클라이언트가 설정으로 처리한다."""
    return {
        "notification_id": item.get("notification_id"),
        "code": item.get("code"),
        "title": item.get("title"),
        "body": item.get("body"),
        "target": item.get("target") or {},
    }


def send_notification(
    store,
    item: dict,
    *,
    settings: Any = None,
    transport: PushTransport | None = None,
    at=None,
) -> dict:
    """알림 1건을 이 세션의 모든 구독으로 Web Push 발송한다.

    키 미설정·구독 없음·발송 실패는 모두 인앱 폴백을 표시하고 알림함 항목은 그대로 둔다.
    """
    nid = str(item.get("notification_id", ""))
    code = str(item.get("code", ""))
    base = {
        "notification_id": nid,
        "code": code,
        "sent": 0,
        "failed": 0,
        "fallback": None,
        "reason": None,
        "results": [],
    }
    subs = nstore.list_push_subscriptions(store)
    at = at or now()
    expired = nstore.cleanup_expired_subscriptions(store, now_epoch_s=at.timestamp())
    base["pruned_expired"] = expired
    if expired:
        subs = nstore.list_push_subscriptions(store)
    if not subs:
        return {**base, "fallback": "in_app", "reason": "no_subscription"}
    vapid = vapid_config(settings)
    if not vapid.configured:
        return {**base, "fallback": "in_app", "reason": "vapid_unconfigured"}
    transport = transport or PyWebPushTransport()
    payload = payload_for(item)
    sent = failed = 0
    results = []
    for sub in subs:
        attempts = 0
        try:
            check_push_endpoint(str(sub.get("endpoint", "")))
        except PushEndpointRejected as e:
            # 정책 이전에 저장된 구독이라도 내부 주소로는 보내지 않는다
            res = {"ok": False, "status_code": None, "error": f"endpoint_rejected:{e}"}
        else:
            # 일시적 실패(네트워크·5xx)는 한 번만 다시 보낸다. 404/410은 바로 정리한다
            for _attempt in range(2):
                res = transport.send(sub, payload, vapid)
                attempts += 1
                status_code = res.get("status_code")
                retryable = not res.get("ok") and (status_code is None or int(status_code) >= 500)
                if not retryable:
                    break
        ok = bool(res.get("ok"))
        results.append(
            {
                "subscription_id": sub.get("subscription_id"),
                "ok": ok,
                "status_code": res.get("status_code"),
                "error": res.get("error"),
                "attempts": attempts,
            }
        )
        if ok:
            sent += 1
        else:
            failed += 1
            if res.get("status_code") in (404, 410):
                nstore.delete_push_subscription(store, str(sub.get("subscription_id")))
    day = at.astimezone(KST).date()
    with store.lock:
        store.put_doc(
            nstore.PUSH_LOG,
            f"{nid}|{day.isoformat()}",
            {
                "notification_id": nid,
                "code": code,
                "sent": sent,
                "failed": failed,
                "at": at.isoformat(),
                "results": results,
            },
        )
    if sent == 0:
        fallback, reason = "in_app", "all_failed"
    elif failed:
        fallback, reason = "in_app", "partial_failure"
    else:
        fallback, reason = None, None
    return {
        **base,
        "sent": sent,
        "failed": failed,
        "results": results,
        "fallback": fallback,
        "reason": reason,
    }

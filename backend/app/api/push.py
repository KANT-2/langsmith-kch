"""Web Push 구독 API (Wave 3 / 09).

- GET    /api/push/vapid-public-key   VAPID 공개키 (키가 없으면 configured=false)
- POST   /api/push/subscriptions      브라우저 PushSubscription 등록 (endpoint 해시로 중복 제거)
- GET    /api/push/subscriptions      내 세션의 구독 목록
- DELETE /api/push/subscriptions/{id} 구독 해제
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from app.approval.store import now
from app.notifications import push as push_mod
from app.notifications import store as nstore
from app.schemas import PushSubscription, PushSubscriptionIn

from .deps import Store

router = APIRouter(prefix="/api/push", tags=["push"])


def _subscription_out(body: dict) -> dict:
    return {
        "subscription_id": body["subscription_id"],
        "endpoint": body["endpoint"],
        "keys": body["keys"],
        "expiration_time": body.get("expiration_time"),
        "user_agent": body.get("user_agent"),
        "created_at": body["created_at"],
        "updated_at": body["updated_at"],
    }


@router.get("/vapid-public-key")
def get_vapid_public_key(request: Request):
    """VAPID 공개키. 서비스 워커 구독에 쓴다. 키가 없으면 configured=false (인앱만)."""
    settings = getattr(request.app.state, "settings", None)
    cfg = push_mod.vapid_config(settings)
    return {
        "public_key": cfg.public_key,
        "configured": cfg.configured,
        "subject": cfg.subject,
    }


@router.get("/status")
def push_status(request: Request, store: Store):
    """발송 설정·구독 상태. 알림 권한은 브라우저가 갖고 화면이 Notification.permission을 본다."""
    settings = getattr(request.app.state, "settings", None)
    cfg = push_mod.vapid_config(settings)
    expired = nstore.cleanup_expired_subscriptions(store)
    subs = nstore.list_push_subscriptions(store)
    return {
        "configured": cfg.configured,
        "public_key": cfg.public_key,
        "subject": cfg.subject,
        "subscription_count": len(subs),
        "expired_pruned": expired,
        "service_worker": "/sw.js",
    }


@router.post("/subscriptions", response_model=PushSubscription, status_code=201)
def subscribe(body: PushSubscriptionIn, store: Store, response: Response):
    """브라우저 구독을 저장한다. 같은 endpoint는 한 건으로 갱신한다 (201 새로 / 200 갱신)."""
    sub_id = nstore.subscription_id_for(body.endpoint)
    at = now().isoformat()
    existing = nstore.get_push_subscription(store, sub_id)
    created_at = existing.get("created_at", at) if existing else at
    saved = nstore.save_push_subscription(
        store,
        {
            "subscription_id": sub_id,
            "endpoint": body.endpoint,
            "keys": body.keys.model_dump(mode="json"),
            "expiration_time": body.expiration_time,
            "user_agent": body.user_agent,
            "created_at": created_at,
            "updated_at": at,
        },
    )
    response.status_code = 200 if existing else 201
    return PushSubscription.model_validate(_subscription_out(saved))


@router.get("/subscriptions")
def list_subscriptions(store: Store):
    # 만료된 구독은 목록에서도 정리한다
    nstore.cleanup_expired_subscriptions(store)
    subs = nstore.list_push_subscriptions(store)
    return {
        "count": len(subs),
        "items": [
            {
                "subscription_id": s["subscription_id"],
                "endpoint": s["endpoint"],
                "expiration_time": s.get("expiration_time"),
                "created_at": s["created_at"],
                "updated_at": s["updated_at"],
            }
            for s in subs
        ],
    }


@router.delete("/subscriptions/{subscription_id}")
def unsubscribe(subscription_id: str, store: Store):
    if nstore.get_push_subscription(store, subscription_id) is None:
        raise HTTPException(404, f"구독 없음: {subscription_id}")
    nstore.delete_push_subscription(store, subscription_id)
    return {"subscription_id": subscription_id, "deleted": True}

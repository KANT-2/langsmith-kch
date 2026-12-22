"""Web Push 구독 (VAPID · Push API). 브라우저의 PushSubscription 모양."""

from pydantic import AwareDatetime, Field, model_validator

from .common import Schema


class PushKeys(Schema):
    """브라우저가 만든 키. p256dh = P-256 공개키(base64url), auth = 16바이트 비밀."""

    p256dh: str = Field(min_length=16, max_length=512)
    auth: str = Field(min_length=8, max_length=512)


class PushSubscriptionIn(Schema):
    """POST /api/push/subscriptions 본문 (브라우저 PushSubscription.toJSON())."""

    endpoint: str = Field(min_length=8, max_length=2048)
    expiration_time: float | None = None
    keys: PushKeys
    user_agent: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def _endpoint(self) -> "PushSubscriptionIn":
        from app.notifications.endpoint_policy import PushEndpointRejected, check_push_endpoint

        try:
            check_push_endpoint(self.endpoint)
        except PushEndpointRejected as e:
            # 주소 자체는 오류 메시지·로그에 넣지 않는다 (구독 주소는 기기 식별자)
            raise ValueError(f"브라우저 푸시 서비스 주소만 등록할 수 있어요 ({e})") from None
        return self


class PushSubscription(Schema):
    """저장된 구독. subscription_id는 endpoint 해시에서 나온다 (같은 기기는 하나)."""

    subscription_id: str
    endpoint: str
    keys: PushKeys
    expiration_time: float | None = None
    user_agent: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime

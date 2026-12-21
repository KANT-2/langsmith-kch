"""계정·OAuth 공용 모델. 비밀번호는 저장하지 않는다 (외부 OAuth 신원만 연결)."""

from datetime import datetime

from pydantic import AwareDatetime, Field

from app.schemas.common import Schema


class OAuthIdentity(Schema):
    """OAuth provider가 확인해 준 사용자 신원. 이메일은 없을 수 있다."""

    provider: str = "google"
    subject: str = Field(min_length=1, max_length=255)
    email: str | None = None
    name: str | None = None
    picture: str | None = None


class User(Schema):
    user_id: str
    email: str | None = None
    name: str | None = None
    provider: str = "google"
    created_at: AwareDatetime
    updated_at: AwareDatetime

    def public(self) -> dict:
        return {
            "user_id": self.user_id,
            "email": self.email,
            "name": self.name,
            "provider": self.provider,
            "created_at": self.created_at.isoformat(),
        }


def user_from_row(user_id: str, row: dict) -> User:
    return User.model_validate(
        {
            "user_id": user_id,
            "email": row.get("email"),
            "name": row.get("name"),
            "provider": row.get("provider", "google"),
            "created_at": row.get("created_at") or datetime.now().astimezone().isoformat(),
            "updated_at": row.get("updated_at") or row.get("created_at"),
        }
    )

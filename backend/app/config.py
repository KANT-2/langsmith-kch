"""환경 설정. 값은 레포 루트의 .env 또는 서버 환경변수에서 읽는다."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"

    langsmith_tracing: bool = False
    langsmith_project: str = "langsmith-kch"

    database_url: str = ""

    # 이용권 데이터 폴더 (Pass 모양 *.json). 비어 있으면 backend/tests/fixtures로 지정해 쓸 수 있다
    fixtures_dir: Path = ROOT_DIR / "data" / "fixtures"
    stub_step_delay_s: float = 0.4  # 가짜 파이프라인 단계 사이 쉬는 시간 (화면 확인용)
    # 근거 인용 없는 요청서도 승인 허용. 가짜 파이프라인으로 화면 만들 때만 켠다 (배포 금지)
    allow_incomplete_approval: bool = False

    cors_origins: list[str] = ["http://localhost:3000"]

    # 게스트 세션 (app/session.py). 배포(https)에서는 SESSION_COOKIE_SECURE=true
    session_ttl_s: int = 24 * 3600  # 마지막 사용 후 이 시간이 지나면 세션 삭제
    session_fresh_ttl_s: int = 600  # 만들고 한 번도 안 쓴 세션은 이만큼만 유지
    max_sessions: int = 500  # 꽉 차면 새 세션을 거절(503). 쓰는 세션은 밀어내지 않음
    session_create_limit: int = 10  # 같은 IP에서 session_create_window_s 동안 만들 수 있는 수
    session_create_window_s: int = 600
    # 앞단 프록시 수. 0 = 직접 노출(접속 IP 사용). N = X-Forwarded-For의 오른쪽에서 N번째 값 사용
    # (믿는 프록시가 덧붙인 값만 쓴다. 클라이언트가 보낸 왼쪽 값은 무시 → 위조로 429 우회 불가)
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    session_cookie_secure: bool = False
    # 화면과 API가 다른 사이트(도메인)면 "none" + secure=true. 같은 사이트면 "lax"
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    max_requests_per_session: int = 30
    max_tokens_per_session: int = 200_000


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""환경 설정. 값은 레포 루트의 .env 또는 서버 환경변수에서 읽는다."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    # 환불 답변 추출기 (S17). 모델이 비면 openai_model. mode: auto(키 있으면 live) · mock · live
    refund_extract_model: str = ""
    refund_extract_mode: str = "auto"

    langsmith_tracing: bool = False
    langsmith_project: str = "langsmith-kch"

    database_url: str = ""

    cors_origins: list[str] = ["http://localhost:3000"]
    max_requests_per_session: int = 30
    max_tokens_per_session: int = 200_000


@lru_cache
def get_settings() -> Settings:
    return Settings()

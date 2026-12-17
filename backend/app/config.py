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

    langsmith_tracing: bool = False
    langsmith_project: str = "langsmith-kch"

    database_url: str = ""

    # 이용권 데이터 폴더 (Pass 모양 *.json). 비어 있으면 backend/tests/fixtures로 지정해 쓸 수 있다
    fixtures_dir: Path = ROOT_DIR / "data" / "fixtures"
    stub_step_delay_s: float = 0.4  # 가짜 파이프라인 단계 사이 쉬는 시간 (화면 확인용)
    # 근거 인용 없는 요청서도 승인 허용. 가짜 파이프라인으로 화면 만들 때만 켠다 (배포 금지)
    allow_incomplete_approval: bool = False

    cors_origins: list[str] = ["http://localhost:3000"]
    max_requests_per_session: int = 30
    max_tokens_per_session: int = 200_000


@lru_cache
def get_settings() -> Settings:
    return Settings()

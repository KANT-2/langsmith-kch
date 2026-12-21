"""LangSmith 추적 메타데이터 (Wave 2 / 02b).

`OPENAI_API_KEY` 또는 `LANGSMITH_API_KEY`가 설정돼 있으면 LangGraph/Deep Agents 실행에
run_name·tags·metadata를 붙인다. 키가 없으면 빈 metadata로 돌린다. 메타데이터에는
식별자·버전·개수만 넣고 비밀값·사용자 원문·이름은 넣지 않는다.
"""

from __future__ import annotations

from typing import Any


def trace_config(
    *,
    run_name: str,
    tags: tuple[str, ...] | list[str] = (),
    metadata: dict[str, Any] | None = None,
    settings: Any = None,
) -> dict[str, Any]:
    """RunnableConfig 조각. 키가 있을 때만 모델·추적 정보를 metadata에 더한다."""
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    meta = {k: v for k, v in (metadata or {}).items() if v is not None}
    if getattr(settings, "openai_api_key", "") or getattr(settings, "langsmith_api_key", ""):
        meta["model"] = getattr(settings, "openai_model", None)
        meta["provider"] = "openai" if getattr(settings, "openai_api_key", "") else "none"
        meta["langsmith_tracing"] = bool(
            getattr(settings, "langsmith_tracing", False)
            and getattr(settings, "langsmith_api_key", "")
        )
        meta["langsmith_project"] = getattr(settings, "langsmith_project", None)
    return {"run_name": run_name, "tags": list(tags), "metadata": meta}

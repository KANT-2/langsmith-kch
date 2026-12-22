"""서비스 전체 AI 사용 한도 (상용 출시 차단 사유: 비용 한도).

세션별 한도(요청·토큰·음성 시간당)는 이미 있지만, 게스트 세션은 새로 만들 수 있어
세션 한도만으로는 하루 총비용을 묶지 못한다. 여기서 프로세스 전체의 하루(KST) 합계를 센다.

- LLM: 모델 호출 수와 토큰 수. LangChain 콜백으로 호출 **전에** 막는다(raise_error=True)
- 음성: STT·TTS 실제 호출 수
- 한도는 설정값(SERVICE_DAILY_*). 0이면 그 항목은 막지 않음. 키가 없으면(stub) 세지 않음
- 넘으면 ServiceBudgetExceeded → API는 429 service_budget_exceeded, 그래프는 실행 실패(HOLD)
- 단일 인스턴스 기준(Render 1대). 여러 대로 늘리면 Postgres 카운터로 옮겨야 한다
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

KST = timezone(timedelta(hours=9))


class ServiceBudgetExceeded(RuntimeError):
    def __init__(self, kind: str, used: int, limit: int) -> None:
        super().__init__(f"service_budget_exceeded:{kind}")
        self.kind, self.used, self.limit = kind, used, limit


@dataclass
class _Day:
    day: str = ""
    counts: dict[str, int] = field(default_factory=dict)


class ServiceBudget:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._day = _Day()

    @staticmethod
    def _limits(settings: Any) -> dict[str, int]:
        return {
            "llm_calls": int(getattr(settings, "service_daily_llm_calls", 0) or 0),
            "llm_tokens": int(getattr(settings, "service_daily_llm_tokens", 0) or 0),
            "voice_calls": int(getattr(settings, "service_daily_voice_calls", 0) or 0),
        }

    def _roll(self, now: datetime | None) -> None:
        today = (now or datetime.now(KST)).astimezone(KST).date().isoformat()
        if self._day.day != today:
            self._day = _Day(day=today)

    def charge(self, kind: str, units: int = 1, *, settings: Any = None, now=None) -> None:
        """미리 막는 항목(호출 수). 한도를 넘기면 세지 않고 예외."""
        if settings is None:
            from app.config import get_settings

            settings = get_settings()
        limit = self._limits(settings).get(kind, 0)
        with self._lock:
            self._roll(now)
            used = self._day.counts.get(kind, 0)
            if limit and used + units > limit:
                raise ServiceBudgetExceeded(kind, used, limit)
            self._day.counts[kind] = used + units

    def check(self, kind: str, *, settings: Any = None, now=None) -> None:
        """이미 넘긴 항목(토큰처럼 사후 집계)이면 다음 호출을 막는다."""
        if settings is None:
            from app.config import get_settings

            settings = get_settings()
        limit = self._limits(settings).get(kind, 0)
        with self._lock:
            self._roll(now)
            used = self._day.counts.get(kind, 0)
            if limit and used >= limit:
                raise ServiceBudgetExceeded(kind, used, limit)

    def add(self, kind: str, units: int, *, now=None) -> None:
        with self._lock:
            self._roll(now)
            self._day.counts[kind] = self._day.counts.get(kind, 0) + max(0, int(units))

    def snapshot(self, *, settings: Any = None) -> dict:
        if settings is None:
            from app.config import get_settings

            settings = get_settings()
        with self._lock:
            self._roll(None)
            return {
                "day": self._day.day,
                "used": dict(self._day.counts),
                "limits": self._limits(settings),
            }

    def reset(self) -> None:
        with self._lock:
            self._day = _Day()


SERVICE_BUDGET = ServiceBudget()


def _callback_base():
    from langchain_core.callbacks import BaseCallbackHandler

    return BaseCallbackHandler


class _ServiceBudgetCallback(_callback_base()):  # type: ignore[misc]
    """모델 호출 직전 호출 수·토큰 한도를 확인하고, 끝나면 실제 사용 토큰을 더한다."""

    raise_error = True  # 콜백 예외를 삼키지 않게 → 호출 자체가 일어나지 않는다

    def on_chat_model_start(self, serialized, messages, **kwargs):
        SERVICE_BUDGET.check("llm_tokens")
        SERVICE_BUDGET.charge("llm_calls")

    def on_llm_start(self, serialized, prompts, **kwargs):
        SERVICE_BUDGET.check("llm_tokens")
        SERVICE_BUDGET.charge("llm_calls")

    def on_llm_end(self, response, **kwargs):
        usage = (getattr(response, "llm_output", None) or {}).get("token_usage") or {}
        total = usage.get("total_tokens")
        if total is None:
            total = 0
            for gens in getattr(response, "generations", []) or []:
                for g in gens:
                    meta = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                    total += int(meta.get("total_tokens", 0) or 0)
        SERVICE_BUDGET.add("llm_tokens", int(total or 0))


def service_callbacks() -> list:
    """실제 모델(ChatOpenAI·init_chat_model)에 붙이는 콜백 목록."""
    return [_ServiceBudgetCallback()]

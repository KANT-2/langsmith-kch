"""서비스 전체 하루 AI 사용 한도 (상용 출시 차단 사유: 비용 한도)."""

from datetime import datetime, timedelta

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.config import get_settings
from app.usage.service_budget import (
    KST,
    SERVICE_BUDGET,
    ServiceBudgetExceeded,
    service_callbacks,
)
from app.voice import provider as vp


@pytest.fixture(autouse=True)
def _fresh():
    SERVICE_BUDGET.reset()
    yield
    SERVICE_BUDGET.reset()


def test_llm_call_is_blocked_before_it_happens(monkeypatch):
    monkeypatch.setattr(get_settings(), "service_daily_llm_calls", 2)
    model = FakeListChatModel(responses=["a", "b", "c"], callbacks=service_callbacks())
    assert model.invoke("hi").content == "a"
    assert model.invoke("hi").content == "b"
    with pytest.raises(ServiceBudgetExceeded):
        model.invoke("hi")
    # 막힌 호출은 세지 않는다 (응답 목록에서 'c'를 소비하지 않음)
    assert SERVICE_BUDGET.snapshot()["used"]["llm_calls"] == 2


def test_token_total_blocks_next_call(monkeypatch):
    monkeypatch.setattr(get_settings(), "service_daily_llm_tokens", 100)
    SERVICE_BUDGET.add("llm_tokens", 100)
    model = FakeListChatModel(responses=["a"], callbacks=service_callbacks())
    with pytest.raises(ServiceBudgetExceeded) as e:
        model.invoke("hi")
    assert e.value.kind == "llm_tokens"


def test_day_rolls_over_in_kst(monkeypatch):
    monkeypatch.setattr(get_settings(), "service_daily_voice_calls", 1)
    d1 = datetime(2026, 12, 22, 23, 59, tzinfo=KST)
    SERVICE_BUDGET.charge("voice_calls", now=d1)
    with pytest.raises(ServiceBudgetExceeded):
        SERVICE_BUDGET.charge("voice_calls", now=d1)
    SERVICE_BUDGET.charge("voice_calls", now=d1 + timedelta(minutes=2))


def test_zero_means_unlimited(monkeypatch):
    monkeypatch.setattr(get_settings(), "service_daily_llm_calls", 0)
    for _ in range(50):
        SERVICE_BUDGET.charge("llm_calls")


def test_real_voice_provider_refuses_without_network(monkeypatch):
    """OpenAI 음성 호출은 한도를 넘으면 네트워크에 닿기 전에 막힌다."""
    monkeypatch.setattr(get_settings(), "service_daily_voice_calls", 1)
    SERVICE_BUDGET.charge("voice_calls")
    p = vp.OpenAIVoiceProvider(api_key="sk-test-not-used")
    monkeypatch.setattr(p, "_open", lambda *a, **k: pytest.fail("network must not be touched"))
    with pytest.raises(ServiceBudgetExceeded):
        p.synthesize("안녕")


def test_api_answers_429_for_every_new_session(client, monkeypatch):
    """세션을 새로 만들어도 서비스 한도는 그대로라 429."""
    monkeypatch.setattr(get_settings(), "service_daily_voice_calls", 1)
    SERVICE_BUDGET.charge("voice_calls")

    class Over:
        name = "openai"

        def synthesize(self, *a, **k):
            SERVICE_BUDGET.charge("voice_calls")

        transcribe = synthesize

    monkeypatch.setattr(client.app.state, "voice_provider", Over(), raising=False)
    r = client.post("/api/voice/briefing", json={})
    assert r.status_code == 429, r.text
    assert r.json()["error"] == "service_budget_exceeded"
    assert r.headers["retry-after"] == "3600"

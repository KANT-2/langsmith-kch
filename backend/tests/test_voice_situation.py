"""대화가 목록을 읽지 않고 상황을 풀어 말하는지 (12/23 여름 점검). 모델 없음."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app import demo_story
from app.approval.store import KST, InMemoryStore
from app.config import ROOT_DIR
from app.voice import assistant, luna, situation

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=KST)


@pytest.fixture()
def store():
    made = InMemoryStore()
    demo_story.fill(made, ROOT_DIR / "data" / "demo")
    return made


def _ask(store, message, **kw):
    settings = SimpleNamespace(openai_api_key="", agent_chat_max_requests_per_hour=1000)
    return assistant.run_chat(store, message, settings=settings, now_dt=NOW, **kw)


def test_situation_puts_dated_work_first_and_uses_what_is_left(store):
    rows = situation.build(store, NOW)
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert "모레(12월 25일)에 이번 달 할부 원금 약 40만 원" in rows[0]["what"]
    swim = next(r for r in rows if "스윔센터" in r["what"])
    assert "32만 원" in swim["what"] and "40만 원은 이미" in swim["why"][0]
    assert swim["urgency"] == "waiting"  # 다음 확인일 전이면 재촉하지 않는다


def test_passed_refund_day_becomes_the_first_thing(store):
    later = NOW + timedelta(days=30)
    top = situation.build(store, later)[0]
    assert top["urgency"] == "now"


@pytest.mark.parametrize(
    "question", ["뭐부터 해야 해?", "급한 거 있어?", "오늘 할 일 알려줘", "지금 상황 어때?"]
)
def test_priority_questions_explain_instead_of_listing(store, question):
    out = _ask(store, question)
    assert out["intent"] == "overview"
    assert "모레(12월 25일)" in out["reply"] and "온유 필라테스" in out["reply"]
    assert "등록된 이용권은" not in out["reply"]


def test_notification_reply_starts_with_the_situation(store):
    reply = _ask(store, "새 알림 있어?")["reply"]
    assert reply.index("온유 필라테스") < reply.index("알림은")


def test_change_and_send_requests_are_still_guarded(store):
    assert _ask(store, "급한 요청서 승인해 줘")["pending_confirmation"] is not None
    assert _ask(store, "센터에 먼저 할 말 문자 보내줘")["blocked"] is not None


def test_model_always_sees_the_situation_even_when_data_is_long(store):
    context, _ = assistant._llm_context(store, None, NOW)
    context["notifications"] = context["notifications"] * 40
    human = luna.build_messages("새 알림 있어?", context=context, history=[])[1][1]
    assert "…(생략)" in human
    first = json.dumps(context["situation"][0]["what"], ensure_ascii=False)
    assert first in human
    assert "situation" in luna.SYSTEM_PROMPT


def test_this_months_bill_is_not_the_whole_balance(store):
    top = situation.build(store, NOW)[0]
    assert "160만 원" not in top["what"] and "모두 160만 원" in top["why"][0]


def test_a_named_pass_answers_how_many_are_left(store):
    out = _ask(store, "모아짐 몇 번 남았어?")
    assert out["intent"] == "passes" and [p["pass_id"] for p in out["data"]["passes"]] == [
        "minji-pt"
    ]
    assert "남은 횟수는" in out["reply"]


def test_nothing_to_do_is_said_plainly():
    assert situation.build(InMemoryStore(), NOW) == []
    assert situation.say([]) == "지금 급하게 챙길 일은 없어요."

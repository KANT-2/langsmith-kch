"""대화에서 돈을 물을 때 어느 약속 이야기인지 (12/23 직접 써보기 A6·A7·A8). 모델 없음."""

from types import SimpleNamespace

import pytest

from app import demo_story
from app.approval.store import InMemoryStore
from app.config import ROOT_DIR
from app.voice.assistant import run_chat


@pytest.fixture(scope="module")
def store():
    made = InMemoryStore()
    demo_story.fill(made, ROOT_DIR / "data" / "demo")
    return made


def _ask(store, message, **kw):
    settings = SimpleNamespace(openai_api_key="", agent_chat_max_requests_per_hour=1000)
    return run_chat(store, message, settings=settings, **kw)


def test_money_owed_by_a_person_is_a_loan_question(store):
    out = _ask(store, "서준한테 받을 돈 얼마야?")
    assert out["intent"] == "loans"
    assert "서준에게 받을 돈은 2,000,000원" in out["reply"] and "2027-06-30" in out["reply"]
    assert "스윔센터" not in out["reply"]


@pytest.mark.parametrize(
    "question", ["남은 할부 얼마야?", "할부 남은 거 있어?", "카드값 얼마 남았어?"]
)
def test_installment_question_lists_every_pass_still_being_paid(store, question):
    out = _ask(store, question)
    ids = [a["pass_id"] for a in out["data"]["amounts"]]
    assert ids == ["minji-pilates", "minji-pet", "minji-english"]  # 가까운 결제일부터
    assert "3개" in out["reply"]
    for amount in ("1,600,000원", "233,333원", "750,000원"):
        assert amount in out["reply"]
    assert "스윔센터" not in out["reply"]


def test_named_pass_answers_only_that_pass(store):
    out = _ask(store, "온유 필라테스 할부 얼마 남았어?")
    assert [a["pass_id"] for a in out["data"]["amounts"]] == ["minji-pilates"]
    assert "1,600,000원 남았어요" in out["reply"] and "2026-12-25" in out["reply"]
    paid_off = _ask(store, "모아짐 할부 얼마 남았어?")
    assert "할부로 기록된 이용권은 없어요" in paid_off["reply"]


def test_refund_question_counts_money_already_received(store):
    reply = _ask(store, "얼마 돌려받아?")["reply"]
    assert "400,000원을 받았고, 320,000원을 더 기다리고 있어요" in reply
    assert "720,000원" not in reply


def test_closing_rumor_in_chat_leads_to_the_notice_screen(store):
    before = len(store.list_cases())
    out = _ask(store, "온유 필라테스 문 닫는대 어떡해?")
    assert out["data"]["next_step"] == {"kind": "add_notice", "pass_id": "minji-pilates"}
    assert "소식 넣기" in out["reply"] and "답할 수 없어요" not in out["reply"]
    assert _ask(store, "센터가 폐업한대")["data"]["next_step"]["pass_id"] is None
    assert "next_step" not in _ask(store, "오늘 날씨 어때?")["data"]
    assert len(store.list_cases()) == before  # 말만으로 사건을 만들지 않는다

"""심사위원 눈 점검(12/22)에서 나온 백엔드 문제의 회귀 시험. 가짜 모델만 쓴다 (네트워크·키 없음)."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app.api import stream as stream_api
from app.approval.store import InMemoryStore
from app.graph.classify import classify_rules, closure_hint
from app.graph.notice_graph import _seen
from app.main import app
from app.schemas import NoticeType, ProgressStep
from app.voice.assistant import _loans_reply, _money_reply
from tests.test_deep_agents_main import RecordingModel, _ai
from tests.test_flow import CLOSURE, _accept, drafts, notice

ROOT = Path(__file__).resolve().parents[2]


# --- A2 · A3 실행 안내 ---


def test_env_example_starts_without_a_database():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "DATABASE_URL=" in lines  # 값이 있으면 DB 없는 컴퓨터에서 서버가 꺼진다


def test_compose_builds_like_render_and_keeps_the_law_sources():
    backend = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"][
        "backend"
    ]
    assert backend["build"] == {"context": ".", "dockerfile": "backend/Dockerfile"}
    targets = [v.split(":")[1] for v in backend["volumes"]]
    assert targets == ["/app/app"]  # /app을 덮으면 /app/data/sources가 가려진다


# --- A6 종료처럼 읽히는 말 ---


@pytest.mark.parametrize(
    "body",
    [
        "더 이상 수업을 진행하기 어렵게 되었습니다. 12월 15일까지만 문을 엽니다.",
        "12월 15일까지만 문을 엽니다.",
        "센터를 정리하게 되었습니다.",
        "마지막 수업입니다. 이후 센터 정리합니다.",
        "12월 15일이 마지막 수업입니다.",
        "문이 잠겨 있어요.",
    ],
)
def test_closing_hints_ask_instead_of_staying_silent(client, body):
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert case["reasons"] == ["classification_uncertain"]
    assert drafts(client, case["case_id"]) == {}


@pytest.mark.parametrize(
    "body",
    [
        "이번 주 토요일 이벤트 수업이 있습니다.",
        "올해 마지막 수업입니다. 새해에 만나요.",
        "회원님들, 매트 정리 부탁드립니다.",
        "탈의실 문이 잠겨 있으니 데스크에 말씀해 주세요.",
        "이벤트는 12월 31일까지만 진행합니다.",
        "센터를 정리하지 않습니다.",
    ],
)
def test_everyday_notices_are_not_closing_hints(body):
    assert not closure_hint(body)


def test_hint_never_becomes_a_confirmed_closure():
    assert classify_rules("센터를 정리하게 되었습니다.").notice_type is NoticeType.OTHER


def test_hint_keeps_the_waiting_drafts(client):
    first = notice(client)["case"]
    before = drafts(client, first["case_id"])
    assert before
    assert notice(client, body="센터를 정리하게 되었습니다.")["case"]["decision"] == "HOLD"
    assert drafts(client, first["case_id"]) == before


# --- 실행 실패 뒤 같은 공지 ---


def test_same_notice_is_judged_again_after_an_execution_failure(client, monkeypatch):
    monkeypatch.setattr(app.state, "main_model", RecordingModel(responses=[_ai("")]), raising=False)
    failed = notice(client)["case"]
    assert (failed["decision"], failed["reasons"]) == ("HOLD", ["execution_failed"])
    # 실패가 이어지면 다시 HOLD. 억지로 ACTION이 되지 않는다
    assert notice(client)["case"]["reasons"] == ["execution_failed"]
    assert client.get("/api/outbox").json() == []

    app.state.main_model = None  # 원래 값으로 되돌리는 일은 위의 monkeypatch가 한다
    retried = notice(client)["case"]
    assert retried["decision"] == "ACTION" and drafts(client, retried["case_id"])
    # 성공한 뒤에는 예전처럼 중복이고, 실패한 사건의 기록은 그대로 남는다
    assert notice(client)["case"]["reasons"] == ["duplicate_notice"]
    assert client.get(f"/api/cases/{failed['case_id']}").json()["decision"] == "HOLD"


def test_running_notice_is_still_a_duplicate_but_a_crashed_one_is_not():
    store = InMemoryStore()
    store.mark_seen("pass-a", "h", "case-1")
    store.set_run("case-1", "running")
    assert _seen(store, "pass-a", "h")
    store.set_run("case-1", "error", "처리 중 문제가 생겼어요")
    assert not _seen(store, "pass-a", "h")


# --- B1 · B2 대화 ---


def _loan(client, role: str, who: str, principal: int):
    body = {"role": role, "counterparty_ref": who, "principal": principal, "due_on": "2027-01-25"}
    assert client.post("/api/loans", json=body).status_code == 201


def _ask(client, message: str) -> dict:
    return client.post("/api/agent/chat", json={"message": message}).json()


def test_loan_answer_names_the_person_and_the_direction(client):
    _loan(client, "lender", "친구 B", 300_000)
    _loan(client, "borrower", "친구 C", 50_000)
    reply = _ask(client, "친구 B 언제 갚기로 했지?")["reply"]
    assert reply == "친구 B에게 받을 돈은 300,000원이에요. 기한은 2027-01-25이에요."
    everyone = _ask(client, "빌려준 돈 알려줘")["reply"]
    assert "친구 B에게 받을 돈" in everyone and "친구 C에게 갚을 돈" in everyone


def test_loan_answer_does_not_guess_missing_or_finished_amounts():
    row = {"counterparty_ref": "친구 B", "role": "lender", "due_on": None, "balance": None}
    assert "아직 몰라요" in _loans_reply([row]) and "적혀 있지 않아요" in _loans_reply([row])
    assert "받을 돈은 다 받았어요" in _loans_reply([{**row, "balance": 0}])


def test_unknown_question_says_so_and_refund_question_reads_cases(client):
    weather = _ask(client, "오늘 날씨 어때?")
    assert weather["intent"] == "unknown" and weather["tool_calls"] == []
    assert "답할 수 없어요" in weather["reply"] and "이용권은" not in weather["reply"]
    assert _ask(client, "안녕")["reply"].startswith("안녕하세요.")
    assert _ask(client, "환불 언제 와?")["intent"] == "cases"
    assert _ask(client, "지금 뭐 있어?")["intent"] == "overview"


# --- U5 대화 되풀이와 금액 질문 (여름 점검 12/22) ---


def _follow(question: str, *turns: tuple[str, str]) -> str:
    """화면(frontend/lib/voice-agent.ts contextual)이 보내는 모양 그대로."""
    before = "\n".join(f"이전 질문: {me} / 답: {reply}" for me, reply in turns)
    return f"{before}\n지금 질문: {question}"


def test_amount_question_answers_both_amounts_without_a_promise(client):
    question = "센터가 문 닫는다는데 얼마 돌려받아?"
    before = _ask(client, question)
    assert before["intent"] == "money"
    assert "1,920,000원" in before["reply"] and "1,600,000원" in before["reply"]
    assert "다음 결제일은 2026-12-25" in before["reply"]
    assert "센터 공지를 넣어" in before["reply"] and "달라져요" in before["reply"]
    sentences = [s for s in before["reply"].split(". ") if s]
    assert len(sentences) == len(set(sentences))  # 같은 문장을 되풀이하지 않는다

    case = notice(client)["case"]
    after = _ask(client, question)
    assert [a["pass_id"] for a in after["data"]["amounts"]] == [case["pass_id"]]
    assert after["data"]["amounts"][0]["unused_value"] == case["money"]["unused_value"]
    assert "센터 공지를 넣어" not in after["reply"]
    assert client.get("/api/outbox").json() == []


def test_same_named_passes_are_said_once(client):
    reply = _ask(client, "내 이용권 남은 횟수 알려줘")["reply"]
    assert reply.count("A필라테스 연남점") == 1 and "32회, 32회, 0회, 기록 없음" in reply


def test_unknown_amount_is_not_made_up():
    row = {"label": "가상 센터", "paid_by": "", "settled": False, "basis": ""}
    row |= {"unused_value": None, "remaining_installment_principal": None}
    reply = _money_reply([row], "얼마야?", prepared=False)
    assert "계산하지 않았어요" in reply and "원이에요" not in reply


def test_follow_up_reads_only_the_current_question(client):
    alarm = ("새 알림 있어?", "지금은 알림이 없어요.")
    assert _ask(client, _follow("내 이용권 알려줘", alarm))["intent"] == "passes"
    assert _ask(client, _follow("오늘 날씨 어때?", alarm))["intent"] == "unknown"
    # 앞에서 막힌 말이 뒤 질문까지 막지 않는다. 지금 막힐 말은 그대로 막는다
    blocked = ("카톡 보내줘", "외부로 나가는 메시지 발송은 제가 바로 실행하지 않아요.")
    assert _ask(client, _follow("내 이용권 알려줘", blocked))["blocked"] is None
    assert _ask(client, _follow("50만원 송금해줘", alarm))["intent"] == "blocked_payment"


def test_follow_up_keeps_the_person_but_never_an_action(client):
    _loan(client, "lender", "친구 B", 300_000)
    _loan(client, "borrower", "친구 C", 50_000)
    turn = ("친구 B 언제 갚기로 했지?", "친구 B에게 받을 돈은 300,000원이에요.")
    out = _ask(client, _follow("그럼 지금 얼마 남았어?", turn))
    assert out["intent"] == "loans"
    assert "친구 B" in out["reply"] and "친구 C" not in out["reply"]
    # '승인해줘' 다음의 짧은 말이 승인으로 이어지지 않는다
    out = _ask(client, _follow("그럼 그렇게", ("요청서 승인해줘", "확인 카드를 봐 주세요.")))
    assert out["intent"] == "unknown" and out["pending_confirmation"] is None


def test_confirmation_card_shows_only_the_current_request(client):
    turn = ("새 알림 있어?", "지금은 알림이 없어요.")
    card = _ask(client, _follow("이용권 사용 1회 기록해줘", turn))["pending_confirmation"]
    assert card["details"]["message"] == "이용권 사용 1회 기록해줘"
    assert "이전 질문" not in card["summary"]


# --- 120초를 넘기는 처리 (여름 실측 130초) ---


def test_run_longer_than_two_minutes_is_not_reported_as_failed(client, monkeypatch):
    store = app.state.store
    _, case_id = _accept(store, CLOSURE)
    waited = 0.0

    async def sleep(seconds: float) -> None:  # 실제로 기다리지 않고 시간만 센다
        nonlocal waited
        waited += seconds
        if waited >= 180 and not store.events_of(case_id):
            store.emit(case_id, ProgressStep.CASE_DONE, "ACTION")
        await asyncio.sleep(0)

    monkeypatch.setattr(stream_api, "asyncio", SimpleNamespace(sleep=sleep))
    with client.stream("GET", f"/api/cases/{case_id}/stream") as r:
        steps = [ln for ln in r.iter_lines() if ln.startswith("event: ")]
    assert steps == ["event: case.done"] and waited >= 180

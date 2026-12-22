"""심사위원 눈 점검(12/22)에서 나온 백엔드 문제의 회귀 시험. 가짜 모델만 쓴다 (네트워크·키 없음)."""

from pathlib import Path

import pytest
import yaml

from app.approval.store import InMemoryStore
from app.graph.classify import classify_rules, closure_hint
from app.graph.notice_graph import _seen
from app.main import app
from app.schemas import NoticeType
from app.voice.assistant import _loans_reply
from tests.test_deep_agents_main import RecordingModel, _ai
from tests.test_flow import drafts, notice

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
    assert _ask(client, "환불 언제 와?")["intent"] == "cases"
    assert _ask(client, "지금 뭐 있어?")["intent"] == "overview"

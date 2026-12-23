"""실제 모델을 켰을 때 S01이 HOLD로 끝나던 원인의 회귀 시험 (12/22, 네트워크·실제 키 없음).

1. gpt-6-luna는 temperature=0을 400으로 거절한다 → 제품이 보내는 요청에 넣지 않는다
2. 교차 검토 한도(18번·20,000)가 세 역할의 정상 호출보다 작았다 → 전용 한도
3. draft_request의 경로 이름이 도구 설명에 없어 모델이 지어내면 검토 전체가 죽었다
4. 답변 길이 512에 약관 보고가 끊겨 메인이 같은 역할을 다시 불렀고, 위임 3번을 다 썼다
5. 0건 결과가 모델에게 빈 답으로 보여 같은 도구를 되풀이해 불렀고, 암호화된 생각 블록까지 세는
   토큰 예약이 한도를 넘었다
6. 마지막 답이 글자가 아니라 블록 목록이면(Responses API) 빈 답으로 보고 HOLD로 닫았다
7. 공지에 없는 연도를 모델이 지어냈다 (12월 15일 → 1212-12-15)
"""

import asyncio
import json
from datetime import date

import pytest
from langchain_core.messages import AIMessage

from app.agents import main_agent, request_writer
from app.agents.personal_budget import ExecutionBudget
from app.agents.tools import build_tools
from app.graph import classify, personal_step
from app.passes import ocr
from app.schemas import Route
from tests.test_deep_agents_main import USAGE, FakeSearcher, RecordingModel, _ai, _store, _task

MODEL = "gpt-6-luna"
KEY = "placeholder-not-a-key"


@pytest.fixture
def chat_models(monkeypatch):
    """제품 코드가 만든 진짜 ChatOpenAI 객체를 모은다 (요청은 보내지 않음)."""
    from langchain_openai import ChatOpenAI

    made = []
    original = ChatOpenAI.__init__

    def record(self, *args, **kwargs):
        original(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(ChatOpenAI, "__init__", record)
    return made


@pytest.mark.parametrize(
    "make",
    [
        lambda: classify.make_classifier(KEY, MODEL),
        lambda: personal_step.make_personal_model(KEY, MODEL),
        lambda: main_agent.make_main_model(KEY, MODEL),
    ],
    ids=["classify", "personal", "main_agent"],
)
def test_product_models_do_not_send_temperature(chat_models, make):
    make()
    assert len(chat_models) == 1
    payload = chat_models[0]._get_request_payload([("user", "공지")])
    assert payload["model"] == MODEL
    assert "temperature" not in payload


def test_request_writer_does_not_send_temperature(chat_models, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_MODEL", MODEL)
    get_settings.cache_clear()
    try:
        request_writer.default_generator()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert chat_models
    assert all("temperature" not in m._get_request_payload([("user", "x")]) for m in chat_models)


def test_vision_ocr_does_not_send_temperature(monkeypatch):
    sent = {}

    def capture(url, body, *args, **kwargs):
        sent.update(body)
        return {"choices": [{"message": {"content": json.dumps({"ok": True})}}]}

    parser = ocr.OpenAIVisionParser(KEY, MODEL)
    monkeypatch.setattr(parser, "_request_json", capture)
    assert parser._call([{"role": "user", "content": "x"}]) == {"ok": True}
    assert sent["model"] == MODEL and "temperature" not in sent


def _calls(prefix, *items):
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": args, "id": f"{prefix}{i}"}
            for i, (name, args) in enumerate(items)
        ],
        usage_metadata=USAGE,
    )


def _live_like_review():
    """12/22 실제 실행이 부른 순서(확인 6번·검색 4번)를 끝까지 이은 대본."""
    reads = ("get_contract", "get_payments", "get_usage", "get_preference", "get_memories")
    return [
        _task("contract_checker", "t1"),
        _calls("a", *[(n, {}) for n in reads]),
        _calls("b", ("get_memories", {})),
        _ai("계약 확인"),
        _task("rules_researcher", "t2"),
        _calls("c", *[("search_rules", {"query": q}) for q in ("해지", "환급", "약관", "할부")]),
        _calls("d", *[("read_source", {"article_id": a}) for a in ("a1", "a2", "a3", "a4")]),
        _ai("근거 확인"),
        _task("request_writer", "t3"),
        _calls("e", ("get_contract", {}), ("get_usage", {}), ("get_payments", {})),
        _calls(
            "f",
            ("draft_request", {"route": "business"}),
            ("draft_request", {"route": "card_company"}),
            ("build_evidence_list", {}),
        ),
        _ai("미리보기 준비"),
        _ai("세 결과 요약"),
    ]


def _run(budget=None):
    agent = main_agent.build_main_agent(
        RecordingModel(responses=_live_like_review()),
        _store(),
        "pass-a",
        searcher=FakeSearcher(),
        budget=budget,
    )
    return main_agent.run_main_agent(agent, "검토해 주세요"), agent.personal_budget


def test_default_review_budget_covers_three_real_roles():
    out, budget = _run()
    assert out["failure"] is None and out["delegations"] == 3
    assert 18 < budget.calls <= main_agent.REVIEW_MAX_CALLS
    assert budget.max_seconds == 90  # 시간 상한은 늘리지 않았다


def test_old_limit_reproduces_the_live_hold():
    out, budget = _run(ExecutionBudget(max_calls=18))
    assert out["failure"] == "TimeoutError" and out["plan"]["decision"] == "HOLD"
    assert budget.calls == 18


def test_draft_request_tells_the_model_the_valid_routes():
    tool = {t.name: t for t in build_tools(_store(), "pass-a")}["draft_request"]
    schema = json.dumps(tool.tool_call_schema.model_json_schema(), ensure_ascii=False)
    assert all(f'"{r.value}"' in schema for r in Route)
    assert tool.invoke({"route": "card_company"})["route"] == "card_company"
    with pytest.raises(ValueError):
        tool.invoke({"route": "card"})


def test_repeated_role_still_leaves_room_for_the_writer():
    """12/22 두 번째 실제 실행: 끊긴 약관 보고 때문에 rules_researcher를 두 번 불렀다."""
    responses = _live_like_review()
    again = [
        _task("rules_researcher", "t2b"),
        _calls("g", ("search_rules", {"query": "할부 지급거절"})),
        _ai("근거 재확인"),
    ]
    agent = main_agent.build_main_agent(
        RecordingModel(responses=responses[:8] + again + responses[8:]),
        _store(),
        "pass-a",
        searcher=FakeSearcher(),
    )
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] is None and out["delegations"] == 4


def _run_of_12_23():
    """12/23 실제 실행(46fd742): 약관 역할을 두 번 부르고 두 번 다 조항을 여러 개 읽었다."""
    script = _live_like_review()
    reads = [("read_source", {"article_id": f"a{i}"}) for i in range(1, 10)]
    first = [
        _task("rules_researcher", "t2"),
        _calls("c1", ("get_contract", {})),
        _calls("c2", ("search_rules", {"query": "해지"})),
        _calls("c3", ("search_rules", {"query": "할부"})),
        _calls("c4", *reads),
        _ai("근거 확인"),
    ]
    again = [
        _task("rules_researcher", "t4"),
        _calls("g1", ("search_rules", {"query": "지급거절"})),
        _calls("g2", ("search_rules", {"query": "환급"})),
        _calls("g3", *reads),
        _ai("근거 재확인"),
    ]
    responses = script[:4] + first + script[8:12] + again + script[12:]
    for i, message in enumerate(responses):
        block = {"type": "reasoning", "id": f"r{i}", "summary": [], "encrypted_content": "x" * 6000}
        text = [{"type": "text", "text": message.content}] if message.content else []
        responses[i] = message.model_copy(update={"content": [block, *text]})
    return responses


def test_asking_the_rules_role_twice_no_longer_runs_out_of_budget():
    outs = []
    for budget in (ExecutionBudget(max_calls=48, max_tokens=100_000, max_output_tokens=2048), None):
        agent = main_agent.build_main_agent(
            RecordingModel(responses=_run_of_12_23()),
            _store(),
            "pass-a",
            searcher=FakeSearcher(),
            budget=budget,
        )
        outs.append(main_agent.run_main_agent(agent, "검토해 주세요"))
    assert outs[0]["failure"] == "TimeoutError"  # 예전 한도: 요청서 없이 HOLD
    assert outs[1]["failure"] is None and outs[1]["delegations"] == 4


def test_budget_failure_is_not_retried_and_loads_no_sdk(monkeypatch):
    from app.agents import personal_skill

    monkeypatch.setattr(personal_skill, "_never_retried", lambda: pytest.fail("SDK를 읽음"))
    assert not personal_skill._is_retryable(TimeoutError("execution budget exhausted"))


def test_review_output_limit_reaches_the_request_and_personal_keeps_512():
    from app.agents.personal_budget import bounded_model

    model = main_agent.make_main_model(KEY, MODEL)
    review = bounded_model(model, main_agent.review_budget())
    assert review.max_tokens == main_agent.REVIEW_MAX_OUTPUT_TOKENS == 2048
    assert bounded_model(model, ExecutionBudget()).max_tokens == 512


def test_review_reserves_the_larger_output_before_sending():
    small, large = ExecutionBudget(max_calls=48, max_tokens=100_000), main_agent.review_budget()
    peaks = []
    for budget in (small, large):
        seen, reserve = [], budget.reserve
        budget.reserve = lambda n=0, r=reserve, s=seen: (s.append(n), r(n))[1]
        assert _run(budget)[0]["failure"] is None
        peaks.append(seen[0])
    assert peaks[1] - peaks[0] == 2048 - 512


@pytest.mark.parametrize(
    ("body", "answered", "expected"),
    [
        ("12월 15일부로 운영을 종료합니다.", date(1212, 12, 15), None),
        ("12월 15일부로 운영을 종료합니다.", date(2024, 12, 15), None),
        ("2026년 12월 15일부로 운영을 종료합니다.", date(2026, 12, 15), date(2026, 12, 15)),
        ("26.12.15부로 운영을 종료합니다.", date(2026, 12, 15), date(2026, 12, 15)),
        ("2026년 12월 20일 접수 후 1월 5일 운영을 종료합니다.", date(2027, 1, 5), date(2027, 1, 5)),
    ],
)
def test_ai_classifier_drops_years_the_notice_does_not_state(body, answered, expected):
    class Model:
        async def ainvoke(self, *_args, **_kwargs):
            return {
                "notice_type": "closure",
                "effective_on": answered,
                "is_official": True,
                "evidence_quote": "운영을 종료합니다.",
            }

    cls, by = asyncio.run(classify.LLMClassifier(Model())(body))
    assert by == classify.ClassifiedBy.AI
    assert cls.effective_on == expected


def test_empty_tool_result_is_visible_to_the_model():
    seen = []

    class Model(RecordingModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            seen.extend(m for m in messages if m.type == "tool" and m.name != "task")
            return super()._generate(messages, stop, run_manager, **kwargs)

    agent = main_agent.build_main_agent(
        Model(responses=_live_like_review()), _store(), "pass-a", searcher=FakeSearcher()
    )
    assert main_agent.run_main_agent(agent, "검토해 주세요")["failure"] is None
    empty = [m for m in seen if m.name in ("get_memories", "build_evidence_list")]
    assert {m.name for m in empty} == {"get_memories", "build_evidence_list"}
    assert all(m.content == main_agent.EMPTY_RESULT and m.status == "success" for m in empty)
    assert all(m.content for m in seen)


def test_encrypted_reasoning_blocks_fit_the_review_budget():
    """생각 블록(한 번에 3~11KB)이 쌓여도 정상 흐름이 토큰 예약에 막히지 않는다."""
    responses = _live_like_review()
    for i, message in enumerate(responses):
        block = {"type": "reasoning", "id": f"r{i}", "summary": [], "encrypted_content": "x" * 6000}
        text = [{"type": "text", "text": message.content}] if message.content else []
        responses[i] = message.model_copy(update={"content": [block, *text]})
    agent = main_agent.build_main_agent(
        RecordingModel(responses=responses), _store(), "pass-a", searcher=FakeSearcher()
    )
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] is None
    assert out["answer"] == "세 결과 요약"  # 블록 목록에서 글자만 꺼낸다 (생각 블록 제외)


def test_answer_with_only_reasoning_blocks_is_still_hold():
    block = {"type": "reasoning", "id": "r0", "summary": [], "encrypted_content": "x"}
    responses = _live_like_review()
    responses[-1] = responses[-1].model_copy(update={"content": [block]})
    agent = main_agent.build_main_agent(
        RecordingModel(responses=responses), _store(), "pass-a", searcher=FakeSearcher()
    )
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] == "invalid_agent_response" and out["plan"]["decision"] == "HOLD"

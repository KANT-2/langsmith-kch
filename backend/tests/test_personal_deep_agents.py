"""Deep Agents runtime: delegation limits, subagent isolation, safe host wrapper."""

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from test_personal_checklist import SILENT_FACTS, USAGE, _budget_model, _task_call

from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_policy import evaluate
from app.agents.personal_skill import build_personal_skill_agent, run_skill_agent

ROOT = Path(__file__).resolve().parents[2] / "skills"


def agent(responses, budget=None, **kw):
    return build_personal_skill_agent(
        _budget_model(responses), SILENT_FACTS, ROOT, budget=budget, **kw
    )


def ai(text):
    return AIMessage(content=text, usage_metadata=USAGE)


def test_second_delegation_is_refused_inside_budget():
    budget = ExecutionBudget()
    a = agent([_task_call(), ai("하위 결과"), _task_call(), ai("조용히 확인했어요.")], budget)
    out = a.invoke({"messages": [{"role": "user", "content": "확인"}]})
    tools = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert [m.status for m in tools] == ["success", "error"]
    assert "delegation limit" in str(tools[1].content)
    # main x3 model calls + 1 subagent model call + 2 task dispatches (one refused early)
    assert budget.calls >= 5


def test_no_delegation_when_limit_zero():
    a = agent([_task_call(), ai("조용히 확인했어요.")], ExecutionBudget(), max_delegations=0)
    out = a.invoke({"messages": [{"role": "user", "content": "확인"}]})
    tools = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert tools and tools[0].status == "error"


def test_subagent_cannot_delegate_again():
    # main -> task; subagent tries task again -> refused; subagent answers; main answers.
    a = agent(
        [_task_call(), _task_call(), ai("하위 결과"), ai("조용히 확인했어요.")], ExecutionBudget()
    )
    out = a.invoke({"messages": [{"role": "user", "content": "확인"}]})
    assert "하위 결과" in str([m.content for m in out["messages"] if isinstance(m, ToolMessage)])


def policy_call():
    return AIMessage(
        content="",
        tool_calls=[{"name": "check_personal_policy", "args": {}, "id": "policy"}],
        usage_metadata=USAGE,
    )


def test_host_wrapper_uses_verified_plan_and_drops_contradicting_text():
    ok = run_skill_agent(
        agent([policy_call(), ai("새 소식은 없어서 조용히 확인했어요.")]), SILENT_FACTS, "판단"
    )
    assert ok["plan"]["decision"] == "SILENT" and ok["explanation"] and ok["failure"] is None
    lie = run_skill_agent(agent([ai("ACTION으로 바로 보낼게요.")]), SILENT_FACTS, "판단")
    assert lie["plan"]["decision"] == "HOLD"
    assert lie["explanation"] is None and lie["failure"] == "contradicts_plan"


def test_subagent_result_cannot_change_decision():
    a = agent(
        [_task_call(), ai("하위: 이건 ACTION이야"), policy_call(), ai("조용히 확인했어요.")],
        ExecutionBudget(),
    )
    out = run_skill_agent(a, SILENT_FACTS, "판단")
    assert out["plan"]["decision"] == "SILENT" and out["delegations"] == 1


class Stub:
    def __init__(self, *effects):
        self.effects = list(effects)
        self.calls = 0

    def invoke(self, payload):
        self.calls += 1
        effect = self.effects.pop(0)
        if isinstance(effect, Exception):
            raise effect
        return effect


DONE = {
    "messages": [
        policy_call(),
        ToolMessage(
            content=json.dumps(evaluate(SILENT_FACTS).as_dict()),
            name="check_personal_policy",
            tool_call_id="policy",
        ),
        AIMessage(content="조용히 확인했어요."),
    ]
}


@pytest.mark.parametrize(
    "effects, failure, calls",
    [
        ([ConnectionError("x"), DONE], None, 2),  # one bounded retry
        ([ConnectionError("x"), ConnectionError("x")], "ConnectionError", 2),
        ([TimeoutError("budget")], "TimeoutError", 1),  # budget/timeouts never retried
        ([ValueError("provider usage unavailable")], "ValueError", 1),
        ([{"messages": []}], "invalid_agent_response", 1),
        ([{"messages": [AIMessage(content="")]}], "invalid_agent_response", 1),
    ],
)
def test_failures_hold_and_retry_is_bounded(effects, failure, calls):
    stub = Stub(*effects)
    out = run_skill_agent(stub, SILENT_FACTS, "판단")
    assert out["failure"] == failure and stub.calls == calls
    if failure:
        assert out["plan"]["decision"] == "HOLD" and out["plan"]["reason"] == "execution_failed"
        assert out["explanation"] is None


def test_action_facts_still_blocked_on_agent_failure():
    action = dict(SILENT_FACTS, related=True, verified_impact=True)
    out = run_skill_agent(Stub(TimeoutError("budget")), action, "판단")
    assert out["plan"]["decision"] == "HOLD"


def test_unauthorized_facts_raise_before_agent_runs():
    stub = Stub(DONE)
    with pytest.raises(PermissionError):
        run_skill_agent(stub, dict(SILENT_FACTS, authorized_owner_id="b"), "판단")
    assert stub.calls == 0


def test_missing_policy_tool_holds():
    out = run_skill_agent(agent([ai("확인했어요.")]), SILENT_FACTS, "판단")
    assert out["plan"]["decision"] == "HOLD"
    assert out["failure"] == "policy_tool_missing"


@pytest.mark.parametrize("call_id", ["policy", "forged"])
def test_policy_result_must_match_authorized_plan(call_id):
    result = {
        "messages": [
            policy_call(),
            ToolMessage(content="{}", name="check_personal_policy", tool_call_id=call_id),
            ai("확인했어요."),
        ]
    }
    out = run_skill_agent(Stub(result), SILENT_FACTS, "판단")
    assert out["plan"]["decision"] == "HOLD"
    assert out["failure"] in {"policy_tool_mismatch", "policy_tool_missing"}


def test_expired_host_budget_prevents_dispatch():
    stub = Stub(DONE)
    out = run_skill_agent(stub, SILENT_FACTS, "판단", budget=ExecutionBudget(max_seconds=0))
    assert out["failure"] == "TimeoutError" and stub.calls == 0
    assert out["plan"]["decision"] == "HOLD"


def test_tool_call_arguments_are_counted():
    from app.agents.personal_budget import token_upper_bound

    message = AIMessage(
        content="",
        tool_calls=[{"name": "task", "args": {"text": "가" * 1000}, "id": "t"}],
    )
    assert token_upper_bound([message]) >= 3000


# --- Reservation sized at the model call; overspend recorded; explanation; retries ------


def _recording_model(responses, sent, usage=None):
    """Fake provider that records the bytes it actually receives (messages + tools)."""
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.outputs import ChatGeneration, ChatResult

    from app.agents.personal_budget import token_upper_bound, tool_schema_upper_bound

    class Recorder(FakeMessagesListChatModel):
        max_tokens: int | None = None
        max_retries: int | None = None
        bound_tools: list = []

        def bind_tools(self, tools, **kwargs):
            object.__setattr__(self, "bound_tools", list(tools))
            return self

        def model_copy(self, *, update=None, deep=False):
            for key, value in (update or {}).items():
                object.__setattr__(self, key, value)
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            bound = token_upper_bound(messages) + tool_schema_upper_bound(self.bound_tools)
            sent.append(bound + 512)
            result = super()._generate(messages, stop, run_manager, **kwargs)
            spent = usage(bound) if usage else USAGE
            message = result.generations[0].message.model_copy(update={"usage_metadata": spent})
            return ChatResult(generations=[ChatGeneration(message=message)])

    return Recorder(responses=responses)


class LoggingBudget(ExecutionBudget):
    def extend(self, reservation, token_ceiling):
        self.__dict__.setdefault("ceilings", []).append(token_ceiling)
        return super().extend(reservation, token_ceiling)


def test_reservation_covers_the_request_actually_sent():
    """Deep Agents adds the skills index inside the user middleware; the reservation is
    raised at the model call, after every middleware, to cover what is really sent."""
    sent = []
    budget = LoggingBudget()
    model = _recording_model([AIMessage(content="조용히 확인했어요.")], sent)
    a = build_personal_skill_agent(model, SILENT_FACTS, ROOT, budget=budget)
    a.invoke({"messages": [{"role": "user", "content": "판단"}]})
    assert len(sent) == 1 and budget.ceilings[0] >= sent[0]
    assert budget.tokens == USAGE["input_tokens"] + USAGE["output_tokens"]


def test_request_beyond_budget_is_refused_before_sending():
    sent = []
    first = []
    budget = ExecutionBudget(max_tokens=7000)
    original = budget.reserve

    def reserve(ceiling=0):
        first.append(ceiling)
        return original(ceiling)

    budget.reserve = reserve
    model = _recording_model([AIMessage(content="조용히 확인했어요.")], sent)
    a = build_personal_skill_agent(model, SILENT_FACTS, ROOT, budget=budget)
    out = run_skill_agent(a, SILENT_FACTS, "판단", budget=budget)
    assert first and first[0] <= 7000  # the outer measurement alone would have fit
    assert out["failure"] == "TimeoutError" and sent == []


def test_honest_usage_within_sent_bound_settles():
    """Usage at 80% of the provable bound of what was sent no longer fails settle."""
    sent = []
    budget = ExecutionBudget()

    def usage(bound):
        spent = int(0.8 * bound)
        return {"input_tokens": spent, "output_tokens": 20, "total_tokens": spent + 20}

    model = _recording_model(
        [policy_call(), AIMessage(content="새 소식이 없어 조용히 확인했어요.")], sent, usage
    )
    a = build_personal_skill_agent(model, SILENT_FACTS, ROOT, budget=budget)
    out = run_skill_agent(a, SILENT_FACTS, "판단", budget=budget)
    assert out["failure"] is None and out["plan"]["decision"] == "SILENT"


def test_usage_beyond_reservation_is_recorded_then_fails_closed():
    sent = []
    budget = ExecutionBudget()

    def usage(bound):
        return {"input_tokens": 15000, "output_tokens": 600, "total_tokens": 15600}

    model = _recording_model([AIMessage(content="조용히 확인했어요.")], sent, usage)
    a = build_personal_skill_agent(model, SILENT_FACTS, ROOT, budget=budget)
    out = run_skill_agent(a, SILENT_FACTS, "판단", budget=budget)
    assert out["failure"] == "ValueError" and out["plan"]["decision"] == "HOLD"
    assert budget.tokens == 15600 and budget.closed is True
    with pytest.raises(TimeoutError):
        budget.reserve(0)


@pytest.mark.parametrize(
    "text",
    [
        "폐업이 확인됐어요. 지금 바로 환불 요청서를 업체에 보내세요.",
        "승인하면 제가 발송할게요.",
        "요청서를 작성해 보내 드릴게요.",
        "이용권 환불을 요청하세요.",
        "환불 요청서를 제출하세요.",
    ],
)
def test_silent_explanation_that_tells_user_to_send_is_rejected(text):
    messages = [*DONE["messages"][:2], AIMessage(content=text)]
    out = run_skill_agent(Stub({"messages": messages}), SILENT_FACTS, "판단")
    assert out["failure"] == "contradicts_plan" and out["explanation"] is None
    assert out["plan"]["decision"] == "HOLD"


@pytest.mark.parametrize(
    "text",
    ["새 소식이 없어 조용히 확인했어요.", "요청서를 보내지 않아도 돼요.", "보낼 필요가 없어요."],
)
def test_silent_explanation_without_request_instruction_passes(text):
    messages = [*DONE["messages"][:2], AIMessage(content=text)]
    out = run_skill_agent(Stub({"messages": messages}), SILENT_FACTS, "판단")
    assert out["failure"] is None and out["explanation"] == text


def _provider_errors():
    import anthropic
    import httpx
    import openai

    request = httpx.Request("POST", "https://provider.invalid")
    return request, openai, anthropic, httpx


@pytest.mark.parametrize("kind", ["openai", "anthropic", "httpx_connect", "httpx_connect_timeout"])
def test_provider_connection_errors_are_retried_once(kind):
    request, openai, anthropic, httpx = _provider_errors()
    error = {
        "openai": openai.APIConnectionError(request=request),
        "anthropic": anthropic.APIConnectionError(request=request),
        "httpx_connect": httpx.ConnectError("refused"),
        "httpx_connect_timeout": httpx.ConnectTimeout("connect"),
    }[kind]
    stub = Stub(error, DONE)
    out = run_skill_agent(stub, SILENT_FACTS, "판단")
    assert out["failure"] is None and stub.calls == 2
    failing = Stub(error, error)
    out = run_skill_agent(failing, SILENT_FACTS, "판단")
    assert out["plan"]["decision"] == "HOLD" and failing.calls == 2


@pytest.mark.parametrize("kind", ["openai", "anthropic", "httpx_read"])
def test_provider_timeouts_are_never_retried(kind):
    request, openai, anthropic, httpx = _provider_errors()
    error = {
        "openai": openai.APITimeoutError(request=request),
        "anthropic": anthropic.APITimeoutError(request=request),
        "httpx_read": httpx.ReadTimeout("read"),
    }[kind]
    stub = Stub(error, DONE)
    out = run_skill_agent(stub, SILENT_FACTS, "판단")
    assert out["plan"]["decision"] == "HOLD" and stub.calls == 1

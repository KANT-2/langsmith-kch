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

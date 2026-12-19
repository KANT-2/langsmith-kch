"""The default run budget (20,000 tokens, 12 calls, 90 s) as the host actually gets it.

Offline and deterministic: real reservation code and the real Deep Agents graph, with
scripted provider usage. Live token counts still need a provider key.
"""

import pytest
from langchain_core.messages import AIMessage
from test_personal_checklist import (
    SILENT_FACTS,
    ScriptedModel,
    _budget_model,
    _task_call,
    candidate,
)

from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_classifier import classify_message

# Assumed per-call usage; below every call's byte bound, as real usage must be.
REALISTIC = {"input_tokens": 2300, "output_tokens": 200, "total_tokens": 2500}


class TrackingBudget(ExecutionBudget):
    """Records the highest committed total (settled + pending) ever reached."""

    peak: int = 0
    worst_case: bool = False

    def settle(self, reservation: int, actual: int):
        if self.worst_case:  # provider spends every reserved token
            actual = self._pending[reservation]
        return super().settle(reservation, actual)

    def reserve(self, token_ceiling: int = 0):
        reservation = super().reserve(token_ceiling)
        self.peak = max(self.peak, self.tokens)
        return reservation


def test_default_limits_match_policy():
    budget = ExecutionBudget()
    assert (budget.max_tokens, budget.max_calls, budget.max_seconds) == (20000, 12, 90)


def test_classifier_notice_capacity_under_default_budget():
    # Korean is 3 UTF-8 bytes per character; the byte bound must fit in 20,000.
    fits = ScriptedModel(candidate(excerpt="폐업"))
    classify_message("폐업" + "가" * 5998, fits, budget=ExecutionBudget())
    assert fits.calls == 1

    too_long = ScriptedModel(candidate(excerpt="폐업"))
    with pytest.raises(TimeoutError):
        classify_message("폐업" + "가" * 6998, too_long, budget=ExecutionBudget())
    assert too_long.calls == 0  # refused before any provider call


def _skill_agent(responses, budget):
    from pathlib import Path

    from app.agents.personal_skill import build_personal_skill_agent

    root = Path(__file__).resolve().parents[2] / "skills"
    return build_personal_skill_agent(_budget_model(responses), SILENT_FACTS, root, budget=budget)


def _policy_call():
    return AIMessage(
        content="",
        tool_calls=[{"name": "check_personal_policy", "args": {}, "id": "p1"}],
        usage_metadata=REALISTIC,
    )


def test_policy_then_answer_fits_default_budget():
    from app.agents.personal_skill import run_skill_agent

    budget = TrackingBudget()
    agent = _skill_agent(
        [_policy_call(), AIMessage(content="조용히 확인했어요.", usage_metadata=REALISTIC)], budget
    )
    out = run_skill_agent(agent, SILENT_FACTS, "판단", budget=budget)
    assert out["failure"] is None and out["plan"]["decision"] == "SILENT"
    assert budget.tokens == 2 * REALISTIC["total_tokens"]
    assert budget.peak <= 20000


def _delegation_responses():
    return [
        _policy_call(),
        _task_call().model_copy(update={"usage_metadata": REALISTIC}),
        AIMessage(content="하위 결과", usage_metadata=REALISTIC),
        AIMessage(content="조용히 확인했어요.", usage_metadata=REALISTIC),
    ]


def test_one_delegation_fits_default_budget():
    from app.agents.personal_skill import run_skill_agent

    budget = TrackingBudget()
    out = run_skill_agent(
        _skill_agent(_delegation_responses(), budget), SILENT_FACTS, "판단", budget=budget
    )
    assert out["failure"] is None and out["delegations"] == 1
    assert budget.peak <= 20000


def test_worst_case_spending_holds_before_passing_20000():
    """If every call spent its full reservation, the run stops at the cap as HOLD."""
    from app.agents.personal_skill import run_skill_agent

    budget = TrackingBudget()
    budget.worst_case = True
    out = run_skill_agent(
        _skill_agent(_delegation_responses(), budget), SILENT_FACTS, "판단", budget=budget
    )
    assert budget.peak <= 20000 and budget.tokens <= 20000
    assert out["failure"] == "TimeoutError"
    assert out["plan"]["decision"] == "HOLD" and out["explanation"] is None


def test_explainer_is_offered_read_only_tools():
    from app.agents.personal_skill import READ_ONLY_TOOLS

    seen = []
    budget = ExecutionBudget()
    original = budget.reserve

    def spy(ceiling=0):
        seen.append(ceiling)
        return original(ceiling)

    budget.reserve = spy
    agent = _skill_agent(
        [AIMessage(content="조용히 확인했어요.", usage_metadata=REALISTIC)], budget
    )
    agent.invoke({"messages": [{"role": "user", "content": "확인"}]})
    assert READ_ONLY_TOOLS == {"ls", "read_file", "task", "check_personal_policy"}
    assert seen and seen[0] < 8000  # write/edit/delete/glob/grep schemas not reserved


def test_disallowed_tool_call_is_refused():
    from langchain_core.messages import ToolMessage

    write = AIMessage(
        content="",
        tool_calls=[{"name": "write_file", "args": {"file_path": "/x", "content": "y"}, "id": "w"}],
        usage_metadata=REALISTIC,
    )
    agent = _skill_agent(
        [write, AIMessage(content="끝", usage_metadata=REALISTIC)], ExecutionBudget()
    )
    out = agent.invoke({"messages": [{"role": "user", "content": "확인"}]})
    refused = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert refused and refused[0].status == "error" and "not available" in refused[0].content


# --- Host entry points never call the provider unbounded ----------------------------------

NOTICE_INPUT = dict(
    owner_id="a",
    authorized_owner_id="a",
    agreement_id="p",
    agreement_type="prepaid_pass",
    text="폐업합니다",
    as_of="2026-12-17",
    verified_related=True,
    verified_impact=True,
    remaining_sessions=2,
    verified_source=True,
)


class LimitRecorder(ScriptedModel):
    """Provider double with its own unsafe defaults; records the limits at call time."""

    max_retries = 2
    timeout = 600
    max_tokens = None

    def invoke(self, messages, **kwargs):
        self.seen = (self.max_retries, self.timeout, self.max_tokens)
        return super().invoke(messages, **kwargs)


def test_personal_node_without_factory_runs_under_default_budget():
    from app.agents.personal_entry import personal_node

    model = LimitRecorder(candidate(excerpt="폐업"))
    out = personal_node(model)({"personal_input": NOTICE_INPUT})["personal"]
    retries, timeout, max_tokens = model.seen
    assert retries == 0 and max_tokens == 512 and 0 < timeout <= 90
    assert out["classifier_usage"]["input_tokens"] == 100


def test_decide_notice_without_budget_fails_closed_for_unboundable_model():
    from app.agents.personal_entry import PersonalNoticeInput, decide_notice

    class Unboundable:
        calls = 0

        def with_structured_output(self, schema, **kwargs):
            return self

        def invoke(self, messages, **kwargs):
            Unboundable.calls += 1
            return candidate(excerpt="폐업")

    result = decide_notice(PersonalNoticeInput(**NOTICE_INPUT), Unboundable())
    assert result.plan["decision"] == "HOLD" and result.failure == "ValueError"
    assert Unboundable.calls == 0


def test_notice_history_entry_holds_the_run_deadline():
    """The ledger-gated notice path passes its budget, so a slow search cannot hold it."""
    import time

    from app.agents.personal_grounding import rules_selector
    from app.agents.personal_history import VerifiedEvent, evaluate_notice_history_graph

    release = []

    def slow_search(query):
        for _ in range(40):  # up to 2 s, released once the test has its answer
            if release:
                break
            time.sleep(0.05)
        return []

    verified = {k: v for k, v in NOTICE_INPUT.items() if k not in {"text", "as_of"}}
    verified.pop("agreement_type")
    event = VerifiedEvent(
        "a", "p", "notice", 1, None, "e1", "h1", "2026-12-17T10:00:00+09:00", {"s": "closed"}
    )
    started = time.monotonic()
    out = evaluate_notice_history_graph(
        ScriptedModel(candidate(excerpt="폐업")),
        "12월 31일 폐업합니다",
        verified,
        event,
        [],
        authorized_owner_id="a",
        budget=ExecutionBudget(max_seconds=0.3),
        search=slow_search,
        citation_selector=rules_selector,
        as_of="2026-12-17",
        agreement_type="prepaid_pass",
    )
    elapsed = time.monotonic() - started
    release.append(True)
    assert elapsed < 1.0
    assert out["failure"] == "TimeoutError" and out["plan"]["decision"] == "HOLD"

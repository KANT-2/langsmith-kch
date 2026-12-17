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

REALISTIC = {"input_tokens": 4000, "output_tokens": 200, "total_tokens": 4200}


class TrackingBudget(ExecutionBudget):
    """Records the highest committed total (settled + pending) ever reached."""

    peak: int = 0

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


def test_delegation_never_commits_past_20000():
    """Whatever the run spends, committed tokens never pass the cap; overflow is HOLD."""
    from app.agents.personal_skill import run_skill_agent

    usage = dict(REALISTIC)
    responses = [
        _policy_call(),
        _task_call().model_copy(update={"usage_metadata": usage}),
        AIMessage(content="하위 결과", usage_metadata=usage),
        AIMessage(content="조용히 확인했어요.", usage_metadata=usage),
    ]
    budget = TrackingBudget()
    out = run_skill_agent(_skill_agent(responses, budget), SILENT_FACTS, "판단", budget=budget)
    assert budget.peak <= 20000 and budget.tokens <= 20000
    assert out["failure"] in (None, "TimeoutError")
    if out["failure"]:
        assert out["plan"]["decision"] == "HOLD" and out["explanation"] is None

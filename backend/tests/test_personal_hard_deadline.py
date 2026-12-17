"""90-second hard stop: the whole run, not only each model request, ends at the deadline."""

import threading
import time
from typing import TypedDict

import pytest
from test_personal_checklist import SILENT_FACTS

from app.agents.personal_budget import ExecutionBudget, run_with_deadline
from app.agents.personal_graph import run_notice_graph
from app.agents.personal_skill import run_skill_agent

DEADLINE = 0.3


def _abandoned_step(release, after):
    """Blocks past the deadline, then tries to spend more of the same budget."""

    def step(budget):
        release.wait(5)
        try:
            budget.reserve(1)
            after.append("reserved")
        except TimeoutError:
            after.append("refused")
        return "late"

    return step


def test_returns_value_and_propagates_errors_within_deadline():
    budget = ExecutionBudget(max_seconds=5)
    assert run_with_deadline(budget, lambda x: x + 1, 1) == 2
    with pytest.raises(PermissionError):
        run_with_deadline(budget, lambda: (_ for _ in ()).throw(PermissionError("owner")))
    assert budget.closed is False


def test_deadline_stops_waiting_and_closes_budget():
    budget = ExecutionBudget(max_seconds=DEADLINE)
    release, after = threading.Event(), []
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        run_with_deadline(budget, _abandoned_step(release, after), budget)
    elapsed = time.monotonic() - started
    assert elapsed < DEADLINE + 0.5
    assert budget.closed is True
    release.set()
    for _ in range(50):
        if after:
            break
        time.sleep(0.02)
    # Work left running at the deadline cannot start another model or tool call.
    assert after == ["refused"]


def test_expired_budget_fails_before_starting():
    budget = ExecutionBudget(max_seconds=DEADLINE, started=time.monotonic() - 1)
    calls = []
    with pytest.raises(TimeoutError):
        run_with_deadline(budget, calls.append, 1)
    assert calls == []


class _State(TypedDict, total=False):
    text: str
    plan: dict | None


def _slow_graph(budget, release, after):
    from langgraph.graph import END, START, StateGraph

    step = _abandoned_step(release, after)

    def slow(state):
        step(budget)
        return {"plan": {"decision": "ACTION", "reason": "closure_with_remaining"}}

    graph = StateGraph(_State)
    graph.add_node("slow", slow)
    graph.add_edge(START, "slow")
    graph.add_edge("slow", END)
    return graph.compile()


def test_notice_graph_step_past_deadline_becomes_hold():
    budget = ExecutionBudget(max_seconds=DEADLINE)
    release, after = threading.Event(), []
    started = time.monotonic()
    out = run_notice_graph(_slow_graph(budget, release, after), {"text": "x"}, budget=budget)
    assert time.monotonic() - started < DEADLINE + 0.5
    assert out["failure"] == "TimeoutError"
    assert out["plan"]["decision"] == "HOLD" and out["plan"]["reason"] == "execution_failed"
    release.set()


class _SlowAgent:
    def __init__(self, release):
        self.release = release
        self.calls = 0

    def invoke(self, _):
        self.calls += 1
        self.release.wait(5)
        return {"messages": []}


def test_skill_agent_past_deadline_is_hold_and_not_retried():
    budget = ExecutionBudget(max_seconds=DEADLINE)
    release = threading.Event()
    stub = _SlowAgent(release)
    started = time.monotonic()
    out = run_skill_agent(stub, SILENT_FACTS, "판단", budget=budget)
    assert time.monotonic() - started < DEADLINE + 0.5
    assert out["failure"] == "TimeoutError" and stub.calls == 1
    assert out["plan"]["decision"] == "HOLD" and out["explanation"] is None
    release.set()


def test_decide_notice_holds_run_to_deadline(monkeypatch):
    from personal_corpus import AS_OF

    from app.agents import personal_graph
    from app.agents.personal_entry import PersonalNoticeInput, decide_notice

    release, after = threading.Event(), []
    budget = ExecutionBudget(max_seconds=DEADLINE)
    monkeypatch.setattr(
        personal_graph, "build_notice_graph", lambda *a, **k: _slow_graph(budget, release, after)
    )
    inp = PersonalNoticeInput(
        owner_id="u-1",
        authorized_owner_id="u-1",
        agreement_id="pass-1",
        agreement_type="prepaid_pass",
        text="[공지] 12/31자로 폐업합니다.",
        as_of=AS_OF,
        verified_related=True,
        verified_impact=True,
        remaining_sessions=8,
        verified_source=True,
    )
    result = decide_notice(inp, model=None, budget=budget)
    assert result.failure == "TimeoutError" and result.plan["decision"] == "HOLD"
    release.set()

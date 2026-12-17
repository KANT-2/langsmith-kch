"""Budget boundary regression tests."""

import pytest

from app.agents.personal_budget import ExecutionBudget


def test_call_limit():
    budget = ExecutionBudget(max_calls=1)
    budget.reserve()
    with pytest.raises(TimeoutError):
        budget.reserve()


def test_token_limit_and_settlement():
    budget = ExecutionBudget(max_tokens=10)
    reservation = budget.reserve(8)
    with pytest.raises(TimeoutError):
        budget.reserve(3)
    budget.settle(reservation, 4)
    budget.reserve(6)
    assert budget.tokens == 10


def test_invalid_reservation():
    budget = ExecutionBudget()
    with pytest.raises(ValueError):
        budget.reserve(-1)
    assert budget.calls == 0

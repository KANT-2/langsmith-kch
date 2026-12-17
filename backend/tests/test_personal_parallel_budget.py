"""Concurrent reservations share a single hard budget."""

from concurrent.futures import ThreadPoolExecutor

from app.agents.personal_budget import ExecutionBudget


def test_parallel_reservations_cannot_exceed_limit():
    budget = ExecutionBudget(max_calls=4, max_tokens=40)

    def attempt(_):
        try:
            return budget.reserve(10)
        except TimeoutError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        reservations = list(pool.map(attempt, range(32)))
    accepted = [r for r in reservations if r is not None]
    assert len(accepted) == len(set(accepted)) == 4
    assert budget.calls == 4 and budget.tokens == 40
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda r: budget.settle(r, 5), accepted))
    assert budget.tokens == 20


def test_invalid_settlement_preserves_reservation():
    import pytest

    budget = ExecutionBudget(max_tokens=40)
    reservation = budget.reserve(20)
    with pytest.raises(ValueError):
        budget.settle(reservation, 21)
    assert budget.tokens == 20
    budget.settle(reservation, 5)
    assert budget.tokens == 5
    with pytest.raises(ValueError):
        budget.settle(reservation, 5)

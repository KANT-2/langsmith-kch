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


def test_extend_raises_a_pending_reservation_within_the_budget():
    budget = ExecutionBudget(max_tokens=100)
    reservation = budget.reserve(40)
    budget.extend(reservation, 30)  # never lowers a reservation
    assert budget.tokens == 40
    budget.extend(reservation, 90)
    assert budget.tokens == 90
    with pytest.raises(TimeoutError):
        budget.extend(reservation, 101)
    assert budget.tokens == 90
    budget.settle(reservation, 85)
    assert budget.tokens == 85
    with pytest.raises(ValueError):
        budget.extend(reservation, 95)  # settled


def test_charge_records_overspend_before_failing_closed():
    budget = ExecutionBudget(max_tokens=100)
    reservation = budget.reserve(40)
    with pytest.raises(ValueError, match="exceeded"):
        budget.charge(reservation, 70)
    assert budget.tokens == 70 and budget.closed
    with pytest.raises(TimeoutError):
        budget.reserve(0)
    within = ExecutionBudget(max_tokens=100)
    reservation = within.reserve(40)
    within.charge(reservation, 25)
    assert within.tokens == 25 and not within.closed
    with pytest.raises(ValueError):
        within.charge(reservation, 1)


def test_classifier_overspend_is_recorded():
    from types import SimpleNamespace

    from app.agents.personal_classifier import classify_message

    class Overspends:
        def model_copy(self, *, update):
            self.__dict__.update(update)
            return self

        def with_structured_output(self, schema, **kwargs):
            return self

        def invoke(self, messages):
            meta = {"input_tokens": 9000, "output_tokens": 600}
            parsed = {"category": "closure", "rationale": "x", "evidence_excerpt": "폐업"}
            return {"parsed": parsed, "raw": SimpleNamespace(usage_metadata=meta)}

    model = Overspends()
    budget = ExecutionBudget()
    with pytest.raises(ValueError, match="exceeded"):
        classify_message("폐업 안내", model, budget=budget)
    assert budget.tokens == 9600 and budget.closed

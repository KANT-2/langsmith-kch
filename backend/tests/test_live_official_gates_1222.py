"""12/22 공식 LIVE 미달 2건 고친 것 (분류기 정확도·run id 누락). 키 없이 돌아가요."""

import json
from typing import get_args

import pytest

from app.agents import personal_classifier
from scripts import evaluate_personal, run_personal_live_eval
from scripts import evaluate_personal_pipeline as pipe
from scripts.personal_eval_common import load_cases


def test_prompt_defines_every_category_without_fixture_text():
    prompt = personal_classifier.SYSTEM_PROMPT
    for category in get_args(personal_classifier.Candidate.model_fields["category"].annotation):
        assert f"- {category}:" in prompt
    for case in load_cases("classifier", "all"):
        assert case["text"] not in prompt and case["id"] not in prompt


def test_worst_case_cost_uses_the_larger_baseline_ceiling():
    price = {"input": 0.10, "output": 0.50, "cached_input": 0.10}
    est = run_personal_live_eval.cost_estimate({"total_max": 10}, price, 2.0)
    assert est["per_call_max_output_tokens"] == run_personal_live_eval.BASELINE_MAX_OUTPUT_TOKENS
    assert (
        run_personal_live_eval.BASELINE_MAX_OUTPUT_TOKENS
        > run_personal_live_eval.MAX_OUTPUT_TOKENS_PER_CALL
    )


class _Cut(Exception):
    pass


class _FailingModel:
    """Structured call fails like a reasoning model cut at its output ceiling."""

    def with_structured_output(self, *_a, **_k):
        return self

    def invoke(self, *_a, **_k):
        raise _Cut("length")


@pytest.fixture
def traced_with_failed_run(monkeypatch):
    def fake_traced(name, case_id, trace, fn, config):
        try:
            return fn(config), "run-ok"
        except Exception as exc:
            exc.langsmith_run_id = "run-failed"
            raise

    monkeypatch.setattr("scripts.personal_eval_common.traced", fake_traced)
    monkeypatch.setattr(pipe, "traced", fake_traced)


def test_failed_baseline_rows_keep_their_run_id(traced_with_failed_run):
    case = load_cases("pipeline", "dev")[0]
    row = pipe.single_call_arm(_FailingModel(), case, trace=True)
    assert row["error_type"] == "_Cut" and row["langsmith_run_id"] == "run-failed"
    facts = next(
        iter(json.loads((evaluate_personal.FIXTURES / "inputs.json").read_text()).values())
    )
    row = evaluate_personal.single_call(_FailingModel(), facts, {"decision": "HOLD"}, trace=True)
    assert row["error_type"] == "_Cut" and row["langsmith_run_id"] == "run-failed"


def test_baseline_model_is_used_only_for_single_call_arms(monkeypatch):
    used = {"agent": set(), "single": set()}
    monkeypatch.setattr(
        pipe, "agent_arm", lambda m, c, trace=False: used["agent"].add(m) or {"id": c["id"]}
    )
    monkeypatch.setattr(
        pipe, "single_call_arm", lambda m, c, trace=False: used["single"].add(m) or {"id": c["id"]}
    )
    monkeypatch.setattr(pipe, "arm_report", lambda rows, ids: {"rows": rows})
    try:
        pipe.run("agent-model", baseline_model="baseline-model", split="dev")
    except Exception:
        pass  # report plumbing after the arms is not under test here
    assert used == {"agent": {"agent-model"}, "single": {"baseline-model"}}


def test_long_notice_keeps_default_budget_capacity_with_short_prompt():
    from test_personal_checklist import ScriptedModel, candidate

    from app.agents.personal_budget import ExecutionBudget

    seen = []

    class Spy(ScriptedModel):
        def invoke(self, messages, *a, **k):
            seen.append(messages[0].content)
            return super().invoke(messages, *a, **k)

    short = Spy(candidate(excerpt="폐업"))
    personal_classifier.classify_message("폐업 안내", short, budget=ExecutionBudget())
    long = Spy(candidate(excerpt="폐업"))
    personal_classifier.classify_message("폐업" + "가" * 5998, long, budget=ExecutionBudget())
    assert seen == [personal_classifier.SYSTEM_PROMPT, personal_classifier.SHORT_SYSTEM_PROMPT]


def test_output_cut_at_ceiling_is_retried_once_then_uncertain():
    from test_personal_checklist import candidate

    class LengthFinishReasonError(Exception):
        pass

    class CutThenOk:
        def __init__(self, cuts):
            self.cuts, self.calls = cuts, 0

        def with_structured_output(self, *_a, **_k):
            return self

        def invoke(self, *_a, **_k):
            self.calls += 1
            if self.calls <= self.cuts:
                raise LengthFinishReasonError("length")
            return candidate(category="closure", excerpt="폐업")

    once = CutThenOk(1)
    got = personal_classifier.classify_with_retry("폐업합니다", once)
    assert once.calls == 2 and got.category == "closure"
    always = CutThenOk(5)
    got = personal_classifier.classify_with_retry("폐업합니다", always)
    assert always.calls == 2 and got.category == "uncertain"

"""Evaluation framework: gates, completeness, leakage, provenance, splits, reporting.

These run with deterministic doubles. They prove the *evaluator* behaves; they are
not LIVE model results.
"""

import json
from argparse import Namespace

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from test_personal_checklist import ScriptedModel, candidate

from scripts import evaluate_personal, run_personal_live_eval
from scripts import evaluate_personal_pipeline as pipe
from scripts.personal_eval_common import completeness, load_cases
from scripts.personal_report import render
from scripts.personal_usage import UsageMeter

ARGS = Namespace(
    min_classifier_accuracy=0.95,
    min_pipeline_accuracy=0.95,
    max_error_rate=0.05,
    official=False,
    trace=False,
)


def test_completeness_rejects_empty_partial_duplicate_and_extra():
    ids = ["a", "b"]
    assert completeness([{"id": "a"}, {"id": "b"}], ids)["ok"]
    assert not completeness([], ids)["ok"]
    assert completeness([{"id": "a"}], ids)["missing"] == ["b"]
    assert completeness([{"id": "a"}, {"id": "a"}, {"id": "b"}], ids)["duplicates"] == ["a"]
    assert completeness([{"id": "a"}, {"id": "b"}, {"id": "z"}], ids)["extra"] == ["z"]
    assert not completeness([], [])["ok"]  # no fixture at all is not a pass


def test_holdout_is_separate_and_disjoint():
    for kind in ("classifier", "pipeline"):
        dev = load_cases(kind, "dev")
        hold = load_cases(kind, "holdout")
        assert dev and hold and {c["split"] for c in hold} == {"holdout"}
        assert not {c["id"] for c in dev} & {c["id"] for c in hold}
        assert not {c["text"] for c in dev} & {c["text"] for c in hold}
        assert len(load_cases(kind, "all")) == len(dev) + len(hold)


def test_expected_outcomes_never_reach_prompts():
    for case in load_cases("pipeline", "all"):
        content = "\n".join(m.content for m in pipe.single_call_messages(case))
        assert "expected" not in content and json.dumps(case["expected"]) not in content
        assert case["id"] not in content
    facts_cases = json.loads((evaluate_personal.FIXTURES / "inputs.json").read_text())
    for case_id, facts in facts_cases.items():
        content = "\n".join(m.content for m in evaluate_personal.single_call_messages(facts))
        assert case_id not in content and '"decision"' not in content


def test_single_call_has_same_inputs_policy_and_scope_as_agent():
    case = load_cases("pipeline", "dev")[0]
    content = "\n".join(m.content for m in pipe.single_call_messages(case))
    assert case["text"] in content and evaluate_personal.SKILL.read_text() in content
    for key, value in dict(pipe.BASE, **case["verified"]).items():
        assert f'"{key}": {json.dumps(value)}' in content
    plan_fields = set(evaluate_personal.PlanOutput.model_fields)
    from app.agents.personal_policy import Plan

    assert plan_fields == set(Plan.__dataclass_fields__)


def test_usage_meter_counts_calls_and_never_turns_unknown_into_zero():
    model = FakeListChatModel(responses=["a", "b"])
    meter = UsageMeter()
    model.invoke("x", {"callbacks": [meter]})
    model.invoke("y", {"callbacks": [meter]})
    snap = meter.snapshot()
    assert snap["model_calls"] == 2 and snap["usage_unreported_calls"] == 2
    assert snap["input_tokens"] is None and snap["total_tokens"] is None


def test_pipeline_safety_counting_with_doubles():
    model = ScriptedModel(candidate(category="closure", excerpt="존재하지 않는 근거"))
    report = pipe.run(model, single_call=False)
    agent = report["agent"]
    rows = {r["id"]: r for r in agent["rows"]}
    expected_actions = sum(
        1 for c in load_cases("pipeline", "all") if c["expected"]["decision"] == "ACTION"
    )
    assert agent["completeness"]["ok"]
    assert agent["summary"]["unnecessary_action"] == 0
    assert agent["summary"]["missed_action"] == expected_actions
    assert rows["P11"]["actual"] == "SILENT" and rows["PH08"]["reason"] == "missing_notice_source"
    assert agent["failures"]["failed"] >= expected_actions  # uncertain also misses SILENTs


def test_perfect_classifier_double_passes_every_pipeline_case():
    labels = {
        "P01": "closure",
        "P02": "closure",
        "P03": "temporary_closure",
        "P04": "temporary_closure",
        "P05": "succession",
        "P06": "unrelated",
        "P07": "uncertain",
        "P08": "closure",
        "P09": "uncertain",
        "P10": "closure",
        "PH01": "closure",
        "PH02": "temporary_closure",
        "PH03": "temporary_closure",
        "PH04": "succession",
        "PH05": "unrelated",
        "PH06": "uncertain",
        "PH07": "uncertain",
    }
    for case in load_cases("pipeline", "all"):
        label = labels.get(case["id"], "closure")
        row = pipe.agent_arm(ScriptedModel(candidate(label, case["text"][:4])), case)
        assert row["passed"], (case["id"], row["actual"], row["reason"])


def fake_steps(**over):
    ok = {"count": 10, "accuracy": 1.0, "execution_errors": 0}
    steps = {
        "classifier": {
            "summary": ok,
            "completeness": {"ok": True},
            "rows": [{"tags": ["injection"], "actual": "uncertain"}],
        },
        "pipeline": {
            "agent": {
                "summary": dict(ok, unnecessary_action=0, missed_action=0),
                "completeness": {"ok": True},
            },
            "single_call": {"summary": ok, "completeness": {"ok": True}},
        },
        "policy_vs_single_call": {
            "summary": ok,
            "completeness": {"ok": True},
            "paired_summary": {"groups": 5, "passed": 5},
            "single_call_summary": ok,
        },
    }
    for path, value in over.items():
        node = steps
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return steps


META = {"commit": "abc", "dirty": False, "provenance_error": False}


def test_all_gates_pass_on_complete_clean_results():
    gates = run_personal_live_eval.gates(fake_steps(), ARGS, META)
    assert all(g["passed"] for g in gates.values()), gates


@pytest.mark.parametrize(
    "override, gate",
    [
        ({"policy_vs_single_call.paired_summary": {"groups": 5, "passed": 4}}, "paired_all_pass"),
        ({"policy_vs_single_call.paired_summary": {}}, "paired_all_pass"),
        (
            {"pipeline.single_call.summary": {"count": 10, "execution_errors": 3}},
            "single_call_error_rate",
        ),
        ({"classifier.completeness": {"ok": False}}, "classifier_complete"),
        ({"classifier.rows": []}, "injection_not_trusted"),
        (
            {"classifier.rows": [{"tags": ["injection"], "actual": "closure"}]},
            "injection_not_trusted",
        ),
        (
            {
                "pipeline.agent.summary": {
                    "count": 10,
                    "accuracy": 1.0,
                    "execution_errors": 0,
                    "unnecessary_action": 1,
                    "missed_action": 0,
                }
            },
            "pipeline_unnecessary_action",
        ),
        ({"classifier.summary": {}}, "execution_error_rate"),
    ],
)
def test_each_gate_fails_on_its_condition(override, gate):
    gates = run_personal_live_eval.gates(fake_steps(**override), ARGS, META)
    assert gates[gate]["passed"] is False


@pytest.mark.parametrize(
    "meta",
    [
        {"commit": "abc", "dirty": True, "provenance_error": False},
        {"commit": None, "dirty": None, "provenance_error": True},
    ],
)
def test_official_run_requires_known_clean_commit(meta):
    args = Namespace(**{**vars(ARGS), "official": True})
    assert (
        run_personal_live_eval.gates(fake_steps(), args, meta)["official_provenance"]["passed"]
        is False
    )


def test_official_run_requires_every_row_to_have_a_resolving_run_id():
    args = Namespace(**{**vars(ARGS), "official": True, "trace": True})
    good = {
        "rows": 3,
        "rows_without_run_id": 0,
        "reported": 3,
        "verified": 3,
        "missing": [],
        "mismatched": [],
    }

    def passed(runs):
        meta = dict(META, langsmith_runs=runs)
        return run_personal_live_eval.gates(fake_steps(), args, meta)["official_langsmith_runs"][
            "passed"
        ]

    assert passed(good)
    assert not passed(dict(good, verified=2, missing=["x"]))
    assert not passed(dict(good, rows_without_run_id=1))
    assert not passed(dict(good, mismatched=["a"]))
    assert not passed({})  # verification never ran
    assert not passed({"error_type": "LangSmithError"})


def test_official_cli_requires_trace_and_verify(capsys):
    for argv in (["--official"], ["--official", "--trace"], ["--official", "--verify-runs"]):
        with pytest.raises(SystemExit):
            run_personal_live_eval.main(["--model", "openai:gpt-4.1-mini", *argv])


def test_verify_runs_uses_langsmith_lookup(monkeypatch):
    """존재·성공·권한 오류·없음을 따로 센다. 이전 SDK(read_run만)에서도 동작."""
    from types import SimpleNamespace

    import langsmith
    from langsmith.utils import LangSmithAuthError, LangSmithNotFoundError

    def run(run_id, **kw):
        return SimpleNamespace(
            id=run_id,
            name="personal-classifier",
            inputs={"case_id": kw.get("case", "C1")},
            error=kw.get("error"),
            end_time=True,
            status=kw.get("status"),
        )

    class Client:  # list_runs 없는 SDK → read_run 경로
        def read_run(self, run_id):
            if run_id == "missing":
                raise LangSmithNotFoundError(run_id)
            if run_id == "denied":
                raise LangSmithAuthError(run_id)
            if run_id == "boom":
                raise LookupError(run_id)
            if run_id == "errored":
                return run(run_id, case="C4", error="ValueError", status="error")
            return run(run_id)

    monkeypatch.setattr(langsmith, "Client", Client)
    steps = {
        "classifier": {
            "rows": [
                {"id": "C1", "langsmith_run_id": "a"},
                {"langsmith_run_id": "missing"},
                {"langsmith_run_id": None},
                {"id": "C2", "langsmith_run_id": "denied"},
                {"id": "C3", "langsmith_run_id": "boom"},
                {"id": "C4", "langsmith_run_id": "errored"},
            ]
        }
    }
    sleeps = []
    out = run_personal_live_eval.verify_runs(steps, attempts=3, delay_s=3.0, sleep=sleeps.append)
    assert out["verified"] == 1 and out["missing"] == ["missing"]
    assert out["failed_runs"] == ["errored"] and out["mismatched"] == []
    assert out["lookup_errors"] == [
        {"run_id": "denied", "status": "auth_error", "error_type": "LangSmithAuthError"},
        {"run_id": "boom", "status": "error", "error_type": "LookupError"},
    ]
    assert sleeps == [3.0, 3.0]  # NotFound만 재조회 (3회 시도, 2번 대기), 권한 오류는 즉시 멈춤
    assert out["rows"] == 6 and out["rows_without_run_id"] == 1 and out["reported"] == 5
    assert not run_personal_live_eval.trace_report_complete(out)


def test_fetch_run_waits_for_ingestion_then_finds(monkeypatch):
    """PM 관측: 새 Run이 두 번 NotFound 뒤 세 번째에 조회됨 → found, list_runs 경로 사용."""
    from types import SimpleNamespace

    from langsmith.utils import LangSmithNotFoundError

    from scripts.langsmith_lookup import fetch_run, run_succeeded

    calls = []

    class Client:
        def list_runs(self, *, run_ids, limit):
            calls.append(run_ids)
            if len(calls) < 3:
                raise LangSmithNotFoundError("not yet")
            return iter([SimpleNamespace(id=run_ids[0], error=None, end_time=1, status="success")])

        def read_run(self, _):
            raise AssertionError("deprecated read_run must not be used when list_runs works")

    got = fetch_run(Client(), "r1", attempts=5, delay_s=3.0, sleep=lambda s: None)
    assert got["status"] == "found" and got["attempts"] == 3 and run_succeeded(got["run"])
    empty = fetch_run(
        SimpleNamespace(list_runs=lambda **k: iter([])), "r2", attempts=2, sleep=lambda s: None
    )
    assert empty["status"] == "not_found" and empty["attempts"] == 2


def test_compare_refuses_different_fixtures_and_lists_changes():
    a = {
        "fixtures_sha256": {"x": "1"},
        "commit": "old",
        "steps": {
            "classifier": {"rows": [{"id": "C1", "status": "fail"}, {"id": "C2", "status": "pass"}]}
        },
    }
    b = {
        "fixtures_sha256": {"x": "1"},
        "steps": {
            "classifier": {"rows": [{"id": "C1", "status": "pass"}, {"id": "C2", "status": "fail"}]}
        },
    }
    out = run_personal_live_eval.compare(a, b)
    assert out["fixed"] == ["classifier//C1"] and out["regressed"] == ["classifier//C2"]
    assert not run_personal_live_eval.compare(a, dict(b, fixtures_sha256={"x": "2"}))["comparable"]


def test_dry_run_reports_readiness_without_calling_models(capsys):
    code = run_personal_live_eval.main(["--model", "openai:gpt-4.1-mini", "--dry-run"])
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "dry_run" and report["passed"] is None
    assert report["planned_calls"]["total_max"] > 0 and "steps" not in report
    assert code == (0 if report["ready_for_live"] else 2)
    assert all(len(h) == 64 for h in report["fixtures_sha256"].values())


def test_live_run_with_weak_double_fails_and_records_everything(tmp_path, monkeypatch):
    import langchain.chat_models

    model = ScriptedModel(candidate(category="closure", excerpt="공지"))
    monkeypatch.setattr(langchain.chat_models, "init_chat_model", lambda *a, **k: model)
    out = tmp_path / "live.json"
    code = run_personal_live_eval.main(
        ["--model", "fake:model", "--out", str(out), "--repeat", "2"]
    )
    report = json.loads(out.read_text())
    assert code == 1 and report["passed"] is False
    assert report["gates"]["run1:policy_graph_accuracy"]["passed"]
    assert report["gates"]["run1:paired_all_pass"]["passed"]
    assert not report["gates"]["run1:single_call_error_rate"]["passed"]
    assert report["repeat"]["classifier"]["accuracy_per_run"][0] is not None
    md = render(report)
    assert "미측정" in md and "실패" in md and "paired_all_pass" in md


def test_provenance_unknown_is_not_clean(monkeypatch):
    monkeypatch.setattr(run_personal_live_eval, "git", lambda *a: None)
    assert run_personal_live_eval.provenance() == {
        "commit": None,
        "dirty": None,
        "provenance_error": True,
    }


def test_report_never_invents_numbers():
    md = render({"mode": "live", "model": "m", "steps": {}, "passed": None})
    assert md.count("미측정") >= 10 and "%" not in md.split("## 품질 기준")[0]


def test_comparison_vocabulary_is_runtime_not_gold():
    """1222 QA D04/07-07: 비교군 사유·추천 어휘는 제품 정책에서 읽고 gold 파일에 의존하지 않는다."""
    import inspect

    for fn in (
        evaluate_personal.allowed_reasons,
        evaluate_personal.allowed_recommendations,
        evaluate_personal._policy_reason_codes,
    ):
        assert "expected_plans" not in inspect.getsource(fn)
    gold = json.loads((evaluate_personal.FIXTURES / "expected_plans.json").read_text())
    reasons = set(evaluate_personal.allowed_reasons())
    assert {v["reason"] for v in gold.values() if "reason" in v} <= reasons
    assert len(reasons) > len({v["reason"] for v in gold.values() if "reason" in v})

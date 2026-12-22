"""P0-B N01 판단 실험실 쌍대 fixture · N02 AI 성과·업무 감소 실측 집계."""

import hashlib
from pathlib import Path

from app.p0b import decision_lab
from tests.test_goal_lifecycle import _action_case, _goal, _store

REPO = Path(__file__).parents[2]


# ---------------------------------------------------------------- N01
def test_decision_lab_paired_fixture_only_changes_one_preference_field(client):
    r = client.get("/api/decision-lab/pairs")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["read_only"] is True and data["side_effects"] == {
        "outbox": 0,
        "notifications": 0,
        "records": 0,
    }
    pairs = {p["pair_id"]: p for p in data["pairs"]}
    assert set(pairs) == {"N01-transfer-goal", "N01-transfer-confirmed", "N01-control-same"}
    hashes = {p["evidence_hash"] for p in data["pairs"]}
    assert len(hashes) == 1  # 같은 이용권·같은 공지·같은 근거

    goal_pair = pairs["N01-transfer-goal"]
    assert goal_pair["same_evidence"] is True and goal_pair["same_input"] is True
    assert goal_pair["only_changed"] == ["preference.goal"]
    assert goal_pair["evidence_identical"] if "evidence_identical" in goal_pair else True
    assert goal_pair["outcome_differs"] is True
    assert goal_pair["left"]["decision"] == goal_pair["right"]["decision"] == "ACTION"
    assert goal_pair["left"]["route"] == "continuation_terms"
    assert goal_pair["right"]["route"] == "refund_review"
    assert goal_pair["matches_expected"] is True

    conf_pair = pairs["N01-transfer-confirmed"]
    assert conf_pair["only_changed"] == ["preference.confirmed"]
    assert conf_pair["outcome_differs"] is True
    assert conf_pair["left"]["route"] == "refund_review"
    assert conf_pair["right"]["route"] is None  # 확인하지 않은 선호는 추천하지 않음
    assert conf_pair["matches_expected"] is True

    control = pairs["N01-control-same"]
    assert control["only_changed"] == [] and control["outcome_differs"] is False
    assert control["matches_expected"] is True
    # 비교 실험실은 아무것도 저장하지 않는다
    assert not _store().list_outbox()
    assert not _store().list_cases()


def test_decision_lab_does_not_touch_frozen_expectations():
    v14 = REPO / "docs" / "pm" / "expected_cases_v1_4.json"
    assert hashlib.sha256(v14.read_bytes()).hexdigest() == (
        "968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5"
    )
    src = Path(decision_lab.__file__).read_text(encoding="utf-8")
    assert "expected_cases_v1_4" not in src and "expected_cases_v1_5" not in src


# ---------------------------------------------------------------- N02
def test_impact_summary_is_empty_without_real_data_and_rejects_synthetic(client):
    r = client.get("/api/impact/summary")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["mode"] == "observed_only"
    assert s["empty_state"] is True and s["has_data"] is False
    assert s["samples"]["total"] == 0 and s["samples"]["by_arm"] == {}
    assert s["work_reduction"]["available"] is False
    assert s["claimed_savings"] is None
    assert s["ai_observed"]["has_data"] is False and s["ai_observed"]["tasks_tracked"] == 0

    synthetic = client.post(
        "/api/impact/samples",
        json={
            "task": "환불 요청",
            "arm": "assisted",
            "source": "synthetic",
            "started_at": "2026-12-20T10:00:00+09:00",
            "completed_at": "2026-12-20T10:05:00+09:00",
        },
    )
    assert synthetic.status_code == 422
    assert synthetic.json()["error"] == "synthetic_not_accepted"

    bad = client.post(
        "/api/impact/samples",
        json={
            "task": "환불 요청",
            "arm": "assisted",
            "started_at": "2026-12-20T10:05:00+09:00",
            "completed_at": "2026-12-20T10:00:00+09:00",
        },
    )
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_sample"
    # 잘못된 표본도 저장되지 않는다
    assert client.get("/api/impact/summary").json()["samples"]["total"] == 0


def test_impact_samples_aggregate_only_observed_and_ai_counters_are_real(client):
    manual = client.post(
        "/api/impact/samples",
        json={
            "task": "환불 요청",
            "arm": "manual",
            "outcome": "completed",
            "source": "observed",
            "started_at": "2026-12-20T10:00:00+09:00",
            "completed_at": "2026-12-20T10:10:00+09:00",
            "errors": 2,
            "user_clicks": 10,
        },
    )
    assert manual.status_code == 201, manual.text
    assisted = client.post(
        "/api/impact/samples",
        json={
            "task": "환불 요청",
            "arm": "assisted",
            "outcome": "completed",
            "started_at": "2026-12-20T11:00:00+09:00",
            "completed_at": "2026-12-20T11:05:00+09:00",
            "errors": 0,
            "user_clicks": 3,
        },
    )
    assert assisted.status_code == 201

    s = client.get("/api/impact/summary").json()
    assert s["empty_state"] is False and s["has_data"] is True
    assert s["samples"]["sample_counts"] == {"manual": 1, "assisted": 1}
    assert s["samples"]["by_arm"]["manual"]["mean_duration_s"] == 600.0
    assert s["samples"]["by_arm"]["assisted"]["mean_duration_s"] == 300.0
    assert s["samples"]["by_arm"]["manual"]["total_user_clicks"] == 10
    assert s["work_reduction"]["available"] is True
    assert s["work_reduction"]["duration_diff_s"] == 300.0
    assert s["work_reduction"]["clicks_diff_mean"] == 7.0
    assert s["work_reduction"]["errors_diff_mean"] == 2.0
    assert s["claimed_savings"] is None  # 환산·절약 주장 없음

    # 실제로 만든 목표에서 자동 카운터가 쌓인다 (실측만)
    case = _action_case(client)
    assert client.get("/api/impact/summary").json()["ai_observed"]["has_data"] is False
    _goal(client, case["case_id"])
    observed = client.get("/api/impact/summary").json()["ai_observed"]
    assert observed["has_data"] is True
    assert observed["tasks_tracked"] == 1
    assert observed["tool_calls"] >= 3 and observed["tool_success"] >= 3
    assert observed["drafts_prepared"] >= 1
    assert observed["source"] == "stored_goals_observed"

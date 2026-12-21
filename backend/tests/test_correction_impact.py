"""N06 정정 영향 범위 API."""

from tests.test_goal_lifecycle import _action_case, _goal

FIX = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


def test_correction_impact_lists_invalidated_drafts_and_replanned_goal(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    r = client.post(
        "/api/notices",
        json={
            "pass_id": "pass-a",
            "body": FIX,
            "source_trust": "official",
            "corrects_notice_id": case["notice_id"],
        },
    )
    new = client.get(r.json()["case_url"]).json()
    client.post(f"/api/goals/{g['goal_id']}/advance")
    out = client.get(f"/api/cases/{new['case_id']}/correction-impact").json()
    assert out["is_correction"] and out["previous_case_id"] == case["case_id"]
    assert out["decision"]["before"] == "ACTION"
    assert out["drafts"] and all(d["status"] != "pending_approval" for d in out["drafts"])
    assert not any(d["already_in_mock_outbox"] for d in out["drafts"])
    assert out["goals_replanned"][0]["plan_version"] == 2
    # 옛 초안 승인은 409
    old = out["drafts"][0]["draft_id"]
    assert client.post(f"/api/drafts/{old}/approve").status_code == 409
    plain = client.get(f"/api/cases/{case['case_id']}/correction-impact").json()
    assert plain == {"case_id": case["case_id"], "is_correction": False}

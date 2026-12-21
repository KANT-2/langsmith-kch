"""N05 여러 사건 우선순위 — 숨김 없이 이유와 함께."""

from tests.test_goal_lifecycle import _action_case, _goal
from tests.test_loans_api import FULL


def test_cross_priorities_orders_by_approval_deadline_and_amount(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])  # 승인 필요
    lid = client.post("/api/loans", json=FULL).json()["loan"]["loan_id"]
    client.put(f"/api/loans/{lid}/preference", json={"reminder": "d3", "goal": "deadline_matters"})
    client.post("/api/loan-goals", json={"loan_id": lid})
    out = client.get("/api/priorities").json()
    kinds = [x["kind"] for x in out]
    assert set(kinds) == {"pass_goal", "loan_goal"}  # 모두 보임, 목표 있는 사건은 중복 표시 안 함
    assert out[0]["id"] == g["goal_id"] and "승인이 필요해요" in out[0]["why"]
    loan = next(x for x in out if x["kind"] == "loan_goal")
    assert "기한이 중요하다고 고르셨어요" in loan["why"] and loan["amount"] == 1_000_000
    assert [x["rank"] for x in out] == list(range(1, len(out) + 1))


def test_open_action_case_without_goal_is_listed(client):
    case = _action_case(client)
    out = client.get("/api/priorities").json()
    row = next(x for x in out if x["kind"] == "case")
    assert row["id"] == case["case_id"] and row["needs_approval"] is True
    assert row["amount"] == 1_920_000

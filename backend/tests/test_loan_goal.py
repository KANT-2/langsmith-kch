"""차용 장기 목표 (05-07) — 조건 확인·부분 상환·기한 변경 재계획·완료 뒤 침묵·취소."""

from datetime import timedelta

from app.approval.store import now
from app.tasks import loan_goal as lg
from tests.test_goal_lifecycle import _store
from tests.test_loans_api import FULL


def _loan(client, **kw):
    r = client.post("/api/loans", json={**FULL, **kw})
    assert r.status_code == 201, r.text
    return r.json()["loan"]


def _repay(client, lid, amount, ref):
    r = client.post(
        f"/api/loans/{lid}/repayments",
        json={"amount": amount, "on": "2027-01-10", "evidence_ref": ref},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_partial_then_reschedule_then_complete_then_silent(client):
    lid = _loan(client)["loan_id"]
    g = client.post("/api/loan-goals", json={"loan_id": lid}).json()
    assert g["status"] == "waiting_external" and g["next_check_on"] == "2027-01-25"
    assert client.post("/api/loan-goals", json={"loan_id": lid}).json()["goal_id"] == g["goal_id"]
    _repay(client, lid, 300_000, "bank-0110")
    g = client.post(f"/api/loan-goals/{g['goal_id']}/advance").json()
    track = next(s for s in g["steps"] if s["kind"] == "track_repayment")
    assert g["status"] == "partial" and track["result"]["balance"] == 700_000
    r = client.patch(
        f"/api/loans/{lid}/terms", json={"expected_terms_version": 1, "due_on": "2027-02-25"}
    )
    assert r.status_code == 200, r.text
    g = client.post(f"/api/loan-goals/{g['goal_id']}/advance").json()
    assert g["plan_version"] == 2 and "2027-01-25 → 2027-02-25" in g["replan_reasons"][-1]["reason"]
    assert g["next_check_on"] == "2027-02-25"
    _repay(client, lid, 700_000, "bank-0220")
    g = client.post(f"/api/loan-goals/{g['goal_id']}/advance").json()
    assert g["status"] == "waiting_external"  # 잔액 0이어도 양측 확인 전에는 완료 아님
    snap = client.get(f"/api/loans/{lid}").json()["repayment_snapshot"]
    for role in ("owner", "counterparty"):
        c = client.post(
            f"/api/loans/{lid}/confirmations",
            json={
                "actor_role": role,
                "target_version": snap["version"],
                "target_hash": snap["hash"],
            },
        )
        assert c.status_code in (200, 201), c.text
    assert client.get(f"/api/loans/{lid}").json()["loan"]["status"] == "completed"
    g = client.post(f"/api/loan-goals/{g['goal_id']}/advance").json()
    assert g["status"] == "completed" and g["next_check_on"] is None
    before = g["updated_at"]
    lg.advance_all(_store(), as_of=now() + timedelta(days=30))
    assert client.get("/api/loan-goals").json()[0]["updated_at"] == before  # 완료 뒤 침묵


def test_missing_terms_holds_and_cancel_stops(client):
    lid = client.post("/api/loans", json={"principal": None}).json()["loan"]["loan_id"]
    g = client.post("/api/loan-goals", json={"loan_id": lid}).json()
    assert g["status"] == "on_hold"
    assert next(s for s in g["steps"] if s["kind"] == "confirm_terms")["status"] == "blocked"
    out = client.post(f"/api/loan-goals/{g['goal_id']}/cancel").json()
    assert out["status"] == "cancelled"
    assert client.post(f"/api/loan-goals/{g['goal_id']}/cancel").status_code == 409
    assert client.post("/api/loan-goals", json={"loan_id": "nope"}).status_code == 404

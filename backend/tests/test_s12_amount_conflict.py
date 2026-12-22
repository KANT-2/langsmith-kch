"""S12 상환 금액 충돌과 기한 점검 SILENT 기록의 안전성.

- S12: 상환액과 원금·이자 배분이 다르면 기록·차감 없이 HOLD evidence_conflict.
  같은 접수는 한 번만 HOLD, 고친 금액으로 다시 기록해야 반영. 잘못된 입력은 422 유지
- SILENT 기한 점검 기록: 내부 판단 기록만 남고 사용자 카드·알림·초안·발송은 0, 중복 기록 없음
"""

from app.loans import service as loans
from app.scheduler import tick
from tests.test_loans_api import D0, D3, _loan, _pref, _reason, _tick
from tests.test_scheduler_tick import D3 as D3_DT
from tests.test_scheduler_tick import _loan as _store_loan
from tests.test_scheduler_tick import _store

D7 = "2027-01-18T09:00:00+09:00"
MISMATCH = {
    "amount": 400_000,
    "on": "2027-01-10",
    "evidence_ref": "receipt-r2",
    "principal_applied": 500_000,
    "interest_applied": 0,
}


def _post(client, loan_id, body):
    return client.post(f"/api/loans/{loan_id}/repayments", json=body)


def _cases(client, loan_id):
    return client.get("/api/loan-cases", params={"loan_id": loan_id}).json()


def _deadline_cases(client, loan_id):
    return [c for c in _cases(client, loan_id) if c["meta"]["kind"] == "deadline"]


def _loan_notes(client):
    items = client.get("/api/notifications").json()["items"]
    return [i for i in items if (i.get("target") or {}).get("type") == "loan"]


def test_s12_amount_mismatch_holds_without_recording(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    r = _post(client, loan_id, MISMATCH)
    assert r.status_code == 200, r.text
    got = r.json()
    assert _reason(got["case"]) == ("HOLD", "evidence_conflict")
    assert got["case"]["case"]["artifact_ids"] == []  # 자동 요청서 없음
    assert got["case"]["case"]["checklist"]  # 무엇을 확인할지 남김
    assert got["loan"]["repayments"] == [] and got["loan"]["repayment_version"] == 0
    assert got["balance"] == 1_000_000  # 잔액·원금·이자 차감 없음
    assert client.get("/api/loan-outbox").json() == []
    # 사용자에게는 '확인이 필요한 소식' 하나만 (요청서·발송 알림 없음)
    assert [(n["code"], n["kind"]) for n in _loan_notes(client)] == [("N24", "confirm")]


def test_s12_same_mismatch_twice_is_not_a_second_hold(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _post(client, loan_id, MISMATCH)
    again = _post(client, loan_id, MISMATCH).json()
    assert _reason(again["case"]) == ("SILENT", "duplicate_event")
    assert again["loan"]["repayments"] == [] and again["balance"] == 1_000_000
    holds = [c for c in _cases(client, loan_id) if c["case"]["decision"] == "HOLD"]
    assert len(holds) == 1
    assert len(_loan_notes(client)) == 1


def test_s12_corrected_amount_is_applied_once(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _post(client, loan_id, MISMATCH)
    fixed = {**MISMATCH, "principal_applied": 400_000}
    got = _post(client, loan_id, fixed).json()
    assert _reason(got["case"]) == ("ACTION", "partial_repayment")
    assert got["balance"] == 600_000 and len(got["loan"]["repayments"]) == 1


def test_s12_invalid_input_keeps_422(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    bad = [
        {**MISMATCH, "amount": -1},
        {**MISMATCH, "amount": "많이"},
        {**MISMATCH, "principal_applied": -1},
        {k: v for k, v in MISMATCH.items() if k != "interest_applied"},  # 배분 한쪽만
    ]
    for body in bad:
        assert _post(client, loan_id, body).status_code == 422, body
    assert _cases(client, loan_id) == [] or all(
        c["meta"]["kind"] != "repayment" for c in _cases(client, loan_id)
    )
    assert client.get(f"/api/loans/{loan_id}").json()["loan"]["repayments"] == []


def test_silent_scan_makes_no_card_draft_notification_or_send(client):
    off = _loan(client)["loan"]["loan_id"]
    early = _loan(client)["loan"]["loan_id"]
    _pref(client, off, "off")
    _pref(client, early, "d3")
    rows = _tick(client, D7)
    assert sorted(_reason(r) for r in rows) == [
        ("SILENT", "not_deadline_yet"),
        ("SILENT", "reminder_off"),
    ]
    assert all(r["case"]["artifact_ids"] == [] for r in rows)
    assert _loan_notes(client) == []
    assert client.get("/api/loan-outbox").json() == []


def test_silent_scan_is_recorded_once_per_day_and_reason(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "off")
    for _ in range(3):
        _tick(client, D7)
    _tick(client, "2027-01-18T21:00:00+09:00")  # 같은 날 다른 시각
    assert len(_deadline_cases(client, loan_id)) == 1
    _tick(client, D3)  # 다음 점검일은 새 기록 하나
    assert len(_deadline_cases(client, loan_id)) == 2
    _tick(client, D0)  # D0 기한 이벤트(reminder_off)는 기존 그대로 한 번
    _tick(client, D0)
    reasons = [_reason(c) for c in _deadline_cases(client, loan_id)]
    assert reasons.count(("SILENT", "reminder_off")) == 3
    assert _loan_notes(client) == []


def test_scheduler_tick_counts_no_silent_scan_as_event_or_notification():
    store = _store()
    _store_loan(store, reminder="off")
    report = tick.tick_store(store, as_of=D3_DT)
    assert report["deadlines_new"] == 0
    assert report["notifications_new"] == 0
    assert store.list_docs("notification") == []
    rows = [r for r in loans.list_cases(store) if r["meta"]["kind"] == "deadline"]
    assert [(r["case"]["decision"], r["case"]["reasons"][0]) for r in rows] == [
        ("SILENT", "reminder_off")
    ]
    again = tick.tick_store(store, as_of=D3_DT)
    assert again["events_new"] == 0
    assert sum(r["meta"]["kind"] == "deadline" for r in loans.list_cases(store)) == 1

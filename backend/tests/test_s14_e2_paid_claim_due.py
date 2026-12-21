"""S14-E2: 증빙 없는 '갚았다' 응답 뒤 상환일 당일 점검은 HOLD paid_claim_unverified.

기대값 docs/pm/expected_cases_v1_4.json S14-E2 (HOLD / paid_claim_unverified, 요청서·발송 0).
- 연체로 단정하지 않고, 이미 보낸 D-3 알림이 있어도 조용히(SILENT duplicate_event) 넘기지 않는다
- 잔액은 그대로 (증빙 없는 주장으로 차감하지 않음), 새 요청서·발송함 항목 없음
- 증빙 등록·조건 정정·다른 응답 뒤에는 옛 주장으로 계속 HOLD하지 않는다
- 주장이 없으면 기존 기한 중복 방지(SILENT duplicate_event) 그대로
"""

from tests.test_loans_api import D0, D3, _loan, _pref, _reason, _tick


def _sent_d3(client) -> str:
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    art = _tick(client, D3)[0]["case"]["artifact_ids"][0]
    assert client.post(f"/api/loan-artifacts/{art}/approve").status_code == 200
    return loan_id


def _claim(client, loan_id, choice="paid_claim", **kw):
    r = client.post(f"/api/loans/{loan_id}/responses", json={"choice": choice, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_paid_claim_then_due_day_holds_without_draft(client):
    loan_id = _sent_d3(client)
    assert _reason(_claim(client, loan_id)) == ("HOLD", "paid_claim_unverified")
    outbox = client.get("/api/loan-outbox").json()

    rows = _tick(client, D0)

    assert [_reason(r) for r in rows] == [("HOLD", "paid_claim_unverified")]
    assert rows[0]["case"]["artifact_ids"] == []  # 요청서·안부 초안 없음
    assert rows[0]["case"]["checklist"]  # 무엇을 확인할지 남긴다
    assert client.get("/api/loan-outbox").json() == outbox  # 발송 없음
    assert client.get(f"/api/loans/{loan_id}").json()["balance"] == 1_000_000


def test_due_day_without_claim_keeps_duplicate_policy(client):
    _sent_d3(client)
    assert [_reason(r) for r in _tick(client, D0)] == [("SILENT", "duplicate_event")]


def test_repayment_evidence_clears_old_claim(client):
    loan_id = _sent_d3(client)
    _claim(client, loan_id)
    r = client.post(
        f"/api/loans/{loan_id}/repayments",
        json={"amount": 300_000, "on": "2027-01-24", "evidence_ref": "transfer-0124"},
    )
    assert r.status_code == 200, r.text

    assert [_reason(x) for x in _tick(client, D0)] != [("HOLD", "paid_claim_unverified")]


def test_terms_change_clears_old_claim(client):
    loan_id = _sent_d3(client)
    _claim(client, loan_id)
    r = client.patch(
        f"/api/loans/{loan_id}/terms",
        json={"expected_terms_version": 1, "due_on": "2027-02-10"},
    )
    assert r.status_code == 200, r.text

    rows = _tick(client, "2027-02-10T09:00:00+09:00")
    assert ("HOLD", "paid_claim_unverified") not in [_reason(x) for x in rows]


def test_later_planned_response_replaces_claim(client):
    loan_id = _sent_d3(client)
    _claim(client, loan_id, text="보냈어", occurred_at="2027-01-23T10:00:00+09:00")
    _claim(
        client,
        loan_id,
        "planned",
        text="아 아직이야, 당일에 보낼게",
        occurred_at="2027-01-23T11:00:00+09:00",
    )

    assert ("HOLD", "paid_claim_unverified") not in [_reason(x) for x in _tick(client, D0)]

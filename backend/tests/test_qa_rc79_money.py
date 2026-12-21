"""독립 QA #79(7a1fc0f) 돈 계산 재현 2건의 회귀 시험.

- QA-P1-01: 같은 금액의 두 번째 실제 입금이 '같은 응답'으로 처리돼 사라지던 문제.
  화면이 보내는 client_request_id가 다르면 새 입금으로 세고, 같으면 한 번만 센다.
  id가 없을 때 같은 금액을 한 번으로 보는 예전 동작(test_refund_p0 두 번 누름·동시 응답)은 그대로다.
- QA-P1-02: 차용 상환의 같은 증빙 중복, 남은 원금 초과, 이미 취소한 상환 재취소.
"""

from tests.test_loans_api import _loan, _repay
from tests.test_refund_wave3 import _respond, _setup_asked

FULL = 1_920_000


def _check(client, case_id):
    r = client.get(f"/api/cases/{case_id}/refund-plan")
    assert r.status_code == 200, r.text
    return r.json()


def test_same_amount_second_deposit_counts_with_new_request_id(client):
    cid = _setup_asked(client)["case_id"]
    a = _respond(client, cid, "partial", received_amount=100_000, client_request_id="req-aaaa-0001")
    b = _respond(client, cid, "partial", received_amount=100_000, client_request_id="req-bbbb-0002")
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    chk = _check(client, cid)
    assert (chk["received_amount"], chk["remaining_amount"]) == (200_000, FULL - 200_000)
    partials = [h for h in chk["history"] if h["response"] == "partial"]
    assert [h["request_id"] for h in partials] == ["req-aaaa-0001", "req-bbbb-0002"]


def test_same_request_id_is_counted_once(client):
    cid = _setup_asked(client)["case_id"]
    for _ in range(3):
        r = _respond(
            client, cid, "partial", received_amount=100_000, client_request_id="req-same-0001"
        )
        assert r.status_code == 200, r.text
    chk = _check(client, cid)
    assert chk["received_amount"] == 100_000
    assert sum(h["response"] == "partial" for h in chk["history"]) == 1


def test_without_request_id_same_amount_still_counts_once(client):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=100_000)
    _respond(client, cid, "partial", received_amount=100_000)
    assert _check(client, cid)["received_amount"] == 100_000


def test_short_request_id_rejected(client):
    cid = _setup_asked(client)["case_id"]
    r = _respond(client, cid, "partial", received_amount=100_000, client_request_id="x")
    assert r.status_code == 422
    assert _check(client, cid)["received_amount"] in (None, 0)


def test_duplicate_repayment_same_evidence_409(client):
    loan_id = _loan(client, principal=100_000)["loan"]["loan_id"]
    assert _repay(client, loan_id, 5_000, "bank:dup")["balance"] == 95_000
    r = client.post(
        f"/api/loans/{loan_id}/repayments",
        json={"amount": 5_000, "on": "2027-01-10", "evidence_ref": "bank:dup"},
    )
    assert r.status_code == 409 and r.json()["error"] == "duplicate_repayment", r.text
    assert client.get(f"/api/loans/{loan_id}").json()["balance"] == 95_000
    # 같은 금액이라도 다른 날·다른 증빙이면 새 상환
    assert _repay(client, loan_id, 5_000, "bank:other")["balance"] == 90_000


def test_overpaid_repayment_422_balance_kept(client):
    loan_id = _loan(client, principal=100_000)["loan"]["loan_id"]
    r = client.post(
        f"/api/loans/{loan_id}/repayments",
        json={"amount": 10_000_000, "on": "2027-01-10", "evidence_ref": "bank:big"},
    )
    assert r.status_code == 422 and r.json()["error"] == "overpaid", r.text
    got = client.get(f"/api/loans/{loan_id}").json()
    assert got["balance"] == 100_000 and got["loan"]["repayment_version"] == 0


def test_revoke_twice_409_version_kept(client):
    loan_id = _loan(client, principal=100_000)["loan"]["loan_id"]
    rid = _repay(client, loan_id, 5_000, "bank:1")["loan"]["repayments"][0]["repayment_id"]
    first = client.post(f"/api/loans/{loan_id}/repayments/{rid}/revoke")
    assert first.status_code == 200, first.text
    version = first.json()["loan"]["repayment_version"]
    again = client.post(f"/api/loans/{loan_id}/repayments/{rid}/revoke")
    assert again.status_code == 409 and again.json()["error"] == "already_revoked", again.text
    assert client.get(f"/api/loans/{loan_id}").json()["loan"]["repayment_version"] == version

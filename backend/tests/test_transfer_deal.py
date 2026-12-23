"""H-3. 양도·양수 진행 기록 — 합의 버전, 따로 적는 세 사실, 멱등·격리, 원본 불변."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.v15.common import now_kst
from tests._v15_helpers import client_for
from tests.test_flow import user

URL = "/api/transfer-deals"
TODAY = now_kst().date()
EXPIRES = (TODAY + timedelta(days=90)).isoformat()
HANDOVER = (TODAY + timedelta(days=7)).isoformat()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()
TERMS = {
    "price": 900_000,
    "fee": 50_000,
    "fee_payer": "buyer",
    "handover_on": HANDOVER,
    "center_consent": True,
}


@pytest.fixture
def ctx():
    with client_for([user("pass-a", contract__expires_on=EXPIRES), user("pass-b")]) as (c, store):
        yield c, store


def _start(client, **body):
    r = client.post(URL, json=body or {"pass_id": "pass-a"})
    assert r.status_code == 201, r.text
    return r.json()


def _do(client, deal, action, method="post", status=200, **body):
    r = client.request(
        method,
        f"{URL}/{deal['deal_id']}/{action}",
        json={"expected_version": deal["version"], **body},
    )
    assert r.status_code == status, r.text
    return r.json()


def _agree_both(client, deal, **terms):
    deal = _do(client, deal, "terms", "patch", **{**TERMS, **terms})
    for party in ("me", "other"):
        deal = _do(client, deal, "agree", party=party, terms_version=deal["terms_version"])
    return deal


def test_seller_full_journey_keeps_pass_untouched(ctx):
    client, store = ctx
    before = store.get_pass("pass-a").model_dump()
    deal = _start(client)
    assert (deal["role"], deal["status"]) == ("seller", "NEGOTIATING")
    assert deal["terms"]["remaining_sessions"] == 32 and deal["terms"]["expires_on"] == EXPIRES
    deal = _agree_both(client, deal)
    assert deal["status"] == "AGREED"
    assert deal["money"]["buyer_total"] == 950_000 and deal["money"]["seller_net"] == 900_000
    assert any("남은 할부" in w for w in deal["warnings"])

    deal = _do(client, deal, "checks", "patch", paid_amount=400_000)
    assert deal["status"] == "IN_PROGRESS" and deal["money"]["unpaid_amount"] == 500_000
    assert any("명의가 아직 내 이름" in w for w in deal["warnings"])
    deal = _do(client, deal, "checks", "patch", registered_on=YESTERDAY)
    assert any("대금이 남아" in w for w in deal["warnings"])
    _do(client, deal, "complete", status=409)

    deal = _do(client, deal, "checks", "patch", paid_amount=900_000)
    assert deal["status"] == "IN_PROGRESS"  # 이용 확인이 아직 없다
    deal = _do(client, deal, "checks", "patch", usable_on=TODAY.isoformat())
    assert deal["status"] == "HANDOVER_PENDING"
    deal = _do(client, deal, "complete")
    assert deal["status"] == "COMPLETED"
    assert deal["transaction_performed"] is False and deal["other_party_verified"] is False
    assert store.get_pass("pass-a").model_dump() == before
    assert not store.outbox
    # 넘긴 이용권을 다시 넘길 수 없고, 끝난 기록은 바뀌지 않는다
    again = client.post(URL, json={"pass_id": "pass-a"})
    assert again.status_code == 409 and again.json()["error"] == "already_completed"
    assert _do(client, deal, "cancel", status=409, reason="changed_mind")["error"] == "deal_closed"


def test_buyer_starts_from_listing_and_unknown_fee_stays_unknown(ctx):
    client, _ = ctx
    known = _start(client, listing_id="tl-01")
    assert known["role"] == "buyer" and known["demo_listing"] is True
    assert (known["terms"]["price"], known["terms"]["fee"]) == (900_000, 50_000)
    assert known["money"]["buyer_total"] is None  # 누가 낼지 모르면 합계를 만들지 않는다
    unknown = _start(client, listing_id="tl-02")
    assert unknown["terms"]["fee"] is None
    assert "fee" in [m["code"] for m in unknown["missing_terms"]]


def test_start_rejects_bad_sources(ctx):
    client, _ = ctx
    for body, status, code in [
        ({}, 422, "one_source"),
        ({"pass_id": "pass-a", "listing_id": "tl-01"}, 422, "one_source"),
        ({"pass_id": "nope"}, 404, "pass_not_found"),
        ({"listing_id": "nope"}, 404, "listing_not_found"),
        ({"listing_id": "tl-03"}, 422, "listing_is_buy"),
    ]:
        r = client.post(URL, json=body)
        assert (r.status_code, r.json()["error"]) == (status, code), r.text
    assert client.post(URL, json={"pass_id": "pass-a", "phone": "x"}).status_code == 422


def test_one_active_deal_per_pass_and_restart_after_cancel(ctx):
    client, _ = ctx
    deal = _start(client)
    dup = client.post(URL, json={"pass_id": "pass-a"})
    assert dup.status_code == 409 and dup.json()["deal_id"] == deal["deal_id"]
    _start(client, pass_id="pass-b")  # 다른 이용권은 따로 진행한다
    _do(client, deal, "cancel", reason="changed_mind")
    assert _start(client)["deal_id"] != deal["deal_id"]
    rows = client.get(URL).json()
    assert rows["count"] == 3 and rows["items"][-1]["status"] == "CANCELLED"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"price": None}, "price"),
        ({"fee": None}, "fee"),
        ({"fee_payer": None}, "fee_payer"),
        ({"remaining_sessions": 0}, "no_sessions"),
        ({"expires_on": TODAY.isoformat()}, "expired"),
        ({"handover_on": None}, "handover_on"),
        ({"handover_on": (TODAY + timedelta(days=91)).isoformat()}, "handover_late"),
        ({"center_consent": None}, "center_consent"),
        ({"center_consent": False}, "center_consent"),
    ],
)
def test_cannot_agree_until_terms_are_known(ctx, change, code):
    client, _ = ctx
    deal = _start(client, listing_id="tl-01")
    deal = _do(client, deal, "terms", "patch", **{**TERMS, "expires_on": EXPIRES, **change})
    assert code in [m["code"] for m in deal["missing_terms"]]
    out = _do(client, deal, "agree", status=422, party="me", terms_version=deal["terms_version"])
    assert out["error"] == "terms_incomplete"


def test_changed_terms_drop_both_agreements(ctx):
    client, _ = ctx
    deal = _agree_both(client, _start(client))
    old = deal["terms_version"]
    same = _do(client, deal, "terms", "patch", price=900_000)
    assert same["status"] == "AGREED"  # 같은 값이면 동의를 풀지 않는다
    deal = _do(client, same, "terms", "patch", price=850_000)
    assert deal["agreed"] == {"me": None, "other": None} and deal["status"] == "NEGOTIATING"
    stale = _do(client, deal, "agree", status=409, party="other", terms_version=old)
    assert stale["error"] == "stale_terms"
    assert _do(client, deal, "checks", "patch", status=409, paid_amount=1)["error"] == "not_agreed"


def test_pass_change_after_agreement_blocks_completion(ctx):
    client, store = ctx
    deal = _agree_both(client, _start(client))
    deal = _do(
        client,
        deal,
        "checks",
        "patch",
        paid_amount=900_000,
        registered_on=YESTERDAY,
        usable_on=TODAY.isoformat(),
    )
    store.save_pass(user("pass-a", contract__expires_on=EXPIRES, usage__used_sessions=9))
    shown = client.get(f"{URL}/{deal['deal_id']}").json()
    assert shown["changed_since_agreed"] == ["remaining_sessions"]
    assert _do(client, deal, "complete", status=409)["error"] == "pass_changed"


def test_checks_reject_impossible_records(ctx):
    client, _ = ctx
    deal = _agree_both(client, _start(client))
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    for body, code in [
        ({"paid_amount": 900_001}, "overpaid"),
        ({"registered_on": tomorrow}, "future_date"),
        ({"usable_on": TODAY.isoformat()}, "register_first"),
        ({"registered_on": TODAY.isoformat(), "usable_on": YESTERDAY}, "date_order"),
    ]:
        assert _do(client, deal, "checks", "patch", status=422, **body)["error"] == code
    paid = _do(client, deal, "checks", "patch", paid_amount=500_000)
    assert _do(client, paid, "terms", "patch", status=422, price=400_000)["error"] == (
        "price_below_paid"
    )
    # 잘못 적은 기록은 되돌릴 수 있다
    assert _do(client, paid, "checks", "patch", paid_amount=0)["status"] == "AGREED"


def test_double_click_is_applied_once(ctx):
    client, _ = ctx
    deal = _agree_both(client, _start(client))
    _do(client, deal, "checks", "patch", paid_amount=400_000)
    second = _do(client, deal, "checks", "patch", status=409, paid_amount=400_000)
    assert second["error"] == "version_conflict"
    kinds = [e["kind"] for e in client.get(f"{URL}/{deal['deal_id']}").json()["events"]]
    assert kinds.count("checked") == 1


def test_cancel_after_payment_keeps_the_money_visible(ctx):
    client, _ = ctx
    deal = _agree_both(client, _start(client, listing_id="tl-01"), expires_on=EXPIRES)
    deal = _do(client, deal, "checks", "patch", paid_amount=300_000)
    deal = _do(client, deal, "cancel", reason="center_refused")
    assert deal["status"] == "CANCELLED"
    assert "보낸 돈 300,000원" in deal["warnings"][0]


def test_other_session_cannot_see_the_deal():
    with TestClient(app) as a, TestClient(app) as b:
        for c in (a, b):
            assert c.post("/api/session").status_code < 300
        deal = _start(a, listing_id="tl-01")
        assert b.get(f"{URL}/{deal['deal_id']}").status_code == 404
        assert b.get(URL).json()["count"] == 0
        _do(b, deal, "cancel", status=404, reason="changed_mind")
        assert a.get(f"{URL}/{deal['deal_id']}").json()["status"] == "NEGOTIATING"

"""H. 중고 이용권 양수 검토 (읽기 전용) — 양도 조건·잔여/만료·수수료·사업자 상태·승계·추가 확인."""

from __future__ import annotations

import pytest

from tests._v15_helpers import client_for
from tests.test_flow import user


@pytest.fixture
def ctx():
    passes = [
        user(
            "pass-a",
            contract__expires_on="2027-03-31",
            business__biz_reg_no="000-00-00001",  # 가상 명부: 계속사업
        ),
        user(
            "pass-b",
            business__name="B필라테스",
            business__branch="합정점",
            business__biz_reg_no="000-00-00002",  # 가상 명부: 폐업
            contract__expires_on="2027-02-28",
        ),
    ]
    with client_for(passes) as (c, store):
        yield c, store


def test_review_from_registered_pass_is_read_only_and_checks_consent(ctx):
    client, store = ctx
    before_outbox = len(client.get("/api/outbox").json())
    before_pass = client.get("/api/passes/pass-a").json()

    r = client.post(
        "/api/transfer-reviews",
        json={
            "pass_id": "pass-a",
            "as_of": "2026-12-22",
            "seller_name": "김양도",
            "seller_is_contract_member": True,
            "business_consent_confirmed": False,
        },
    )
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["read_only"] is True and out["transaction_performed"] is False
    assert out["actions_performed"] == []
    assert "결제·송금" in out["no_payment_note"]

    # 양도 가능 조건: 계약서 양도 조항 있음 + 사업자 동의 미확인 → 동의 필요
    tr = out["transferability"]
    assert tr["status"] == "needs_business_consent" and tr["requires_business_consent"] is True
    assert any("양도" in (b.get("text") or "") for b in tr["basis"])
    # 승계는 확인 필요로 둔다
    assert out["contract_succession"]["status"] == "needs_confirmation"
    assert "승계" in out["contract_succession"]["basis_note"]

    # 잔여 횟수·만료·잔여 가치 (모르면 None)
    rem = out["remaining"]
    assert rem["total_sessions"] == 40 and rem["used_sessions"] == 8
    assert rem["remaining_sessions"] == 32 and rem["expires_on"] == "2027-03-31"
    assert rem["days_left"] == 99
    assert rem["remaining_value_estimate"] == 1_920_000

    # 수수료: 문구 없음 → 0원으로 단정하지 않는다
    assert out["transfer_fee"]["found"] is False
    assert "없다는 뜻은 아니에요" in out["transfer_fee"]["note"]

    # 사업자 상태: 가상 명부 계속사업
    bs = out["business_status"]
    assert bs["ok"] is True and bs["status"] == "active" and bs["source"] == "fake"
    assert bs["label"] == "계속사업(정상 영업)"

    # 추가 확인 사항 목록
    ids = [c["id"] for c in out["additional_checks"]]
    assert {"business_consent", "seller_identity", "remaining_usage", "biz_status"} <= set(ids)
    assert out["warnings"] == []

    # 읽기 전용: 이용권·발송함을 바꾸지 않는다
    assert client.get("/api/passes/pass-a").json() == before_pass
    assert len(client.get("/api/outbox").json()) == before_outbox
    assert store.get_doc("transfer_review", out["review_id"]) is not None

    # 동의 확인되면 가능 쪽으로 바뀐다
    ok = client.post(
        "/api/transfer-reviews",
        json={
            "pass_id": "pass-a",
            "as_of": "2026-12-22",
            "business_consent_confirmed": True,
            "seller_is_contract_member": True,
        },
    ).json()
    assert ok["transferability"]["status"] == "allowed_with_consent"
    assert ok["contract_succession"]["status"] == "possible_with_consent"


def test_closed_business_and_seller_mismatch_produce_warnings(ctx):
    client, store = ctx
    r = client.post(
        "/api/transfer-reviews",
        json={"pass_id": "pass-b", "as_of": "2026-12-22", "seller_is_contract_member": False},
    )
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["business_status"]["status"] == "closed" and out["business_status"]["closed_on"]
    assert any("폐업" in w for w in out["warnings"])
    assert any("명의자와 달라요" in w for w in out["warnings"])
    # 양도인 명의자 확인을 안 했으면 확인 필요 경고
    r2 = client.post(
        "/api/transfer-reviews", json={"pass_id": "pass-b", "as_of": "2026-12-22"}
    ).json()
    assert any("본인인지 확인하지 않았어요" in w for w in r2["warnings"])


def test_listing_payload_review_prohibited_clause_fee_percent_and_roadmap(ctx):
    client, store = ctx
    r = client.post(
        "/api/transfer-reviews",
        json={
            "as_of": "2026-12-22",
            "seller_name": "중고판매자",
            "payload": {
                "business_name": "D필라테스",
                "total_sessions": 20,
                "used_sessions": 5,
                "expires_on": "2027-01-03",
                "price": 1_000_000,
                "clauses": [
                    {
                        "clause_id": "t1",
                        "title": "양도",
                        "text": "회원은 양도할 수 없으며 양도 수수료 5%를 낸다.",
                    },
                ],
            },
        },
    )
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["pass_id"] is None and out["source"] == "listing_input"
    assert out["transferability"]["status"] == "prohibited_by_clause"
    assert out["transfer_fee"]["found"] is True and out["transfer_fee"]["percent"] == 5.0
    assert out["remaining"]["remaining_sessions"] == 15
    assert out["remaining"]["days_left"] == 12
    # 사업자번호가 없으면 조회하지 않고 확인 필요로
    assert out["business_status"]["ok"] is False
    assert any("사업자등록번호가 없어" in w for w in out["warnings"])
    assert any("만료가 12일" in w for w in out["warnings"])
    # 로드맵 항목은 제공하지 않음으로 정직하게
    assert out["roadmap"]["market_price_comparison"]["available"] is False
    assert out["roadmap"]["family_management"]["available"] is False


def test_transfer_review_api_validation_list_and_get(ctx):
    client, store = ctx
    assert client.post("/api/transfer-reviews", json={}).status_code == 422
    assert client.post("/api/transfer-reviews", json={"pass_id": "nope"}).status_code == 404
    created = client.post("/api/transfer-reviews", json={"pass_id": "pass-a"}).json()
    listing = client.get("/api/transfer-reviews").json()
    assert listing["count"] == 1 and listing["items"][0]["review_id"] == created["review_id"]
    got = client.get(f"/api/transfer-reviews/{created['review_id']}")
    assert got.status_code == 200 and got.json()["review_id"] == created["review_id"]
    assert client.get("/api/transfer-reviews/trv-nope").status_code == 404

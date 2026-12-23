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
            contract__clauses=[
                {
                    "clause_id": "personal",
                    "title": "회원 양도",
                    "text": "회원은 센터 동의를 받아 이용권을 양도할 수 있습니다.",
                }
            ],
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


def test_review_from_registered_pass_is_read_only_and_checks_consent(ctx, monkeypatch):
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

    # 가상 명부는 허용 근거가 아니다. 정상 조회 형식도 네트워크 없이 대역으로 확인한다.
    fake = client.post(
        "/api/transfer-reviews",
        json={
            "pass_id": "pass-a",
            "seller_is_contract_member": True,
            "as_of": "2026-12-22",
            "business_consent_confirmed": True,
        },
    ).json()
    assert fake["transferability"]["status"] == "needs_confirmation"

    class ActiveResponse:
        def lookup(self, _number):
            return {"source": "nts", "status": "active", "ok": True}

    monkeypatch.setattr(client.app.state, "status_provider", ActiveResponse(), raising=False)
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


def check(client, text, **options):
    payload = {
        "text": text,
        "total_sessions": 30,
        "used_sessions": 10,
        "expires_on": "2027-05-01",
        "biz_reg_no": "000-00-00001",
        **options.pop("fields", {}),
    }
    result = client.post(
        "/api/transfer-reviews",
        json={
            "payload": payload,
            "save": False,
            "seller_is_contract_member": True,
            "business_consent_confirmed": True,
            "as_of": "2026-12-22",
            **options,
        },
    )
    assert result.status_code == 201, result.text
    return result.json()


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("양도 수수료 3만원", 30000),
        ("양도 수수료 5천 원", 5000),
        ("양도 수수료 2만 5천원", 25000),
        ("명의 변경 수수료 35,000원", 35000),
        ("양도 수수료 1.5만원", 15000),
    ],
)
def test_fee(ctx, text, amount):
    out = check(ctx[0], text)
    assert out["transfer_fee"]["amount"] == amount
    assert out["transferability"]["permission"] is None


@pytest.mark.parametrize(
    ("text", "permission"),
    [
        ("센터가 영업을 양도할 수 있습니다.", None),
        ("이용권 양도 불가", False),
        ("가족에 한해 양도 가능", None),
        ("안내 " * 100 + "양도 금지", False),
        ("양도 가능. 양도 금지.", False),
        ("양도 신청 7일 전까지", None),
    ],
)
def test_no_permission(ctx, text, permission):
    out = check(ctx[0], text)
    assert out["transferability"]["permission"] is permission
    assert out["contract_succession"]["status"] == "needs_confirmation"


@pytest.mark.parametrize(
    "opts",
    [
        {"fields": {"expires_on": None}},
        {"fields": {"used_sessions": None}},
        {"fields": {"used_sessions": 30}},
        {"fields": {"expires_on": "2025-12-22"}},
        {"listing_only": True},
        {"seller_is_contract_member": False},
        {"fields": {"biz_reg_no": "000-00-00002"}},
        {"business_consent_confirmed": False},
    ],
)
def test_block(ctx, opts, monkeypatch):
    class Lookup:
        def lookup(self, number):
            return {
                "source": "nts",
                "status": "closed" if number.endswith("2") else "active",
                "ok": True,
            }

    monkeypatch.setattr(ctx[0].app.state, "status_provider", Lookup(), raising=False)
    out = check(ctx[0], "회원권 양도 가능", **opts)
    assert out["transferability"]["status"] != "allowed_with_consent"


@pytest.mark.parametrize(
    ("situation", "key"),
    [
        ("closed", "yoga_pilates_terms:art12-p1"),
        ("refused", "civil:548"),
        ("refund", "dispute_criteria_sports:art4-i2"),
        ("business_transfer", "sports:27-1"),
    ],
)
@pytest.mark.parametrize("role", ["buyer", "seller"])
def test_incidents(ctx, role, situation, key):
    c, store = ctx
    out = check(c, "양도 가능", role=role, situation=situation)
    assert out["contract_succession"]["status"] == "needs_confirmation"
    assert key in [a["article_id"] for ref in out["legal_basis"] for a in ref["articles"]]
    assert out["drafts"][0]["to"] == "센터"
    if situation == "business_transfer":
        assert len(out["drafts"]) == 1
    else:
        assert out["drafts"][1]["to"] == ("판매자" if role == "buyer" else "구매자")
    assert store.get_doc("transfer_review", out["review_id"]) is None
    assert not out["actions_performed"]


def test_old_and_ambiguous(ctx):
    out = check(ctx[0], "양도 수수료 3만원 또는 5만원", as_of="2024-01-01")
    assert out["transfer_fee"]["type"] == "mentioned"
    assert out["legal_basis"] == [] and not out["questions"]
    assert not check(ctx[0], "양도 가능. 해지 수수료 10%")["transfer_fee"]["found"]
    assert (
        ctx[0]
        .post("/api/transfer-reviews", json={"payload": {"total_sessions": 1, "used_sessions": 3}})
        .status_code
        == 422
    )


@pytest.mark.parametrize(("role", "phrase"), [("buyer", "이미 보낸"), ("seller", "이미 받은")])
def test_paid(ctx, role, phrase):
    out = check(ctx[0], "동의 없이 양도 금지", role=role, payment_made=True, situation="refused")
    assert phrase in out["drafts"][1]["text"]
    assert out["transferability"]["permission"] is None


def test_partial_record(ctx):
    out = check(
        ctx[0],
        "양도 가능",
        fields={
            "total_sessions": None,
            "used_sessions": None,
            "remaining_sessions": 12,
            "biz_reg_no": None,
        },
    )
    assert out["remaining"]["remaining_sessions"] == 12
    assert out["remaining"]["total_sessions"] is None
    assert out["transferability"]["status"] == "needs_confirmation"


@pytest.mark.parametrize(
    "clause", ["양도 가능. 가족에 한해 양도 가능.", "양도는 1회 한정. 양도 가능."]
)
def test_multiple_conditions(ctx, clause):
    assert check(ctx[0], clause)["transferability"]["permission"] is None


# --- 역할별 예외 상황: 계약금·잔금·명의 변경·휴업·연락 두절·기간권


def _listing(client, **extra):
    body = {
        "as_of": "2026-12-22",
        "payload": {
            "business_name": "C필라테스 망원점",
            "text": "회원은 센터 동의를 받아 이용권을 양도할 수 있습니다.",
            "total_sessions": 30,
            "used_sessions": 10,
            "expires_on": "2027-06-30",
        },
        "save": False,
    }
    body.update(extra)
    return client.post("/api/transfer-reviews", json=body)


def test_partial_payment_blocks_ready_and_asks_balance(ctx):
    client, _ = ctx
    r = _listing(client, role="buyer", payment_stage="partial")
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["payment_made"] is True and out["payment_stage"] == "partial"
    assert out["transferability"]["status"] != "allowed_with_consent"
    assert "잔금" in out["transferability"]["label"]
    assert any("잔금은 더 보내지 마세요" in w for w in out["warnings"])
    other = next(d for d in out["drafts"] if d["to"] == "판매자")
    assert "남은 금액" in other["text"] and "잔금 지급일" in other["text"]


def test_registered_but_unpaid_seller_is_told_to_check_real_deposit(ctx):
    client, _ = ctx
    out = _listing(client, role="seller", payment_stage="none", registered=True).json()
    assert (
        out["transferability"]["label"]
        == "명의는 바뀌었지만 대금이 남았어요. 입금 날짜를 확인해 주세요."
    )
    assert out["transferability"]["requires_business_consent"] is False
    assert "실제 입금액" in out["next_step"]
    buyer_draft = next(d for d in out["drafts"] if d["to"] == "구매자")
    assert "지급 예정일" in buyer_draft["text"]


def test_payment_conflict_and_mixed_sources_are_rejected(ctx):
    client, _ = ctx
    r = _listing(client, payment_stage="none", payment_made=True)
    assert r.status_code == 422 and r.json()["error"] == "payment_conflict"
    r = client.post(
        "/api/transfer-reviews",
        json={"pass_id": "pass-a", "payload": {"text": "양도 가능"}, "save": False},
    )
    assert r.status_code == 422 and r.json()["error"] == "mixed_sources"


def test_interrupted_is_not_treated_as_closure(ctx):
    client, _ = ctx
    out = _listing(client, situation="interrupted").json()
    assert out["situation"] == "interrupted"
    assert (
        out["transferability"]["label"] == "센터에 운영 재개일과 이용 기간 연장 여부를 물어보세요."
    )
    assert any("휴업과 폐업은 달라요" in w for w in out["warnings"])
    assert not any(w.startswith("폐업 공지") for w in out["warnings"])
    assert "재개 일정" in out["next_step"]


def test_unreachable_buyer_is_told_to_stop_paying(ctx):
    client, _ = ctx
    out = _listing(client, role="buyer", situation="unreachable").json()
    assert out["transferability"]["label"].startswith("추가로 돈을 보내지 말고")
    assert any("연락을 시도한 날짜" in w for w in out["warnings"])
    assert out["transferability"]["status"] != "allowed_with_consent"


def test_duration_pass_does_not_warn_missing_sessions(ctx):
    client, _ = ctx
    body = {
        "as_of": "2026-12-22",
        "payload": {
            "business_name": "D헬스 성수점",
            "text": "회원은 센터 동의를 받아 이용권을 양도할 수 있습니다.",
            "expires_on": "2027-06-30",
            "duration_only": True,
        },
        "save": False,
    }
    out = client.post("/api/transfer-reviews", json=body).json()
    assert out["remaining"]["duration_only"] is True
    assert not any("남은 횟수" in w for w in out["warnings"])
    center = next(d for d in out["drafts"] if d["to"] == "센터")
    assert "남은 기간과" in center["text"]
    body["payload"]["total_sessions"] = 10
    r = client.post("/api/transfer-reviews", json=body)
    assert r.status_code == 422 and r.json()["error"] == "mixed_usage"


def test_invalid_expiry_text_is_rejected(ctx):
    client, _ = ctx
    r = client.post(
        "/api/transfer-reviews",
        json={"payload": {"text": "양도 가능", "expires_on": "2027-02-30"}, "save": False},
    )
    assert r.status_code == 422 and r.json()["error"] == "invalid_expiry"


def test_save_false_leaves_no_review_or_outbox(ctx):
    client, _ = ctx
    before_reviews = client.get("/api/transfer-reviews").json()
    before_outbox = client.get("/api/outbox").json()
    assert _listing(client, payment_stage="full", registered=True).status_code == 201
    assert client.get("/api/transfer-reviews").json() == before_reviews
    assert client.get("/api/outbox").json() == before_outbox


@pytest.mark.parametrize(
    ("stage", "expected", "banned"),
    [
        ("full", "명의 변경이 접수됐는지", "보류"),
        ("partial", "잔금은 보내지 말고", "보류"),
        ("none", "송금을 보류", "잔금"),
        ("unknown", "송금을 보류", "잔금"),
    ],
)
def test_buyer_next_step_follows_what_was_already_paid(ctx, stage, expected, banned):
    client, _ = ctx
    out = _listing(client, role="buyer", payment_stage=stage, registered=False).json()
    assert expected in out["next_step"] and banned not in out["next_step"]


def _closure_case(store, pass_id="pass-a", *, supersedes=None, **changes):
    from datetime import date

    from app.approval.store import new_id, now
    from app.schemas import Case, Decision, NoticeClassification, NoticeType, ReasonCode

    case = Case(
        case_id=new_id("case"),
        pass_id=pass_id,
        notice_id=new_id("notice"),
        decision=changes.get("decision", Decision.ACTION),
        reasons=[ReasonCode.CLOSURE_WITH_REMAINING],
        summary="확인용 사건",
        classification=NoticeClassification(
            notice_type=changes.get("kind", NoticeType.CLOSURE),
            effective_on=date(2026, 12, 31),
            is_official=True,
            evidence_quote="운영을 종료합니다",
        ),
        supersedes_case_id=supersedes,
        created_at=now(),
    )
    store.save_case(case)
    return case


def _pass_review(client, **extra):
    body = {"pass_id": "pass-a", "role": "seller", "as_of": "2026-12-23", "save": False}
    r = client.post("/api/transfer-reviews", json={**body, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_known_closure_notice_is_told_before_a_normal_transfer(ctx):
    client, store = ctx
    assert _pass_review(client)["situation"] == "normal"
    _closure_case(store)
    out = _pass_review(client)
    assert out["situation"] == "closed"
    assert "폐업을 공지한 센터" in out["transferability"]["label"]
    assert any("2026년 12월 31일" in w and "구매자에게" in w for w in out["warnings"])
    buyer = next(d for d in out["drafts"] if d["to"] == "구매자")
    assert "문을 닫는다고 공지했어요" in buyer["text"]  # 구매자에게 숨기지 않는다
    # 다른 상황을 골랐으면 그 상황은 그대로 두고 공지만 알린다
    refused = _pass_review(client, situation="refused")
    assert refused["situation"] == "refused"
    assert any("문을 닫는다고" in w for w in refused["warnings"])


def test_rumor_other_pass_or_corrected_closure_is_not_called_closed(ctx):
    from app.schemas import Decision, NoticeType

    client, store = ctx
    _closure_case(store, "pass-b")
    _closure_case(store, decision=Decision.HOLD)
    first = _closure_case(store)
    _closure_case(store, supersedes=first.case_id, kind=NoticeType.OTHER, decision=Decision.SILENT)
    out = _pass_review(client)
    assert out["situation"] == "normal"
    assert not any("문을 닫는다고" in w for w in out["warnings"])

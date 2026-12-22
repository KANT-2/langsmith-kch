"""P0-02 놓친 권리·불리한 계약 조건 발견 — 계약 조항 추출, 기준일 법령 비교, 불리한 조건 표시."""

from scripts.p0_repro._common import CLOSURE, client, notice

AS_OF = "2026-12-22"

UNFAVORABLE_CLAUSES = [
    {
        "clause_id": "c1",
        "title": "유효기간",
        "text": "유효기간이 지나면 남은 수업횟수는 모두 소멸하며 "
        "환불이나 보강을 요청할 수 없습니다.",
    },
    {
        "clause_id": "c2",
        "title": "양도",
        "text": "회원은 이용권을 다른 사람에게 양도할 수 없습니다.",
    },
    {
        "clause_id": "c3",
        "title": "자동결제",
        "text": "자동결제는 해지할 수 없으며 해지 시 수수료가 별도로 부과됩니다.",
    },
    {
        "clause_id": "c4",
        "title": "해지",
        "text": "중도 해지 시 위약금은 결제 금액 전액으로 합니다.",
    },
    {
        "clause_id": "c5",
        "title": "휴회",
        "text": "휴회는 이용권 만료일 14일 전까지 신청할 수 있습니다.",
    },
]


def _review(c, pass_id="pass-a", as_of=AS_OF):
    r = c.get(f"/api/award/passes/{pass_id}/contract-review?as_of={as_of}")
    assert r.status_code == 200, r.text
    return r.json()


def test_extracts_topics_and_flags_unfavorable_conditions_with_verified_basis():
    with client({"contract": {"clauses": UNFAVORABLE_CLAUSES}}) as (c, _store):
        d = _review(c)
        by_topic = {t["topic"]: t for t in d["topics"]}
        assert by_topic["refund"]["contract_found"] is True
        assert by_topic["transfer"]["contract_found"] is True
        assert by_topic["pause"]["contract_found"] is True
        assert by_topic["auto_payment"]["contract_found"] is True
        assert by_topic["cancellation"]["contract_found"] is True
        # 꺼진 주제는 미확인으로 남긴다
        assert by_topic["extension"]["contract_found"] is False

        flags = {f["pattern_id"]: f for f in d["unfavorable_conditions"]}
        assert {"expiry_forfeit", "no_transfer", "auto_pay_cancel_fee", "heavy_penalty"} <= set(
            flags
        )
        for flag in flags.values():
            assert flag["level"] == "check"
            assert flag["label"].startswith("불리할 수 있는 조건")
            # 단정하지 않는다는 불확실성 문구가 함께 붙는다
            assert "단정하지 않아요" in flag["uncertainty"]
            assert flag["basis"], "시행 중인 법령·표준약관 근거가 있어야 한다"
            for ref in flag["basis"]:
                assert ref["status"] == "in_force" and ref["in_force_at_as_of"] is True
                assert ref["verified"] is True
                assert ref["as_of"] == AS_OF
                assert ref["quote"].replace(" ", "")[:12] in ref["quote"].replace(" ", "")

        # 법령 근거 문장은 실제 원문과 같다 (인용 검증을 거친 인용)
        refund_basis = by_topic["refund"]["basis"]
        assert [b["article_id"] for b in refund_basis] == [
            "dispute_criteria_sports:art4-i2",
            "dispute_criteria_sports:art2",
            "yoga_pilates_terms:art9-p1",
            "door_to_door_act:art32-p1",
        ]
        assert all(b["verified"] for b in refund_basis)
        assert "단정하지 않" in d["disclaimer"]
        assert d["legal_sources"]


def test_basis_is_compared_at_as_of_and_out_of_force_articles_are_not_used():
    with client({"contract": {"clauses": UNFAVORABLE_CLAUSES}}) as (c, _store):
        early = _review(c, as_of="2020-01-01")
        for topic in early["topics"]:
            # 2020-01-01에는 분쟁해결기준·표준약관 모두 시행 전 → 근거로 쓰지 않음
            in_force = {b["source_id"] for b in topic["basis"]}
            assert "dispute_criteria_sports" not in in_force
            assert "yoga_pilates_terms" not in in_force
            for ref in topic["basis_not_in_force"]:
                assert ref["in_force_at_as_of"] is False
                assert ref["status"] in ("not_yet_effective", "expired", "repealed")
                assert ref["verified"] is False
        assert early["legal_sources"] == []
        for flag in early["unfavorable_conditions"]:
            assert all(b["in_force_at_as_of"] for b in flag["basis"])
            assert flag["basis_not_in_force"]


def test_installment_defense_is_a_precheck_with_facts_and_uncertainty():
    with client() as (c, _store):
        d = _review(c)
        ins = d["installment_defense"]
        assert ins["precheck"] == "possible_if_service_not_provided"
        assert ins["claimable"] is None  # 권리 성립은 단정하지 않는다
        assert "단정하지 않" in ins["assertion"]
        assert ins["facts"]["installment_price"] == 2_400_000
        assert ins["facts"]["remaining_count"] == 4
        assert ins["facts"]["threshold_card_won"] == 200_000
        ids = {b["article_id"] for b in ins["basis"]}
        assert {
            "installment_act:art16-p1",
            "installment_act:art16-p2",
            "installment_decree:art11",
        } <= ids
        assert all(b["verified"] for b in ins["basis"])
        assert any("카드사" in u for u in ins["uncertainty"])
        assert ins["needs_more_info"]


def test_installment_defense_threshold_and_fully_paid_cases():
    with client({"payment": {"amount": 150_000}}) as (c, _store):
        ins = _review(c)["installment_defense"]
        assert ins["precheck"] == "below_threshold"
        assert ins["claimable"] is None
        assert ins["facts"]["threshold_met"] is False

    with client(
        {"payment": {"installment": {"months": 2, "paid_count": 2, "next_billing_on": None}}}
    ) as (c, _store):
        ins = _review(c)["installment_defense"]
        assert ins["precheck"] == "no_remaining_installment"
        assert ins["claimable"] is False


def test_dispute_paths_reuse_existing_routes_after_case_exists():
    with client(grounded=True) as (c, _store):
        case = notice(c, CLOSURE)
        assert case["decision"] == "ACTION"
        d = _review(c)
        paths = d["dispute_paths"]
        assert paths["available"] is True
        route_names = {r["route"] for r in paths["routes"]}
        assert {"business", "card_company", "consumer_agency"} <= route_names


def test_unknown_pass_is_404_and_missing_topics_ask_for_more_info():
    with client({"contract": {"clauses": []}}) as (c, _store):
        assert c.get("/api/award/passes/nope/contract-review").status_code == 404
        d = _review(c)
        assert d["clause_count"] == 0
        assert "refund" in d["missing_topics"]
        assert any("환불" in m for m in d["needs_more_info"])
        assert all(not t["contract_found"] for t in d["topics"])

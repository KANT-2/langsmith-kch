"""C. 계약 기반 예방 관리 — 조항 추출·불리 표시·행동 마감일·기준일 법령·할부 항변·재계산."""

from __future__ import annotations

from datetime import date

import pytest

from app.v15 import contract_ops as cops
from tests._v15_helpers import CONTRACT_TEXT, client_for, upload_pdf
from tests.test_flow import user


@pytest.fixture
def ctx():
    with client_for([user("pass-a")]) as (c, store):
        yield c, store


def _make_pass_from_contract(client) -> str:
    intake = upload_pdf(client, CONTRACT_TEXT, "contract.pdf")
    r = client.post(f"/api/passes/intake/{intake['intake_id']}/confirm")
    assert r.status_code == 201, r.text
    return r.json()["pass_id"]


# ---------------------------------------------------------------- 순수 규칙


def test_clause_categories_and_unfavorable_flags():
    clauses = [
        {
            "clause_id": "c1",
            "title": "환불",
            "text": "중도 해지 시 환불은 불가하며 위약금은 총 이용료의 30%로 한다.",
        },
        {
            "clause_id": "c2",
            "title": "양도",
            "text": "회원은 양도할 수 없으며 양도 수수료 5만원이 든다.",
        },
        {
            "clause_id": "c3",
            "title": "자동결제",
            "text": "매월 자동결제되며 해지 시 위약금이 있다.",
        },
        {"clause_id": "c4", "title": "휴회", "text": "회원은 1개월까지 휴회할 수 있다."},
        {"clause_id": "c5", "title": "연장", "text": "사업자 사정으로 연장할 수 있다."},
        {"clause_id": "c6", "title": "기타", "text": "사업자는 회원의 손해에 책임을 지지 않는다."},
    ]
    out = {c["clause_id"]: c for c in cops.analyze_clauses(clauses)}
    assert set(out["c1"]["categories"]) == {"refund", "termination"}
    assert {"refund_not_allowed", "penalty_above_reference"} <= {
        f["kind"] for f in out["c1"]["flags"]
    }
    assert "high" in {f["severity"] for f in out["c1"]["flags"]}
    assert "transfer" in out["c2"]["categories"]
    assert {"transfer_not_allowed", "transfer_fee"} <= {f["kind"] for f in out["c2"]["flags"]}
    assert "auto_payment" in out["c3"]["categories"]
    assert "auto_payment_no_notice_window" in {f["kind"] for f in out["c3"]["flags"]}
    assert "pause" in out["c4"]["categories"] and not out["c4"]["unfavorable"]
    assert "extension" in out["c5"]["categories"]
    assert "liability_excluded" in {f["kind"] for f in out["c6"]["flags"]}
    grouped = cops.clauses_by_category(list(out.values()))
    assert [c["clause_id"] for c in grouped["refund"]] == ["c1"]


def test_action_deadlines_only_when_real_dates_exist():
    p = user(
        "pass-a",
        contract__expires_on="2026-12-31",
        contract__clauses=[
            {
                "clause_id": "c1",
                "title": "자동결제 해지",
                "text": "자동결제는 다음 청구일 7일 전까지 해지할 수 있다.",
            },
            {"clause_id": "c2", "title": "연장", "text": "만료 5일 전까지 연장을 신청한다."},
            {
                "clause_id": "c3",
                "title": "시작 전 취소",
                "text": "이용 개시일 3일 전까지 취소할 수 있다.",
            },
            {"clause_id": "c4", "title": "환불", "text": "환불은 14일 이내에 처리한다."},
        ],
    )
    analyzed = cops.analyze_clauses([c.model_dump() for c in p.contract.clauses])
    deadlines = cops.action_deadlines(p, analyzed, date(2026, 12, 1))
    by_kind = {(d["kind"], d.get("clause_id")): d for d in deadlines}

    # 다음 청구일(2026-12-25) 7일 전 → 2026-12-18
    auto = by_kind[("clause_deadline", "c1")]
    assert auto["date"] == "2026-12-18" and auto["computed"] is True
    assert "2026-12-25" in auto["basis"]
    # 만료일(2026-12-31) 5일 전 → 2026-12-26
    ext = by_kind[("clause_deadline", "c2")]
    assert ext["date"] == "2026-12-26" and ext["reference"] == "expires_on"
    # 이용 시작일은 계약에 없음 → 날짜를 지어내지 않는다
    start = by_kind[("clause_deadline", "c3")]
    assert start["date"] is None and start["computed"] is False
    assert "이용 시작일" in start["reason"]
    # "14일 이내"는 '전'이 아니라 마감일로 계산하지 않는다
    assert not any(d.get("clause_id") == "c4" for d in deadlines)
    # 계약 자체의 실제 날짜도 마감일로
    assert by_kind[("expires_on", None)]["date"] == "2026-12-31"


def test_action_deadlines_without_expiry_do_not_guess():
    p = user("pass-a", contract__expires_on=None, contract__clauses=[])
    deadlines = cops.action_deadlines(p, [], date(2026, 12, 1))
    exp = next(d for d in deadlines if d["kind"] == "expires_on")
    assert exp["date"] is None and exp["computed"] is False
    assert "유효기간" in exp["reason"]


def test_legal_basis_links_only_in_force_version_at_as_of():
    ok = cops.legal_basis(["refund", "termination"], as_of=date(2026, 12, 22))
    ids = {(link["source_id"], link["in_force"]) for link in ok["links"]}
    assert ("yoga_pilates_terms", True) in ids and ("dispute_criteria_sports", True) in ids
    ref = next(link for link in ok["links"] if link["source_id"] == "yoga_pilates_terms")
    assert ref["articles"] and ref["articles"][0]["article_id"] == "yoga_pilates_terms:art9-p1"
    assert ref["applied_as_of"] == "2026-12-22"

    # 할부거래법 시행일(2026-09-08) 이전 기준일 → 근거로 쓰지 않는다
    old = cops.installment_defense_check(
        method="card_installment",
        price=2_400_000,
        installment={"months": 6, "paid_count": 2},
        grounds=[2],
        as_of=date(2026, 1, 15),
    )
    inst = next(link for link in old["laws"] if link["source_id"] == "installment_act")
    assert inst["in_force"] is False and inst["articles"] == []
    assert "시행 중인 판본이 아니에요" in inst["note"]

    # 기초 자료가 없는 자동결제는 연결하지 않고 없다고 밝힌다
    none = cops.legal_basis(["auto_payment"], as_of=date(2026, 12, 22))
    assert none["links"] == [] and any("자동결제" in n for n in none["notes"])


def test_installment_defense_requires_all_requirements_and_grounds():
    kw = dict(
        method="card_installment",
        price=2_400_000,
        installment={"months": 6, "paid_count": 2, "next_billing_on": "2026-12-25"},
        as_of=date(2026, 12, 22),
    )
    # 사유가 없으면 확정하지 않는다
    unknown = cops.installment_defense_check(**kw)
    assert unknown["eligible"] == "needs_info"
    assert (
        next(r for r in unknown["requirements"] if r["id"] == "statutory_ground")["status"]
        == "unknown"
    )
    assert unknown["possible_amount"] == 1_600_000  # 240만 ÷ 6 × 남은 4회

    # 법정 사유(해지)가 기록되면 모든 요건 확인
    ok = cops.installment_defense_check(**kw, grounds=[2])
    assert ok["eligible"] == "confirmed"
    assert all(r["status"] == "met" for r in ok["requirements"])
    assert all(link["in_force"] for link in ok["laws"])

    # 카드 할부가 아니면 요건 불충족
    bank = cops.installment_defense_check(
        method="bank_transfer",
        price=2_400_000,
        installment=None,
        grounds=[2],
        as_of=date(2026, 12, 22),
    )
    assert bank["eligible"] == "not_eligible"

    # 20만 원 미만은 요건 불충족
    small = cops.installment_defense_check(
        method="card_installment",
        price=150_000,
        installment={"months": 3, "paid_count": 1},
        grounds=[2],
        as_of=date(2026, 12, 22),
    )
    assert small["eligible"] == "not_eligible"
    req = next(r for r in small["requirements"] if r["id"] == "min_amount")
    assert (
        req["status"] == "not_met" and "200,000" not in req["detail"] and "20만 원" in req["detail"]
    )


# ---------------------------------------------------------------- API


def test_pre_contract_review_is_separate_flow_and_saved(ctx):
    client, store = ctx
    r = client.post(
        "/api/prepay/contract-review",
        json={
            "text": (
                "계약서\n제8조 (환불) 중도 해지 시 환불 불가, 위약금은 30%로 한다.\n"
                "제9조 (양도) 양도는 사업자 동의를 받아야 하며 수수료 10%가 있다.\n"
                "제10조 (자동결제) 자동결제로 납부한다."
            ),
            "business_name": "A필라테스 연남점",
            "price": 1_200_000,
            "method": "card_installment",
            "months": 3,
            "as_of": "2026-12-22",
        },
    )
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["flow"] == "pre_contract" and out["review_id"]
    assert len(out["unfavorable_clauses"]) == 2  # 환불 조항, 양도 조항 (자동결제는 문구만)
    assert out["installment_defense"]["eligible"] == "needs_info"
    assert out["deadlines"] == []  # 등록 전에는 날짜 없어 계산 안 함
    # 저장된 검토 문서가 있다
    assert store.get_doc("contract_review", out["review_id"]) is not None

    assert client.post("/api/prepay/contract-review", json={}).status_code == 422


def test_registered_pass_plan_categories_deadlines_and_recompute(ctx):
    client, store = ctx
    pid = _make_pass_from_contract(client)
    r = client.get(f"/api/passes/{pid}/prevention-plan", params={"as_of": "2026-12-01"})
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["flow"] == "registered_pass"
    grouped = plan["clauses_by_category"]
    assert grouped["refund"] and grouped["transfer"] and grouped["auto_payment"]
    assert grouped["termination"]  # 자동결제 조항의 '해지'도 해지 카테고리
    # 자동결제 해지 7일 전 → 다음 청구일(2026-12-20) - 7 = 2026-12-13
    auto = next(d for d in plan["deadlines"] if d.get("clause_id") in grouped["auto_payment"])
    assert auto["date"] == "2026-12-13"
    # 만료일 자체 2026-12-31
    exp = next(d for d in plan["deadlines"] if d["kind"] == "expires_on")
    assert exp["date"] == "2026-12-31" and exp["days_left"] == 30
    # 양도 수수료 불리 표시
    assert any(f["kind"] == "transfer_fee" for c in plan["unfavorable_clauses"] for f in c["flags"])
    # 법령 연결(기준일 시행)
    assert any(link["source_id"] == "yoga_pilates_terms" for link in plan["legal_basis"]["links"])
    # 할부 항변: 사유 없음 → 확정 안 함
    assert plan["installment_defense"]["eligible"] == "needs_info"

    # 사유를 넘기면 확인
    r2 = client.get(
        f"/api/passes/{pid}/prevention-plan", params={"as_of": "2026-12-01", "grounds": [2]}
    )
    assert r2.json()["installment_defense"]["eligible"] == "confirmed"

    # 이용 기록이 부족한 지금은 위험을 지어내지 않는다
    assert plan["risks"][0]["kind"] == "no_estimate"


def test_recompute_detects_condition_change_and_prevents_duplicate_notifications(ctx):
    client, store = ctx
    pid = _make_pass_from_contract(client)
    # 실측 사용 기록 3일 이상 → 이 속도면 만료까지 남는 회차가 생김 (예측 가능)
    for used, on in [(6, "2026-11-01"), (8, "2026-11-22")]:
        pr = client.post(f"/api/passes/{pid}/usage", json={"used_sessions": used, "on": on})
        assert pr.status_code == 200, pr.text

    first = client.post(
        f"/api/passes/{pid}/prevention-plan/recompute", json={"as_of": "2026-12-01"}
    )
    assert first.status_code == 200, first.text
    one = first.json()
    assert one["changed"] is True
    assert one["risks"][0]["kind"] == "expiry_unused"
    titles = [n["title"] for n in one["notifications"]]
    assert any("못 쓸 수 있어요" in t for t in titles)

    # 같은 조건으로 다시 계산 → 바뀐 것 없음, 같은 알림 다시 만들지 않음
    again = client.post(
        f"/api/passes/{pid}/prevention-plan/recompute", json={"as_of": "2026-12-01"}
    ).json()
    assert again["changed"] is False and again["notifications"] == []

    # 조건 변경: 만료일을 바꾸면 다시 계산하고 바뀐 항목을 알린다
    cur = client.get(f"/api/passes/{pid}").json()
    patch = client.patch(
        f"/api/passes/{pid}",
        json={
            "contract": {"expires_on": "2027-01-15"},
            "expected_version": cur["contract"]["version"],
        },
    )
    assert patch.status_code == 200, patch.text
    changed = client.post(
        f"/api/passes/{pid}/prevention-plan/recompute", json={"as_of": "2026-12-01"}
    ).json()
    assert changed["changed"] is True and "expires_on" in changed["changed_fields"]
    assert changed["pace"]["expires_on"] == "2027-01-15"
    # 알림은 notification_id 로 중복 방지 (같은 까닭의 알림이 두 번 쌓이지 않는다)
    notes = [
        b
        for _id, _v, b in store.list_docs("notification")
        if b.get("meta", {}).get("source") == "prevention_plan"
    ]
    ids = [n["notification_id"] for n in notes]
    assert len(ids) == len(set(ids))

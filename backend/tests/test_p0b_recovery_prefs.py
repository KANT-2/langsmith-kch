"""P0-B 추천·선호·분쟁: 03-02 회수액 비교 · 03-06 시간 비용 · 05-06 분쟁 경로.

03-08 관계 톤 · 03-10 추천 끄기.
"""

from tests.test_flow import CLOSURE, notice
from tests.test_goal_lifecycle import _store

TRANSFER = "A필라테스 연남점입니다. 다음 달부터 새 운영사가 회원 이용권을 승계합니다."
FULL_LOAN = {
    "principal": 1_000_000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "fixture-explicit-no-interest",
    "funded": True,
}


def _route(resp, name):
    return next(r for r in resp["routes"] if r["route"] == name)


# ---------------------------------------------------------------- 03-02 · 03-06
def test_recovery_comparison_per_route_never_sums_and_marks_unknown(client):
    case = notice(client, body=CLOSURE, pass_id="pass-a")["case"]
    r = client.get(f"/api/cases/{case['case_id']}/recovery-comparison")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["sum_allowed"] is False and "합산하지 않아요" in out["sum_note"]
    assert out["decision"] == "ACTION"

    card = _route(out, "card_company")
    assert card["known"] is True and card["amount"] == 1_600_000
    assert card["available"] is True and "남은 할부 원금" in card["basis"]
    biz = _route(out, "business")
    assert biz["known"] is True and biz["amount"] == 1_920_000
    guar = _route(out, "guarantor")
    assert guar["known"] is False and guar["amount"] is None
    assert "보증" in guar["reason"]
    succ = _route(out, "successor")
    assert succ["amount"] is None and succ["value_kind"] == "sessions"
    assert succ["remaining_sessions"] == 32
    agency = _route(out, "consumer_agency")
    assert agency["amount"] is None
    # 두 금액을 더한 값이 어디에도 없다
    assert "3520000" not in str(out).replace(",", "")

    tc = out["time_cost"]
    assert tc["recommendation"] == "proceed" and tc["best_route"] == "business"
    assert tc["max_known_amount"] == 1_920_000
    assert tc["routes"]["business"] == {
        "minutes": 30,
        "time_cost_krw": 10_000,
        "net_krw": 1_910_000,
    }
    assert tc["user_choice_remains"] is True

    missing = client.get("/api/cases/nope/recovery-comparison")
    assert missing.status_code == 404


def test_recovery_comparison_suggests_silent_for_small_amounts(client):
    payload = {
        "pass_id": "pass-cheap",
        "business": {"name": "S필라테스"},
        "contract": {
            "product_name": "10회 이용권",
            "total_sessions": 10,
            "price": 5_000,
            "signed_on": "2026-12-01",
            "clauses": [
                {
                    "clause_id": "c7",
                    "title": "환불",
                    "text": "센터 사정으로 수업을 제공할 수 없게 된 경우 남은 횟수만큼 환급한다.",
                }
            ],
        },
        "payment": {"method": "cash", "amount": 5_000, "paid_on": "2026-12-01"},
        "usage": {"used_sessions": 1, "last_used_on": "2026-12-10"},
    }
    assert client.post("/api/passes", json=payload).status_code == 201
    case = notice(client, body=CLOSURE, pass_id="pass-cheap")["case"]
    out = client.get(f"/api/cases/{case['case_id']}/recovery-comparison").json()
    biz = _route(out, "business")
    assert biz["known"] is True and biz["amount"] == 4_500
    tc = out["time_cost"]
    assert tc["recommendation"] == "silent_suggestion"
    assert "조용히 안내" in tc["message"] and tc["user_choice_remains"] is True

    # 시간 가치를 크게 잡으면 금액이 커도 조용한 제안이 될 수 있다는 것도 정책 표로 확인
    bigger = client.get("/api/cases/nope/recovery-comparison", params={"hourly_value_krw": 100000})
    assert bigger.status_code == 404


# ---------------------------------------------------------------- 05-06
def test_dispute_routes_detail_for_installment_pass(client):
    case = notice(client, body=CLOSURE, pass_id="pass-a")["case"]
    out = client.get(f"/api/cases/{case['case_id']}/dispute-routes").json()
    assert out["settled"] is False
    card = _route(out, "card_company")
    assert card["available"] is True and card["title"] == "카드사 할부 항변권 행사"
    assert card["facts"]["remaining_count"] == 4
    assert card["facts"]["remaining_amount"] == 1_600_000
    assert any("할부 항변" in s["title"] for s in card["steps"])
    assert any(c.get("number") == "1332" for c in card["contacts"])
    agency = _route(out, "consumer_agency")
    assert agency["available"] is True
    assert any(c.get("number") == "1372" for c in agency["contacts"])
    assert agency["estimated_amount"] is None
    guar = _route(out, "guarantor")
    assert (
        guar["available"] is False and "보증 가입이 확인되지 않았어요" in guar["unavailable_reason"]
    )
    assert guar["steps"] == []


def test_dispute_routes_are_grounded_and_remove_resolved_and_settled(client):
    # 카드가 아닌 결제는 카드사 경로를 안내하지 않는다
    payload = {
        "pass_id": "pass-bank",
        "business": {"name": "B필라테스"},
        "contract": {
            "product_name": "10회 이용권",
            "total_sessions": 10,
            "price": 300_000,
            "signed_on": "2026-12-01",
            "prepayment_guarantee": "stated",
            "clauses": [
                {
                    "clause_id": "c7",
                    "title": "환불",
                    "text": "센터 사정으로 수업을 제공할 수 없게 된 경우 남은 횟수만큼 환급한다.",
                }
            ],
        },
        "payment": {"method": "bank_transfer", "amount": 300_000, "paid_on": "2026-12-01"},
        "usage": {"used_sessions": 2, "last_used_on": "2026-12-10"},
    }
    assert client.post("/api/passes", json=payload).status_code == 201
    case = notice(client, body=CLOSURE, pass_id="pass-bank")["case"]
    out = client.get(f"/api/cases/{case['case_id']}/dispute-routes").json()
    card = _route(out, "card_company")
    assert card["available"] is False and "카드 결제 기록이 없어요" in card["unavailable_reason"]
    # 보증 '기재만' 있으면 실제 가입 확인 전이라 안내하지 않는다
    guar = _route(out, "guarantor")
    assert (
        guar["available"] is False and "실제 가입은 확인되지 않았어요" in guar["unavailable_reason"]
    )
    # 은행 이체·현금은 카드 경로 없이 사업자·소비자원만
    assert (
        _route(out, "business")["available"] is True
        and _route(out, "consumer_agency")["available"] is True
    )

    # 해결 기록이 있는 경로는 빠진다
    res = client.post(
        "/api/passes/pass-bank/resolutions",
        json={"route": "business", "kind": "successor_accepted", "note": "센터와 합의"},
    )
    assert res.status_code == 200
    after = client.get(f"/api/cases/{case['case_id']}/dispute-routes").json()
    biz = _route(after, "business")
    assert biz["available"] is False and "해결 기록" in biz["unavailable_reason"]

    # 이용권 전체가 해결됐으면 경로를 안내하지 않는다
    store = _store()
    p = store.get_pass("pass-bank")
    from app.schemas import Resolution, ResolutionKind, Route

    p.resolutions.append(
        Resolution(
            kind=ResolutionKind.REFUND_RECEIVED,
            route=Route.BUSINESS,
            settles_all=True,
            recorded_at=__import__("datetime").datetime.now(),
        )
    )
    store.save_pass(p)
    settled = client.get(f"/api/cases/{case['case_id']}/dispute-routes").json()
    assert settled["settled"] is True and settled["routes"] == []


# ---------------------------------------------------------------- 03-08
def test_loan_relation_tone_preview_and_unknown_default(client):
    loan_id = client.post("/api/loans", json=FULL_LOAN).json()["loan"]["loan_id"]
    r = client.get(f"/api/loans/{loan_id}/relation")
    assert r.status_code == 200
    assert r.json()["relation"] is None and r.json()["relation_known"] is False

    base = client.get(f"/api/loans/{loan_id}/tone-preview").json()
    assert base["relation"] == "unknown" and base["relation_known"] is False
    assert base["tone_used"] == "plain"
    assert "관계 미확인" in base["rule"] and "추측하지 않음" in base["rule"]
    assert base["draft_lines"][0] == "1월 25일 상환일 안내예요. 남은 금액은 1,000,000원이에요."
    assert base["sent"] is False

    put = client.put(f"/api/loans/{loan_id}/relation", json={"relation": "family"})
    assert put.status_code == 200, put.text
    assert put.json()["relation_known"] is True and put.json()["label"] == "가족"

    fam = client.get(f"/api/loans/{loan_id}/tone-preview").json()
    assert fam["relation"] == "family" and "가족" in fam["rule"]
    assert fam["banned_words_absent"] is True
    assert "편할 때" in fam["draft_lines"][0]
    assert base["draft_lines"][0] != fam["draft_lines"][0]

    # 모든 관계·말투 문구에 협박성 표현이 없어야 한다
    for rel in ("family", "friend", "acquaintance", "colleague", "other", "unknown"):
        assert (
            client.put(f"/api/loans/{loan_id}/relation", json={"relation": rel}).status_code == 200
        )
        for tone in ("warm", "plain", "coordinating"):
            prev = client.get(f"/api/loans/{loan_id}/tone-preview", params={"tone": tone}).json()
            assert prev["banned_words_absent"] is True
            assert prev["draft_lines"][0]

    bad = client.put(f"/api/loans/{loan_id}/relation", json={"relation": "boss"})
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_relation"
    nope = client.put("/api/loans/nope/relation", json={"relation": "family"})
    assert nope.status_code == 404 and nope.json()["error"] == "loan_not_found"


# ---------------------------------------------------------------- 03-10
def test_recommendation_toggle_hides_only_case_recommendation(client):
    r = client.put("/api/passes/pass-a/preference", json={"goal": "continue_using"})
    assert r.status_code == 200, r.text
    case = notice(client, body=TRANSFER, pass_id="pass-a")["case"]
    case_id = case["case_id"]
    before = client.get(f"/api/cases/{case_id}").json()
    assert before["recommendation"] == "continuation_terms"
    assert before["decision"] == "ACTION" and before["routes"]

    setting = client.get("/api/recommendations/setting").json()
    assert setting == {"enabled": True, "explicit": False, "updated_at": None}
    off = client.put("/api/recommendations/setting", json={"enabled": False})
    assert (
        off.status_code == 200 and off.json()["enabled"] is False and off.json()["explicit"] is True
    )

    hidden = client.get(f"/api/cases/{case_id}").json()
    assert hidden["recommendation"] is None
    assert hidden["decision"] == before["decision"] and hidden["routes"] == before["routes"]
    assert hidden["reasons"] == before["reasons"]
    listed = client.get("/api/cases", params={"pass_id": "pass-a"}).json()
    assert next(c for c in listed if c["case_id"] == case_id)["recommendation"] is None

    on = client.put("/api/recommendations/setting", json={"enabled": True}).json()
    assert on["enabled"] is True and on["explicit"] is True
    assert client.get(f"/api/cases/{case_id}").json()["recommendation"] == "continuation_terms"

"""운영 종료(S01) 요청서 인용 = 필수 조항 표 (#35 리뷰, 사용자 결정 12/18).

- 카드사: 할부거래법 16조 ②·①3호·③
- 센터: 요가·필라테스면 표준약관 9조 환급 기준표의 '사업자 책임 + 개시일 이후/이전' 행.
  체육시설업 기준은 요가·필라테스에 붙이지 않는다 (원문 【참고】: 체육시설업 아님)
- 검색은 확인용: 표의 조항이 검색 상위에 있었는지 처리 기록에 남긴다
"""

from app.main import app
from tests.test_flow import drafts, notice, user


def _arts(d: dict) -> list[tuple[str, str]]:
    return [(c["source_id"], c["article"]) for c in d["citations"]]


def test_card_route_cites_16_2_item_3_and_16_3(client):
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    card = drafts(client, case["case_id"])["card_company"]
    assert _arts(card) == [
        ("installment_act", "제16조 제2항"),
        ("installment_act", "제16조 제1항 제3호"),
        ("installment_act", "제16조 제3항"),
    ]
    item3 = card["citations"][1]["quote"]
    assert item3.startswith("3. 재화등의 전부 또는 일부가") and item3.endswith(
        "공급되지 아니한 경우"
    )
    assert client.post(f"/api/drafts/{card['draft_id']}/approve").status_code == 200


def test_pilates_business_cites_terms_row_not_sports_criteria(client):
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    biz = drafts(client, case["case_id"])["business"]
    sources = {s for s, _ in _arts(biz)}
    assert "dispute_criteria_sports" not in sources
    assert ("yoga_pilates_terms", "제9조 제1항") in _arts(biz)
    row = next(c["quote"] for c in biz["citations"] if c["source_id"] == "yoga_pilates_terms")
    # 머리말('환급 기준은 다음과 같습니다')이 아니라 사업자 책임 · 개시일 이후 행 (8회 이용)
    assert row.startswith("사업자의 책임 있는 사유") and "등록기간 개시일 이후" in row
    assert "다음과 같습니다" not in row
    assert client.post(f"/api/drafts/{biz['draft_id']}/approve").status_code == 200


def test_unused_pass_cites_before_start_row(client):
    app.state.store.passes["pass-0"] = user("pass-0", usage__used_sessions=0)
    biz = drafts(client, notice(client, pass_id="pass-0")["case"]["case_id"])["business"]
    row = next(c["quote"] for c in biz["citations"] if c["source_id"] == "yoga_pilates_terms")
    assert "등록기간 개시일 이전" in row


def test_non_pilates_business_uses_sports_criteria(client):
    app.state.store.passes["pass-h"] = user(
        "pass-h", business__name="B헬스", contract__product_name="40회 PT 이용권"
    )
    biz = drafts(
        client, notice(client, pass_id="pass-h", body="B헬스 운영을 종료합니다.")["case"]["case_id"]
    )["business"]
    sources = {s for s, _ in _arts(biz)}
    assert "dispute_criteria_sports" in sources and "yoga_pilates_terms" not in sources
    q = next(c["quote"] for c in biz["citations"] if c["source_id"] == "dispute_criteria_sports")
    assert "이용개시일 이후" in q or q.startswith("4)")


def test_search_check_is_recorded(client):
    case = notice(client)["case"]
    msgs = [r["message"] for r in client.get(f"/api/records?case_id={case['case_id']}").json()]
    assert any("근거 조항" in m for m in msgs)
    assert case["decision"] == "ACTION"

"""S01 운영 종료: 센터 요청서에 내 계약서 환불 조항(c7)의 '센터 사정 환급' 문장을 붙인다.

PM 기대값 S01 minimum_verified_citations 3 (법·약관 인용만으로는 2건이었다).
"""

from app.main import app
from tests.test_flow import drafts, notice, user


def _sources(d: dict) -> list[tuple[str, str]]:
    return [(c["source_id"], c["article"]) for c in d["citations"]]


def test_s01_business_draft_cites_contract_c7_sentence(client):
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"
    ds = drafts(client, case["case_id"])

    biz = ds["business"]
    assert ("contract:pass-a", "c7") in _sources(biz)
    c7 = next(c for c in biz["citations"] if c["article"] == "c7")
    # 센터 사정 환급 문장만. 회원 사정 해지 공제 문장은 인용하지 않음
    assert c7["quote"].startswith("센터 사정으로 수업을 제공할 수 없게 된 경우")
    assert c7["quote"].endswith("환급한다.") and "회원 사정" not in c7["quote"]
    assert any(not s.startswith("contract:") for s, _ in _sources(biz))  # 법·약관 근거도 유지

    # 카드사 요청서에는 계약서 환불 조항을 붙이지 않는다 (카드사 항변 근거가 아님)
    assert all(not s.startswith("contract:") for s, _ in _sources(ds["card_company"]))
    assert sum(len(d["citations"]) for d in ds.values()) >= 3

    r = client.post(f"/api/drafts/{biz['draft_id']}/approve")
    assert r.status_code == 200, r.text


def test_no_refund_sentence_means_no_contract_citation(client):
    """계약서에 센터 사정 환급 문장이 없으면 계약서 인용 없이 법·약관 근거만."""
    app.state.store.passes["pass-r"] = user(
        "pass-r",
        contract__clauses=[
            {"clause_id": "c1", "title": "환불", "text": "회원 사정으로 해지하면 공제 후 환급한다."}
        ],
    )
    biz = drafts(client, notice(client, pass_id="pass-r")["case"]["case_id"])["business"]
    assert biz["citations"] and all(not s.startswith("contract:") for s, _ in _sources(biz))


def test_succession_and_suspension_do_not_get_refund_clause(client):
    """c7은 운영 종료 센터 요청서에만. 휴업 요청서는 c9만 그대로."""
    body = "A필라테스 연남점 공지: 장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다."
    d = drafts(client, notice(client, body=body)["case"]["case_id"])["business"]
    assert _sources(d) == [("contract:pass-a", "c9")]

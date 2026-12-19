"""근거 연결 통합: 공지 → 판단 → 근거 검색·인용 검증 → 요청서 → 승인 → 모의 발송함 → 처리 기록.

근거 검색은 실제 data/sources를 BM25로 (conftest EVIDENCE), 작성기는 규칙 문장 (키 없음).
"""

from app.approval import service
from app.graph import drafting
from app.graph.evidence import MISSING_EVIDENCE, EvidenceFinder, quote_of
from app.main import app
from tests.test_flow import drafts, notice, user


def _approve(client, draft_id: str):
    return client.post(f"/api/drafts/{draft_id}/approve")


def test_s01_closure_with_verified_citations_approves_without_409(client):
    app.state.allow_incomplete = False  # 배포 설정 그대로: 근거가 있어야 승인
    acc = notice(client)
    case = acc["case"]
    assert case["decision"] == "ACTION", case["reasons"]
    ds = drafts(client, case["case_id"])
    assert set(ds) == {"card_company", "business"}
    for d in ds.values():
        assert d["citations"], d["route"]
        assert d["missing_info"] == []
        assert all(c["citation_id"].startswith(d["route"] + "/") for c in d["citations"])
    sources = {c["source_id"] for c in ds["card_company"]["citations"]}
    assert sources == {"installment_act"}

    r = _approve(client, ds["business"]["draft_id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "mock_sent"
    again = _approve(client, ds["business"]["draft_id"])  # 두 번 눌러도 1건
    assert again.status_code == 200
    outbox = client.get("/api/outbox").json()
    assert [o["draft_id"] for o in outbox] == [ds["business"]["draft_id"]]

    kinds = [x["kind"] for x in client.get(f"/api/records?case_id={case['case_id']}").json()]
    for k in ("notice_received", "decided", "draft_ready", "approved", "mock_sent"):
        assert k in kinds, kinds
    assert kinds.count("mock_sent") == 1


def test_approval_rechecks_citation_against_source_text(client):
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["card_company"]
    stored = app.state.store.drafts[d["draft_id"]]
    stored.citations[0].quote = stored.citations[0].quote.replace("거절", "면제", 1)

    r = _approve(client, d["draft_id"])
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert any("quote_not_in_source" in i for i in r.json()["citation_issues"])
    assert client.get("/api/outbox").json() == []


def test_no_verified_evidence_is_hold_without_drafts(client, tmp_path):
    app.state.evidence = EvidenceFinder(tmp_path, embedder=None)  # 빈 코퍼스
    case = notice(client)["case"]
    assert case["decision"] == "HOLD"
    assert case["reasons"] == ["citation_not_verified"]
    assert case["draft_ids"] == [] and case["checklist"]
    assert client.get(f"/api/cases/{case['case_id']}/drafts").json() == []


def test_route_without_evidence_stays_unapprovable(client):
    """보증기관 청구 근거는 코퍼스에 아직 없다 → 그 요청서만 승인 불가, 나머지는 승인."""
    app.state.allow_incomplete = False
    app.state.store.passes["pass-g"] = user("pass-g", contract__prepayment_guarantee="verified")
    ds = drafts(client, notice(client, pass_id="pass-g")["case"]["case_id"])
    g = ds["guarantor"]
    assert g["citations"] == [] and MISSING_EVIDENCE in g["missing_info"]
    r = _approve(client, g["draft_id"])
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert _approve(client, ds["business"]["draft_id"]).status_code == 200


def test_ai_writer_missing_evidence_is_enforced_by_server(client):
    """작성기가 인용을 하나도 고르지 않으면 서버가 missing_info를 붙인다 (모델 출력을 믿지 않음)."""

    def no_citations(inp):
        out = drafting.rule_output(inp)
        for d in out.drafts:
            d.citation_ids, d.missing_info = [], []
        return drafting.write_requests(inp, generate=lambda _m: out, max_rewrites=0)

    app.state.writer = no_citations
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    assert d["citations"] == [] and MISSING_EVIDENCE in d["missing_info"]


def test_service_without_verifier_does_not_pass_citations(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    store = app.state.store
    try:
        service.approve(store, d["draft_id"], allow_incomplete=False, verifier=None)
    except service.DraftError as e:
        assert e.code == "incomplete" and e.extra["citation_issues"]
    else:
        raise AssertionError("대조 없이 승인됨")


def test_make_writer_uses_ai_only_with_key():
    assert drafting.make_writer("") is drafting.rule_writer
    assert drafting.make_writer("sk-test") is drafting.ai_writer


def test_quote_is_first_line_and_substring():
    text = "소비자는 거절할 수 있다.\n1. 할부계약이 불성립ㆍ무효인 경우"
    assert quote_of(text) == "소비자는 거절할 수 있다."
    long = "가" * 250 + "다. 나머지 문장"
    assert quote_of(long) == "가" * 250 + "다." and quote_of(long) in long


def test_citation_from_other_route_is_rejected(client):
    """리뷰 011 #33: 카드사 요청서 인용을 센터 약관 인용으로 바꾸면 승인 안 됨."""
    app.state.allow_incomplete = False
    ds = drafts(client, notice(client)["case"]["case_id"])
    store = app.state.store
    card = store.drafts[ds["card_company"]["draft_id"]]
    card.citations = [c.model_copy() for c in store.drafts[ds["business"]["draft_id"]].citations]
    r = _approve(client, card.draft_id)
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    issues = r.json()["citation_issues"]
    assert any("다른 요청 경로" in i for i in issues)
    assert any("필수 근거 없음: installment_act" in i for i in issues)
    assert client.get("/api/outbox").json() == []


def test_required_business_terms_cannot_be_dropped(client):
    """리뷰 011 #42: 센터 약관 인용을 빼고 계약서 인용만 남기면 승인 안 됨."""
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    stored = app.state.store.drafts[d["draft_id"]]
    stored.citations = [c for c in stored.citations if c.source_id.startswith("contract:")]
    r = _approve(client, d["draft_id"])
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert any("필수 근거 없음" in i for i in r.json()["citation_issues"])


def test_relabelled_citation_id_does_not_satisfy_required_clause(client):
    """다른 경로 인용의 ID 앞부분만 바꿔도 필수 조항 대조에서 걸린다."""
    app.state.allow_incomplete = False
    ds = drafts(client, notice(client)["case"]["case_id"])
    store = app.state.store
    card = store.drafts[ds["card_company"]["draft_id"]]
    card.citations = [
        c.model_copy(update={"citation_id": "card_company/" + c.citation_id.split("/", 1)[1]})
        for c in store.drafts[ds["business"]["draft_id"]].citations
    ]
    r = _approve(client, card.draft_id)
    assert r.status_code == 409
    assert any("필수 근거 없음" in i for i in r.json()["citation_issues"])

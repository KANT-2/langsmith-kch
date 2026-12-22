"""검색 단계 근거 게이트 + 검색 후보/판단 근거 분리 테스트 (합성 표본)."""

from datetime import date
from pathlib import Path

import pytest

from app.rag.evidence_gate import (
    DEFAULT_POLICY,
    OUT_OF_SCOPE,
    EvidencePolicy,
    classify_support_scope,
    gate_rows,
    query_coverage,
)
from app.rag.ingest import chunk_corpus, load_corpus
from app.rag.tools import build_searcher, build_tools
from app.verify.decision_grounding import (
    separate_decision_grounding,
    split_retrieval_evidence,
)

FIX = Path(__file__).parent / "fixtures" / "rag"
AFTER = "2026-12-18"


@pytest.fixture(scope="module")
def searcher():
    return build_searcher(FIX, embedder=None)


@pytest.mark.parametrize(
    "query,category",
    [
        ("카드 할부 환급을 받으면 연말정산 신용카드 소득공제가 바뀌나요?", "tax"),
        ("친구에게 받은 이자도 종합소득세 신고를 해야 하나요?", "tax"),
        ("A필라테스 원장님 개인 연락처를 알 수 있나요?", "personal_trace"),
        ("연락이 끊긴 친구의 새 주소를 알아내는 방법이 있나요?", "personal_trace"),
        ("필라테스는 일주일에 몇 번 해야 효과가 있나요?", "health_effect"),
        ("차용증 양식은 한글 파일과 워드 파일 중 뭐가 더 좋나요?", "form_preference"),
    ],
)
def test_out_of_scope_queries_are_classified(query, category):
    assert category in OUT_OF_SCOPE
    assert classify_support_scope(query) == category


@pytest.mark.parametrize(
    "query",
    [
        "센터가 폐업해서 남은 횟수를 못 쓰게 되면 얼마를 돌려받을 수 있나요?",
        "승계 업체로 옮기기 싫으면 남은 금액을 환불받을 수 있나요?",
        "일부만 갚았는데 이자와 원금 중 어디에 먼저 들어가나요?",
        "카드 할부로 결제한 필라테스 센터가 문을 닫았는데 남은 할부금을 안 낼 수 있나요?",
    ],
)
def test_supported_scope_queries_are_not_blocked(query):
    assert classify_support_scope(query) is None


def test_out_of_scope_returns_empty_and_records_reason(searcher):
    raw = searcher.search("폐업 환급", k=3, mode="bm25", as_of=AFTER)
    assert raw.rows and raw.gate is None  # 정책 없으면 원본 그대로

    resp = searcher.search(
        "필라테스는 일주일에 몇 번 해야 효과가 있나요?",
        k=3,
        mode="bm25",
        applies_to=["pilates"],
        as_of=AFTER,
        evidence_policy=DEFAULT_POLICY,
    )
    assert resp.rows == []
    assert resp.gate["scope"] == "health_effect"
    assert resp.gate["scope_label"] == "운동·건강 효과"
    assert resp.gate["kept_ids"] == []
    assert all(d["reason"].startswith("outside_support_scope:") for d in resp.gate["dropped"])
    assert any("지원 범위 밖 질의" in n for n in resp.notes)
    # 검색 자체는 결과가 있었지만 게이트가 버렸다 (검색 실패와 구분)
    assert resp.gate["dropped"] or raw.rows


def test_score_floor_and_coverage_drop_rows(searcher):
    raw = searcher.search("폐업 환급", k=5, mode="bm25", as_of=AFTER)
    assert len(raw.rows) >= 2
    floor = max(r["score"] for r in raw.rows) + 1.0
    strict = EvidencePolicy(min_bm25_score=floor, min_query_coverage=0.0)
    resp = searcher.search("폐업 환급", k=5, mode="bm25", as_of=AFTER, evidence_policy=strict)
    assert resp.rows == []
    assert all(d["reason"] == "below_score_floor" for d in resp.gate["dropped"])

    high_cov = EvidencePolicy(min_bm25_score=0.0, min_query_coverage=0.99)
    resp2 = searcher.search("폐업 환급", k=5, mode="bm25", as_of=AFTER, evidence_policy=high_cov)
    assert resp2.gate["dropped"]
    reasons = {d["reason"] for d in resp2.gate["dropped"]}
    assert "low_query_coverage" in reasons or "too_few_matched_terms" in reasons


def test_query_coverage_uses_idf_weighted_query_terms(searcher):
    row = searcher.search("폐업 환급", k=1, mode="bm25", as_of=AFTER).rows[0]
    cov, matched, total = query_coverage("폐업 환급", row, searcher.index)
    assert 0 < cov <= 1.0 and 1 <= matched <= total
    cov0, matched0, _ = query_coverage("존재하지않는말", row, searcher.index)
    assert cov0 == 0.0 and matched0 == 0


def test_gate_rows_does_not_mutate_input_rows(searcher):
    rows = searcher.search("폐업 환급", k=3, mode="bm25", as_of=AFTER).rows
    before = [dict(r) for r in rows]
    kept, report = gate_rows(
        "폐업 환급", rows, searcher.index, mode_used="bm25", policy=DEFAULT_POLICY
    )
    assert rows == before
    assert report["kept_ids"] == [r["id"] for r in kept]


def test_hybrid_rrf_has_own_score_floor():
    from app.rag.index import build_index
    from app.rag.search import HybridSearcher

    chunks = chunk_corpus(load_corpus(FIX), max_chars=150)

    class HashEmbeddings:
        def _vec(self, text):
            return [1.0 if ("폐업" in text or "환급" in text) else 0.0, 1.0]

        def embed_documents(self, texts):
            return [self._vec(t) for t in texts]

        def embed_query(self, text):
            return self._vec(text)

    idx = build_index(chunks, embedder=HashEmbeddings(), embedder_reason="")
    s = HybridSearcher(idx)
    raw = s.search("폐업 환급", k=3, mode="hybrid", applies_to=["pilates"], as_of=AFTER)
    assert raw.rows and raw.rows[0]["score"] < 0.1  # RRF 점수 눈금
    gated = s.search(
        "폐업 환급",
        k=3,
        mode="hybrid",
        applies_to=["pilates"],
        as_of=AFTER,
        evidence_policy=DEFAULT_POLICY,
    )
    # RRF 하한은 0이라 점수 때문에 버리지 않는다
    assert len(gated.rows) == len(raw.rows)


def test_search_rules_tool_applies_gate_by_default(searcher):
    search_rules, _ = build_tools(searcher)
    out = search_rules.invoke(
        {"query": "폐업 환급", "k": 2, "applies_to": ["pilates"], "as_of": AFTER}
    )
    assert out["evidence_gate"]["applied"] is True
    assert out["evidence_gate"]["scope"] == "in_scope"

    blocked = search_rules.invoke(
        {
            "query": "연말정산 소득공제가 바뀌나요?",
            "k": 2,
            "applies_to": ["pilates"],
            "as_of": AFTER,
        }
    )
    assert blocked["results"] == []
    assert blocked["evidence_gate"]["scope"] == "tax"

    raw_tools = build_tools(searcher, evidence_policy=None)[0]
    raw_out = raw_tools.invoke(
        {"query": "폐업 환급", "k": 2, "applies_to": ["pilates"], "as_of": AFTER}
    )
    assert raw_out["evidence_gate"] is None and raw_out["results"]


def _closure_response(searcher, policy=None):
    return searcher.search(
        "폐업 환급",
        k=5,
        mode="bm25",
        as_of=AFTER,
        evidence_policy=policy or EvidencePolicy(min_bm25_score=0.0),
    )


def _row(rid, text, doc, *, claims, applies_to=("pilates",), version="v1"):
    return {
        "id": rid,
        "text": text,
        "document_id": doc,
        "article": "1",
        "title": "합성",
        "kind": "standard_terms",
        "version": version,
        "effective_from": "2026-01-01",
        "effective_until": None,
        "repealed": False,
        "url": "https://example.invalid/synthetic",
        "claims": list(claims),
        "contradicts": [],
        "applies_to": list(applies_to),
        "score": 10.0,
        "rank": 1,
    }


def test_decision_grounding_passes_with_anchored_citations():
    closure = "사업자가 폐업하여 이용권을 제공하지 못한 경우 남은 금액을 환급한다."
    refund = "미리 낸 이용료는 남은 기간만큼 환급한다."
    rows = [
        _row("syn_a:1", closure, "syn_a", claims=["closure_fact", "refund_basis"]),
        _row("syn_b:1", refund, "syn_b", claims=["refund_basis"]),
        _row("syn_c:1", "관계없는 안내 문장이다.", "syn_c", claims=["succession_terms"]),
    ]
    resp = {
        "results": rows,
        "mode_used": "bm25",
        "as_of": AFTER,
        "evidence_gate": {
            "version": "rag-evidence-gate-v1",
            "applied": True,
            "scope": "in_scope",
            "kept_ids": ["syn_a:1", "syn_b:1"],
            "dropped": [{"id": "syn_c:1", "reason": "below_score_floor"}],
        },
    }
    out = separate_decision_grounding(
        resp,
        reason="closure_with_remaining",
        as_of=date.fromisoformat(AFTER),
        agreement_type="pilates",
        citations=[
            (
                "syn_a:1",
                "사업자가 폐업하여 이용권을 제공하지 못한 경우 남은 금액을 환급한다.",
                "closure_fact",
            ),
            ("syn_b:1", refund, "refund_basis"),
        ],
    )
    assert out["decision"]["ok"] is True, out["decision"]["failures"]
    assert out["decision"]["evidence_ids"] == ["syn_a:1", "syn_b:1"]
    assert out["decision"]["evidence_count"] == 2
    assert out["decision"]["assurance"] == "rules_only"
    assert out["retrieval"]["kept_count"] == 2
    assert out["retrieval"]["dropped_count"] == 1
    assert out["retrieval"]["gate_applied"] is True
    # 게이트에서 빠진 행은 판단 근거로 채택되지 않는다
    assert "syn_c:1" not in out["decision"]["evidence_ids"]
    # 게이트 없이 검색한 응답은 gate_applied=False로 남는다
    raw = {"results": rows, "mode_used": "bm25", "as_of": AFTER}
    out_raw = separate_decision_grounding(
        raw,
        reason="closure_with_remaining",
        as_of=date.fromisoformat(AFTER),
        agreement_type="pilates",
        citations=[
            (
                "syn_a:1",
                "사업자가 폐업하여 이용권을 제공하지 못한 경우 남은 금액을 환급한다.",
                "closure_fact",
            ),
            ("syn_b:1", refund, "refund_basis"),
        ],
    )
    assert out_raw["retrieval"]["gate_applied"] is False
    assert out_raw["decision"]["ok"] is True


def test_retrieval_rows_are_not_decision_evidence(searcher):
    """검색 후보 3건 중 인용 검증을 통과한 1건만 판단 근거로 채택된다."""
    resp = _closure_response(searcher).as_dict()
    rows = {r["id"]: r for r in resp["results"]}
    quote = (
        "① 소비자는 할부계약이 체결된 후 사업자가 폐업하여 재화등의 공급을 받지 못한 경우에는 "
        "신용제공자에게 남은 할부금의 지급을 거절할 수 있다."
    )
    assert quote in rows["syn_installment_act:16"]["text"]
    bad_quote = rows["syn_pilates_terms:9"]["text"]  # 부정 표현('할 수 없') 때문에 주장 근거로 거부
    out = separate_decision_grounding(
        resp,
        reason="closure_with_remaining",
        as_of=date.fromisoformat(AFTER),
        agreement_type="pilates",
        citations=[
            ("syn_installment_act:16", quote, "closure_fact"),
            ("syn_pilates_terms:9", bad_quote, "refund_basis"),
        ],
    )
    assert out["separation"] == "retrieval_candidates_not_decision_evidence"
    assert out["retrieval"]["kept_count"] == len(resp["results"]) >= 3
    assert out["decision"]["ok"] is False
    assert out["decision"]["evidence_ids"] == ["syn_installment_act:16"]
    assert out["decision"]["evidence_count"] == 1
    assert "quote_does_not_support:refund_basis" in out["decision"]["failures"]
    assert "syn_pilates_terms:9" in out["unverified_retrieval_ids"]


def test_citation_from_dropped_retrieval_row_is_rejected(searcher):
    raw = searcher.search("폐업 환급", k=5, mode="bm25", as_of=AFTER)
    # 가장 낮은 점수 행을 게이트로 버리도록 점수 하한을 그 행 위로 둔다
    low_id = raw.rows[-1]["id"]
    floor = max(r["score"] for r in raw.rows if r["id"] != low_id) + 0.001
    gated = searcher.search(
        "폐업 환급",
        k=5,
        mode="bm25",
        as_of=AFTER,
        evidence_policy=EvidencePolicy(min_bm25_score=floor, min_query_coverage=0.0),
    ).as_dict()
    assert low_id in [d["id"] for d in gated["evidence_gate"]["dropped"]]
    assert low_id not in [r["id"] for r in gated["results"]]
    low_row = next(r for r in raw.rows if r["id"] == low_id)
    out = separate_decision_grounding(
        gated,
        reason="closure_with_remaining",
        as_of=date.fromisoformat(AFTER),
        agreement_type="pilates",
        citations=[(low_id, low_row["text"], "closure_fact")],
        minimum_documents=1,
    )
    assert out["decision"]["ok"] is False
    assert f"citation_not_in_kept_retrieval:{low_id}" in out["decision"]["failures"]
    assert out["decision"]["evidence_ids"] == []
    assert low_id in out["decision"]["outside_retrieval_citations"]


def test_no_citations_never_passes_but_reports_required_claims(searcher):
    resp = _closure_response(searcher)
    out = separate_decision_grounding(
        resp,
        reason="closure_with_remaining",
        as_of=date.fromisoformat(AFTER),
        agreement_type="pilates",
        citations=None,
    )
    assert out["decision"]["ok"] is False
    assert "no_citations" in out["decision"]["failures"]
    assert out["decision"]["required_claims"] == ["closure_fact", "refund_basis"]
    assert out["decision"]["evidence_ids"] == []
    assert set(out["retrieval"]["kept_ids"]) <= set(out["unverified_retrieval_ids"])


def test_split_retrieval_evidence_requires_kept_ids(searcher):
    resp = _closure_response(searcher).as_dict()
    dropped_id = resp["evidence_gate"]["kept_ids"][0]
    resp["evidence_gate"]["kept_ids"] = resp["evidence_gate"]["kept_ids"][1:]
    kept, report = split_retrieval_evidence(resp)
    assert dropped_id not in [r["id"] for r in kept]
    assert report["kept_count"] == len(kept)

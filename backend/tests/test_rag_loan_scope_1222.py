"""차용 질문이 할부·이용권 문서로 새지 않게 (search_rules 범위 짐작 + 과거형·연체 질의 확장)."""

from app.rag.query_expand import expand_query, guess_applies_to
from app.rag.tools import build_searcher


def test_guess_applies_to():
    assert guess_applies_to("친구한테 빌려준 돈을 안 갚아요") == ["loan"]
    assert guess_applies_to("센터가 폐업하면 남은 할부금 안 내도 되나요") == ["pass"]
    assert guess_applies_to("카드 할부 이자") is None  # 두 쪽 말이 섞이면 제한하지 않는다
    assert guess_applies_to("안녕하세요") is None


def test_past_tense_and_nonpayment_expand():
    assert "이행지체" in expand_query("빌려준 돈 갚기로 한 날 지났어요")
    assert "지연손해금" in expand_query("돈을 안 갚아요")
    assert expand_query("요가 수업 시간") == "요가 수업 시간"


def test_search_rules_tool_scopes_loan_questions():
    seen = {}

    class Spy:
        def search(self, query, k=3, **kw):
            seen.update(kw)
            return build_searcher(embedder=None).search(query, k, **kw)

    from app.agents.tools import build_tools
    from tests.test_deep_agents_main import _store

    tools = {t.name: t for t in build_tools(_store(), "pass-a", searcher=Spy())}
    res = tools["search_rules"].invoke({"query": "친구한테 빌려준 돈을 안 갚아요"})
    assert seen["applies_to"] == ["loan"]
    ids = [r["id"] for r in res["results"]]
    assert ids and all(i.startswith(("civil_code", "interest_limit")) for i in ids)
    assert any(i.startswith(("civil_code:art387", "civil_code:art397")) for i in ids)
    tools["search_rules"].invoke({"query": "환불", "applies_to": ["loan"]})
    assert seen["applies_to"] == ["loan"]  # 명시한 범위가 짐작보다 우선


def test_refund_wording_expands_to_termination_terms():
    assert "환급" in expand_query("필라테스 그만두면 남은 돈 환불 얼마나 돼요")
    assert "환급" in expand_query("남은 횟수 돌려받으면 얼마예요")


def test_hybrid_weights_bm25_and_gate_reads_expanded_query():
    from app.rag.search import HYBRID_BM25_WEIGHT, rrf

    assert HYBRID_BM25_WEIGHT == 2.0
    fused = dict(rrf([["a", "b"], ["b", "a"]], weights=(2.0, 1.0)))
    assert fused["a"] > fused["b"]  # BM25 1위가 이긴다
    # 확장으로 찾은 조항(이행지체)을 게이트가 원문 일상어 기준으로 버리지 않는다
    s = build_searcher(embedder=None)
    from app.rag.evidence_gate import DEFAULT_POLICY

    r = s.search(
        "갚기로 한 날이 지나면 그때부터 바로 늦은 건가요?",
        3,
        applies_to=["loan"],
        evidence_policy=DEFAULT_POLICY,
    )
    assert any(x["id"].startswith("civil_code:art387") for x in r.rows)

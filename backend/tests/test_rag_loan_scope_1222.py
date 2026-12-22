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

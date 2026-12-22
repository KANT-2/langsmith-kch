"""질의 확장(BM25 전용) — 여름님 독립 검수 5항(차용 검색 실패 7건 중 dev 4건) 회귀 고정."""

from pathlib import Path

from app.rag.query_expand import expand_query
from app.rag.tools import build_searcher

ROOT = Path(__file__).resolve().parents[2]


def test_expand_only_triggers_dev_loan_phrasings():
    assert "소비대차" in expand_query("친구에게 돈을 빌려준 것도 법적으로 계약인가요?")
    assert "이행기" in expand_query("갚기로 한 날이 지나면 그때부터 바로 늦은 건가요?")
    assert "지연손해금" in expand_query("돈을 늦게 갚으면 지연이자는 얼마로 계산하나요?")
    assert "소멸시효" in expand_query("빌려준 돈은 몇 년이 지나면 받을 권리가 없어지나요?")
    # 규칙에 맞지 않는 질문은 원문 그대로
    for untouched in (
        "필라테스는 일주일에 몇 번 해야 효과가 있나요?",
        "카드 할부로 결제한 필라테스 센터가 문을 닫았는데 남은 할부금을 안 낼 수 있나요?",
        "이자 얘기를 안 하고 빌려준 돈에도 이자를 받을 수 있나요?",
    ):
        assert expand_query(untouched) == untouched


def _search(question, *, as_of="2027-01-22"):
    searcher = build_searcher(ROOT / "data" / "sources")
    resp = searcher.search(question, k=3, mode="bm25", applies_to=["loan"], as_of=as_of)
    return [r["id"] for r in resp.rows]


def test_dev_miss_queries_now_hit_gold_article_at_top3():
    cases = {
        "친구에게 돈을 빌려준 것도 법적으로 계약인가요?": "civil_code:art598",
        "갚기로 한 날이 지나면 그때부터 바로 늦은 건가요?": "civil_code:art387-p1",
        "돈을 늦게 갚으면 지연이자는 얼마로 계산하나요?": "civil_code:art397",
        "빌려준 돈은 몇 년이 지나면 받을 권리가 없어지나요?": "civil_code:art162-p1",
    }
    for question, gold in cases.items():
        ids = _search(question)
        assert any(i == gold or i.startswith(gold) for i in ids), (question, ids)

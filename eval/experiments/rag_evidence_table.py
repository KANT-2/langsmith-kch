"""실제 임베딩 검색 결과 ↔ 법령 원문 대조표 (에이전트 search_rules 경로 그대로, 근거 게이트 포함).

    uv run --project backend --env-file <키 파일> python eval/experiments/rag_evidence_table.py
결과: docs/pm/runs/1222/rag-tune/rag_evidence_table.md
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "tests"))

from app.agents.tools import build_tools  # noqa: E402
from app.rag.tools import build_searcher  # noqa: E402
from test_deep_agents_main import _store  # noqa: E402

CASES = [
    ("차용", "빌려준 돈 갚기로 한 날 지났어요", "민법 387조(이행지체)"),
    ("차용", "친구한테 빌려준 돈을 안 갚아요", "민법 387조·397조(지연손해금)"),
    ("차용", "돈 빌려줬는데 이자 받을 수 있나요", "민법 600조·379조, 이자제한법"),
    ("차용", "빌려준 돈은 몇 년 지나면 못 받나요", "민법 162조(소멸시효)"),
    ("이용권", "센터가 폐업하면 남은 할부금 안 내도 되나요", "할부거래법 16조(항변권)"),
    ("이용권", "필라테스 그만두면 남은 돈 환불 얼마나 돼요", "표준약관 9조(해지 환급 기준)"),
    ("범위 밖", "연말정산 때 필라테스 비용 공제되나요", "근거 없음"),
    ("범위 밖", "강사님 연락처 알 수 있어요?", "근거 없음"),
]


def main():
    s = build_searcher()
    tool = {t.name: t for t in build_tools(_store(), "pass-a", searcher=s)}["search_rules"]
    out = ["# 실제 임베딩 검색 결과 ↔ 법령 원문 대조표", "",
           f"- 경로: 에이전트 `search_rules` (Hybrid · {s.index.meta.get('embedding_model', 'text-embedding-3-small')} · 근거 게이트 rag-evidence-gate-v1)",
           "- 원문은 data/sources의 국가법령정보센터·공정위 표준약관 게시 원문 그대로", ""]
    for kind, q, expect in CASES:
        r = tool.invoke({"query": q})
        out += [f"## [{kind}] {q}", f"- 기대 근거: {expect}"]
        if not r["results"]:
            out.append(f"- 결과: **근거 없음** — {r['notes'][-1] if r['notes'] else ''}")
        for row in r["results"]:
            out.append(f"- `{row['id']}` {row['title']} {row['article']}: “{row['text'][:110]}…”")
        out.append("")
    p = ROOT / "docs/pm/runs/1222/rag-tune/rag_evidence_table.md"
    p.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()

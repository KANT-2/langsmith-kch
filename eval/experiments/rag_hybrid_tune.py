"""하이브리드 검색 조정 실험 — 고르는 것은 **dev 분할만**, holdout은 고른 뒤 한 번 보고만 한다.

    uv run --project backend --env-file <키 파일> python eval/experiments/rag_hybrid_tune.py

비교하는 것 (임베딩 모델 small·large 각각):
- base: 지금 제품 그대로 (BM25 질의만 확장, RRF k=60, 가중치 1:1)
- dense_expand: Dense 질의에도 같은 법령 용어 확장을 붙임
- w_bm25=x: RRF에서 BM25 순위 가중치 x (Dense 1)
- 게이트 on/off: 동결 정책(eval/configs/rag_evidence_policy_v1.json)으로 근거 없는 행을 뺌

지표: Hit@1·Hit@3·Hit@5·MRR@3 (정답 조항이 코퍼스에 있는 답변형 문항), 무근거 오반환
(정답이 없는 문항에서 결과를 1건 이상 돌려준 비율), split별.
결과: docs/pm/runs/1222/rag-tune/rag_hybrid_tune.json · .md
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "backend"))
import hit_at_3 as H  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.rag.evidence_gate import DEFAULT_POLICY, gate_rows  # noqa: E402
from app.rag.index import MeteredEmbeddings  # noqa: E402
from app.rag.query_expand import expand_query  # noqa: E402
from app.rag.search import RRF_K, parse_as_of, to_row  # noqa: E402
from app.rag.tools import build_searcher  # noqa: E402

OUT = ROOT / "docs/pm/runs/1222/rag-tune"
K = 5


def ranked(s, q, *, dense_expand: bool, w_bm25: float, use_dense: bool):
    f = q["filters"]
    allowed = s.candidates(
        as_of=parse_as_of(f.get("as_of")), kinds=f.get("kinds"), applies_to=f.get("applies_to")
    )
    pool = max(s.candidate_pool, K * 4)
    bm = s.index.bm25.scores(expand_query(q["question"]), allowed)[:pool]
    if not use_dense:
        return bm, "bm25"
    dq = expand_query(q["question"]) if dense_expand else q["question"]
    dn = s._dense(dq, allowed, pool)
    scores: dict[str, float] = {}
    for w, lst in ((w_bm25, bm), (1.0, dn)):
        for r, (cid, _) in enumerate(lst, start=1):
            scores[cid] = scores.get(cid, 0.0) + w / (RRF_K + r)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0])), "hybrid"


def run(s, qs, corpus, *, gate: bool, **kw):
    per = []
    for q in qs:
        rk, used = ranked(s, q, **kw)
        rows = [to_row(s.index.chunks[c], sc, i) for i, (c, sc) in enumerate(rk[:K], start=1)]
        if gate:
            gq = expand_query(q["question"]) if gate == "expanded" else q["question"]
            rows, _ = gate_rows(gq, rows, s.index, mode_used=used, policy=DEFAULT_POLICY)
        ids = [r["id"] for r in rows]
        present = (
            H.gold_in_corpus(q["gold"], corpus, q["filters"].get("as_of")) if q["answerable"] else []
        )
        per.append(
            {
                "id": q["id"],
                "split": q["split"],
                "answerable": q["answerable"],
                "present": bool(present),
                "rank": H.first_hit_rank(ids, present) if present else None,
                "n": len(ids),
                "top3": ids[:3],
            }
        )
    return per


def summary(per, split):
    p = [x for x in per if split == "all" or x["split"] == split]
    sc = [x for x in p if x["answerable"] and x["present"]]
    noev = [x for x in p if not x["answerable"]]

    def hit(k):
        return round(sum(1 for x in sc if x["rank"] and x["rank"] <= k) / len(sc), 4) if sc else None

    mrr = round(sum(1 / x["rank"] for x in sc if x["rank"] and x["rank"] <= 3) / len(sc), 4)
    return {
        "n_scored": len(sc),
        "hit@1": hit(1),
        "hit@3": hit(3),
        "hit@5": hit(5),
        "mrr@3": mrr,
        "n_noev": len(noev),
        "noev_wrong_return": round(sum(1 for x in noev if x["n"]) / len(noev), 4) if noev else None,
        "answerable_emptied": sum(1 for x in sc if x["n"] == 0),
        "misses": [x["id"] for x in sc if not (x["rank"] and x["rank"] <= 3)],
    }


def main():
    data = H.load_questions()
    qs = data["questions"]
    corpus = H.load_corpus()
    st = get_settings()
    from langchain_openai import OpenAIEmbeddings

    variants = [("base", dict(dense_expand=False, w_bm25=1.0))]
    variants += [("dense_expand", dict(dense_expand=True, w_bm25=1.0))]
    variants += [(f"w_bm25={w}", dict(dense_expand=False, w_bm25=w)) for w in (1.5, 2.0)]
    variants += [(f"dense_expand+w_bm25={w}", dict(dense_expand=True, w_bm25=w)) for w in (1.5, 2.0)]

    results, cost = {}, 0.0
    s0 = build_searcher(embedder=None)
    for gate in (False, "raw", "expanded"):
        per = run(s0, qs, corpus, gate=gate, dense_expand=False, w_bm25=1.0, use_dense=False)
        results[f"bm25|gate={gate}"] = {sp: summary(per, sp) for sp in ("dev", "holdout", "all")}
    for model in ("text-embedding-3-small", "text-embedding-3-large"):
        emb = MeteredEmbeddings(OpenAIEmbeddings(model=model, api_key=st.openai_api_key), model)
        s = build_searcher(embedder=emb)
        cache: dict[str, list[float]] = {}
        inner = emb.embed_query

        def cached(t, inner=inner, cache=cache):
            if t not in cache:
                cache[t] = inner(t)
            return cache[t]

        emb.embed_query = cached
        for name, kw in variants:
            for gate in (False, "raw", "expanded"):
                per = run(s, qs, corpus, gate=gate, use_dense=True, **kw)
                key = f"{model.split('-')[-1]}|{name}|gate={gate}"
                results[key] = {sp: summary(per, sp) for sp in ("dev", "holdout", "all")}
        cost += emb.usage.est_cost_usd
    OUT.mkdir(parents=True, exist_ok=True)
    out = {"run_on": date.today().isoformat(), "k": K, "embedding_cost_usd": round(cost, 5),
           "tuning_split": "dev", "results": results}
    (OUT / "rag_hybrid_tune.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["| 설정 | dev Hit@3 | dev Hit@5 | dev MRR@3 | dev 무근거 오반환 | holdout Hit@3 | holdout Hit@5 | holdout 무근거 오반환 | 답변형 비워짐(all) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for k, v in results.items():
        d, h, a = v["dev"], v["holdout"], v["all"]
        lines.append(f"| {k} | {d['hit@3']} | {d['hit@5']} | {d['mrr@3']} | {d['noev_wrong_return']} | {h['hit@3']} | {h['hit@5']} | {h['noev_wrong_return']} | {a['answerable_emptied']} |")
    (OUT / "rag_hybrid_tune.md").write_text("\n".join(lines) + f"\n\n임베딩 비용 ${cost:.5f}\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\n임베딩 비용 ${cost:.5f}")


if __name__ == "__main__":
    main()

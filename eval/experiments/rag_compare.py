"""RAG 검색 방식 비교: BM25 / Dense Small / Dense Large / Hybrid Small / Hybrid Large.

같은 코퍼스(data/sources) · 같은 질문(retrieval_questions.json) · 같은 필터 · 같은 정답 매칭
(hit_at_3.py의 matches/gold_in_corpus 재사용)으로 돌린다.

지표: Hit@1·Hit@3·Hit@5, MRR@5, 질의 지연(p50·p95 ms), 근거 출처 일치율(상위 3건 중 정답 문서가
하나라도 있는 비율), 근거 없는 질문 오반환율, 임베딩 토큰·추정 비용(USD, index.PRICE_PER_M 단가).

    # 저장소 루트에서 — BM25만 (키 불필요, 비용 0)
    uv run --project backend python eval/experiments/rag_compare.py --configs bm25
    # Dense·Hybrid는 OPENAI_API_KEY가 필요하고 유료 임베딩 호출이 생긴다 → 명시 승인 플래그
    uv run --project backend python eval/experiments/rag_compare.py --i-approve-paid-calls

- 키가 없거나 승인 플래그가 없으면 Dense·Hybrid 설정은 '미측정'과 사유를 적는다(숫자 추정 금지)
- Dense 요청이 BM25로 바뀌어 실행되면(ModeFallback) 그 설정 전체를 '미측정'으로 둔다
- 결과: eval/results/<date>/rag_compare_<tag>.json · .md (git SHA·시각·모델 기록)
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hit_at_3 as H  # noqa: E402

CONFIGS = {
    "bm25": {"mode": "bm25", "model": None},
    "dense_small": {"mode": "dense", "model": "text-embedding-3-small"},
    "dense_large": {"mode": "dense", "model": "text-embedding-3-large"},
    "hybrid_small": {"mode": "hybrid", "model": "text-embedding-3-small"},
    "hybrid_large": {"mode": "hybrid", "model": "text-embedding-3-large"},
}
KMAX = 5


def _sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=H.ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def build(model: str | None):
    """(search_fn, usage or None, note) — model None이면 BM25 전용 색인."""
    sys.path.insert(0, str(H.ROOT / "backend"))
    from app.rag.tools import build_searcher

    if model is None:
        s = build_searcher(H.CORPUS, embedder=None)
        return s.search, None, "bm25 index"
    from app.config import get_settings
    from app.rag.index import MeteredEmbeddings
    from langchain_openai import OpenAIEmbeddings

    settings = get_settings()
    emb = MeteredEmbeddings(OpenAIEmbeddings(model=model, api_key=settings.openai_api_key), model)
    s = build_searcher(H.CORPUS, embedder=emb)
    return s.search, emb.usage, f"{model} index"


def citation_match(row_ids: list[str], gold: list[str]) -> bool:
    docs = {g.split(":", 1)[0] for g in gold}
    return any(r.split(":", 1)[0] in docs for r in row_ids[:3])


def run_config(name: str, cfg: dict, questions: list[dict], corpus: dict) -> dict:
    try:
        fn, usage, note = build(cfg["model"])
    except Exception as e:  # noqa: BLE001
        return {"status": "not_measured", "reason": f"색인 실패 {type(e).__name__}: {e}"}
    index_tokens = usage.tokens if usage else 0
    lat, per_q = [], []
    for q in questions:
        t0 = time.perf_counter()
        try:
            rows = H.call_search(fn, q, cfg["mode"], KMAX)
        except Exception as e:  # noqa: BLE001 — 폴백·실패 → 설정 전체 미측정
            return {"status": "not_measured", "reason": f"{type(e).__name__}: {e}"}
        lat.append((time.perf_counter() - t0) * 1000)
        ids = [r["id"] for r in rows]
        as_of = q["filters"].get("as_of")
        present = H.gold_in_corpus(q["gold"], corpus, as_of) if q["answerable"] else []
        per_q.append({"id": q["id"], "answerable": q["answerable"], "present": present,
                      "rank": H.first_hit_rank(ids, present) if present else None,
                      "cite": citation_match(ids, present) if present else None, "retrieved": ids})
    scored = [p for p in per_q if p["answerable"] and p["present"]]
    noans = [p for p in per_q if not p["answerable"]]
    n = len(scored) or 1

    def hit(k: int) -> float:
        return round(sum(1 for p in scored if p["rank"] and p["rank"] <= k) / n, 4)

    total_tokens = usage.tokens if usage else 0
    price = 0.0
    if cfg["model"]:
        from app.rag.index import PRICE_PER_M

        price = total_tokens * PRICE_PER_M.get(cfg["model"], 0.13) / 1_000_000
    lat_sorted = sorted(lat)
    return {
        "status": "measured",
        "index": note,
        "hit@1": hit(1), "hit@3": hit(3), "hit@5": hit(5),
        "mrr@5": round(sum(1 / p["rank"] for p in scored if p["rank"]) / n, 4),
        "citation_match@3": round(sum(1 for p in scored if p["cite"]) / n, 4),
        "no_evidence_wrong_return_rate": (
            round(sum(1 for p in noans if p["retrieved"]) / len(noans), 4) if noans else None
        ),
        "latency_ms_p50": round(statistics.median(lat), 2) if lat else None,
        "latency_ms_p95": round(lat_sorted[int(0.95 * (len(lat_sorted) - 1))], 2) if lat else None,
        "n_scored": len(scored),
        "embedding_tokens_index": index_tokens,
        "embedding_tokens_total": total_tokens,
        "estimated_cost_usd": round(price, 6),
        "misses": [p["id"] for p in scored if p["rank"] is None],
    }


def to_md(res: dict) -> str:
    lines = [
        f"# RAG 검색 방식 비교 — {res['tag']}",
        "",
        f"- 커밋 `{res['git_sha']}` · {res['run_at']} · 질문 {res['n_questions']} · 분할 {res['split']}",
        "- 같은 코퍼스·질문·필터·정답 매칭. 미측정은 숫자를 채우지 않음",
        "",
        "| 설정 | 상태 | Hit@1 | Hit@3 | Hit@5 | MRR@5 | 출처일치@3 | 무근거 오반환 | p50 ms | p95 ms | 임베딩 토큰 | 비용 USD |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, r in res["configs"].items():
        if r["status"] != "measured":
            lines.append(f"| {name} | 미측정: {r['reason'][:60]} |" + " — |" * 10)
            continue
        lines.append(
            f"| {name} | 측정 | {r['hit@1']} | {r['hit@3']} | {r['hit@5']} | {r['mrr@5']} | "
            f"{r['citation_match@3']} | {r['no_evidence_wrong_return_rate']} | {r['latency_ms_p50']} | "
            f"{r['latency_ms_p95']} | {r['embedding_tokens_total']} | {r['estimated_cost_usd']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default=",".join(CONFIGS))
    ap.add_argument("--split", choices=["all", "dev", "holdout"], default="all")
    ap.add_argument("--tag", default="latest")
    ap.add_argument("--i-approve-paid-calls", action="store_true")
    args = ap.parse_args()
    data = H.load_questions()
    corpus = H.load_corpus()
    qs = [q for q in data["questions"] if args.split == "all" or q["split"] == args.split]
    res = {"tag": args.tag, "git_sha": _sha(), "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
           "split": args.split, "n_questions": len(qs), "configs": {}}
    for name in args.configs.split(","):
        cfg = CONFIGS[name]
        if cfg["model"] and not os.environ.get("OPENAI_API_KEY"):
            res["configs"][name] = {"status": "not_measured", "reason": "OPENAI_API_KEY 없음"}
        elif cfg["model"] and not args.i_approve_paid_calls:
            res["configs"][name] = {"status": "not_measured", "reason": "유료 임베딩 승인 플래그 없음"}
        else:
            res["configs"][name] = run_config(name, cfg, qs, corpus)
    out = H.RESULTS / datetime.now().strftime("%Y-%m-%d")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"rag_compare_{args.tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    (out / f"rag_compare_{args.tag}.md").write_text(to_md(res))
    print(to_md(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

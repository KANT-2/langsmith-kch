"""RAG 검색 근거 게이트 임계값 조정 — **dev 분할만** 쓴다.

    uv run --project backend python eval/experiments/rag_threshold_calibration.py

- 데이터: eval/datasets/retrieval_questions.json 의 ``split == "dev"`` 문항만 (holdout은 읽되 채점하지 않음)
- 검색: 키 없이 BM25(app.rag.tools.build_searcher, embedder=None). Dense·Hybrid 5종 실측은
  이미 있는 결과를 쓰고 여기서 다시 재지 않는다.
- 비교: 정책 없음(raw) vs 동결 후보 정책(EvidencePolicy) · 격자 실험은 기록용
- 지표: Hit@3·MRR@3(게이트 통과 행 기준), 무근거 질문 오반환 수/비율, 답변형 문항 보존 수
- 합격 조건(dev): 무근거 오반환 0건, Hit@3·MRR@3가 raw보다 낮지 않음, 채점 가능 답변형 문항의
  게이트 통과 행 0건 없음
- 결과: eval/results/<오늘 KST>/rag_dev_calibration_v1.json · .md
- 정책 동결 파일(eval/configs/rag_evidence_policy_v1.json)은 이 스크립트가 아니라 사람이 검토해
  커밋한다. holdout 검증은 holdout_validate_rag.py 가 그 파일만 읽어 따로 돌린다.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hit_at_3 as H  # noqa: E402

sys.path.insert(0, str(H.ROOT / "backend"))
from app.rag.evidence_gate import EvidencePolicy, classify_support_scope  # noqa: E402
from app.rag.tools import build_searcher  # noqa: E402

POLICY_PATH = H.ROOT / "eval" / "configs" / "rag_evidence_policy_v1.json"
OUT_DIR = H.ROOT / "eval" / "results" / "2026-12-22"
K = 3


def dataset_sha() -> str:
    return hashlib.sha256(H.DATASET.read_bytes()).hexdigest()


def scored_metrics(rows_by_q: dict[str, list[dict]], questions: list[dict], corpus: dict) -> dict:
    scored, noans = [], []
    for q in questions:
        rows = rows_by_q.get(q["id"], [])
        ids = [r["id"] for r in rows][:K]
        if q["answerable"]:
            present = H.gold_in_corpus(q["gold"], corpus, q["filters"].get("as_of"))
            if present:
                scored.append({"id": q["id"], "rank": H.first_hit_rank(ids, present)})
        else:
            noans.append({"id": q["id"], "returned": bool(ids)})
    n = len(scored) or 1
    hits = [p for p in scored if p["rank"]]
    wrong = [p["id"] for p in noans if p["returned"]]
    return {
        "n_scored": len(scored),
        "n_no_evidence": len(noans),
        "hit@3": round(len(hits) / n, 4) if scored else None,
        "mrr@3": round(sum(1 / p["rank"] for p in hits) / n, 4) if scored else None,
        "no_evidence_wrong_returns": len(wrong),
        "no_evidence_wrong_ids": wrong,
        "no_evidence_wrong_return_rate": round(len(wrong) / len(noans), 4) if noans else None,
        "scored_without_any_gated_row": [
            p["id"] for p in scored if not rows_by_q.get(p["id"])
        ],
    }


def run_policy(searcher, questions: list[dict], policy: EvidencePolicy | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for q in questions:
        f = q["filters"]
        resp = searcher.search(
            q["question"],
            K,
            mode="bm25",
            kinds=f.get("kinds"),
            applies_to=f.get("applies_to"),
            as_of=f.get("as_of"),
            evidence_policy=policy,
        )
        out[q["id"]] = resp.rows
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)

    data = H.load_questions()
    corpus = H.load_corpus()
    questions = [q for q in data["questions"] if q["split"] == "dev"]
    holdout_count = sum(1 for q in data["questions"] if q["split"] == "holdout")
    searcher = build_searcher(H.CORPUS, embedder=None)

    raw_rows = run_policy(searcher, questions, None)
    raw = scored_metrics(raw_rows, questions, corpus)

    chosen = EvidencePolicy()
    chosen_rows = run_policy(searcher, questions, chosen)
    chosen_metrics = scored_metrics(chosen_rows, questions, corpus)

    # 격자 실험(기록용): 범위 필터는 켠 상태에서 점수·커버리지·최소 일치어만 바꿔 본다.
    grid = []
    for score, cov, terms in itertools.product(
        (0.0, 1.0, 2.0, 3.0, 4.0, 5.0), (0.0, 0.1, 0.2, 0.3, 0.4, 0.5), (0, 1, 2)
    ):
        p = EvidencePolicy(
            min_bm25_score=score, min_query_coverage=cov, min_matched_terms=terms
        )
        m = scored_metrics(run_policy(searcher, questions, p), questions, corpus)
        live = (
            m["no_evidence_wrong_returns"] == 0
            and m["hit@3"] >= (raw["hit@3"] or 0)
            and m["mrr@3"] >= (raw["mrr@3"] or 0)
            and not m["scored_without_any_gated_row"]
        )
        grid.append(
            {
                "min_bm25_score": score,
                "min_query_coverage": cov,
                "min_matched_terms": terms,
                "no_evidence_wrong_returns": m["no_evidence_wrong_returns"],
                "hit@3": m["hit@3"],
                "mrr@3": m["mrr@3"],
                "scored_without_any_gated_row": m["scored_without_any_gated_row"],
                "dev_pass": live,
            }
        )

    # 가장 느슨한(보수적인) 합격 정책: 점수·커버리지·일치어가 가장 낮은 합격 조합
    passing = [g for g in grid if g["dev_pass"]]
    loosest = (
        min(
            passing,
            key=lambda g: (
                g["min_bm25_score"],
                g["min_query_coverage"],
                g["min_matched_terms"],
            ),
        )
        if passing
        else None
    )

    dev_pass = (
        chosen_metrics["no_evidence_wrong_returns"] == 0
        and chosen_metrics["hit@3"] >= (raw["hit@3"] or 0)
        and chosen_metrics["mrr@3"] >= (raw["mrr@3"] or 0)
        and not chosen_metrics["scored_without_any_gated_row"]
    )
    latency = []
    for q in questions:
        f = q["filters"]
        t0 = time.perf_counter()
        searcher.search(
            q["question"],
            K,
            mode="bm25",
            kinds=f.get("kinds"),
            applies_to=f.get("applies_to"),
            as_of=f.get("as_of"),
            evidence_policy=chosen,
        )
        latency.append((time.perf_counter() - t0) * 1000)

    result = {
        "kind": "rag_dev_threshold_calibration",
        "version": 1,
        "dataset": data["name"],
        "dataset_sha256": dataset_sha(),
        "fitted_on": "dev",
        "tuning_split": "dev",
        "holdout_questions_not_used_for_tuning": True,
        "n_dev_questions": len(questions),
        "n_holdout_questions_untouched": holdout_count,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "search_modes_measured": ["bm25"],
        "search_modes_existing_external": {
            "note": "Dense·Hybrid 5종 실측은 기존 결과(eval/results/2026-12-22/rag_compare_*)를 그대로 쓴다. "
            "이 스크립트는 키 없이 BM25만 다시 돌린다."
        },
        "raw_bm25": raw,
        "chosen_policy": chosen.as_dict(),
        "chosen_on_dev": chosen_metrics,
        "dev_criteria_passed": dev_pass,
        "loosest_passing_grid_policy": loosest,
        "scope_categories": sorted(__import__("app.rag.evidence_gate", fromlist=["OUT_OF_SCOPE"]).OUT_OF_SCOPE),
        "scope_classified_dev": {
            q["id"]: classify_support_scope(q["question"])
            for q in questions
            if not q["answerable"]
        },
        "latency_ms_dev": {
            "p50": round(statistics.median(latency), 2),
            "p95": round(sorted(latency)[int(0.95 * (len(latency) - 1))], 2),
        },
        "grid_size": len(grid),
        "grid_pass_count": len(passing),
        "holdout_evaluation": "separate: eval/experiments/holdout_validate_rag.py (frozen policy only)",
        "policy_file_expected": str(POLICY_PATH.relative_to(H.ROOT)),
    }

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rag_dev_calibration_v1.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md = [
        "# RAG 근거 게이트 임계값 조정 — dev 분할 (12-22)",
        "",
        f"- 데이터셋: `{data['name']}` · sha256 `{dataset_sha()[:12]}…`",
        f"- dev {len(questions)}문항만 조정 · holdout {holdout_count}문항은 채점하지 않음",
        "- 검색: BM25 (키 없이 로컬). Dense·Hybrid는 기존 5종 실측 결과를 그대로 쓴다(재측정 안 함)",
        "",
        "| 정책 | Hit@3 | MRR@3 | 무근거 오반환 | 오반환 문항 | 답변형 통과행 0 |",
        "|---|---|---|---|---|---|",
        f"| raw (게이트 없음) | {raw['hit@3']} | {raw['mrr@3']} | "
        f"{raw['no_evidence_wrong_returns']}/{raw['n_no_evidence']} | "
        f"{', '.join(raw['no_evidence_wrong_ids']) or '—'} | — |",
        f"| {chosen.version} | {chosen_metrics['hit@3']} | {chosen_metrics['mrr@3']} | "
        f"{chosen_metrics['no_evidence_wrong_returns']}/{chosen_metrics['n_no_evidence']} | "
        f"{', '.join(chosen_metrics['no_evidence_wrong_ids']) or '—'} | "
        f"{', '.join(chosen_metrics['scored_without_any_gated_row']) or '0'} |",
        "",
        "## 동결 후보 정책",
        "",
        "```json",
        json.dumps(chosen.as_dict(), ensure_ascii=False, indent=2),
        "```",
        "",
        f"- dev 합격 조건: **{'통과' if dev_pass else '미통과'}** "
        "(무근거 오반환 0, Hit@3·MRR@3 비하락, 답변형 통과행 0건 없음)",
        f"- 격자 {len(grid)}개 중 합격 {len(passing)}개. 가장 느슨한 합격 조합: `{loosest}`",
        f"- 지연 p50 {result['latency_ms_dev']['p50']}ms · p95 {result['latency_ms_dev']['p95']}ms (게이트 포함)",
        "",
        "한계: dev 25문항(무근거 4문항)은 작다. 무근거 0건은 범위 분류 4개가 dev 무근거 문항을 모두",
        "잡았다는 뜻이며 일반화 성능이 아니다. holdout은 동결 정책으로만 따로 검증한다.",
    ]
    (out_dir / "rag_dev_calibration_v1.md").write_text(
        "\n".join(md) + "\n", encoding="utf-8"
    )
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(md))
    return 0 if dev_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())

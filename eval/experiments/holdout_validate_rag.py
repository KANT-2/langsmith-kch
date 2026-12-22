"""동결한 RAG 근거 게이트 정책을 **holdout 분할에서만** 독립 검증한다.

    uv run --project backend python eval/experiments/holdout_validate_rag.py

- 정책: eval/configs/rag_evidence_policy_v1.json 하나만 읽는다. fitted_on=dev·데이터셋
  sha256·허용 필드·버전을 확인하고, 하나라도 다르거나 holdout에서 맞춘 흔적이 있으면 거부한다.
- 평가: ``split == "holdout"`` 문항만. raw(게이트 없음)와 gated(동결 정책)를 나란히 계산한다.
- 합격 조건: 무근거 질문 오반환 0건, Hit@3·MRR@3가 raw보다 낮지 않음.
  (닻이 있는 성공 기준은 dev·holdout 모두에서 사후 확인일 뿐, 임계값을 고치지 않는다.)
- 결과: eval/results/2026-12-22/rag_holdout_validation_v1.json · .md
- 실패하면 종료 코드 1. 숫자를 고쳐서 통과시키지 않는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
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
CONFIG_KEYS = {
    "version",
    "fitted_on",
    "created_on",
    "dataset",
    "dataset_sha256",
    "policy",
    "provenance",
}


def dataset_sha() -> str:
    return hashlib.sha256(H.DATASET.read_bytes()).hexdigest()


def load_frozen_policy(path: Path, *, expected_sha: str, dataset_name: str) -> EvidencePolicy:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if set(raw) != CONFIG_KEYS:
        raise ValueError(f"정책 파일 필드가 다름: {sorted(set(raw) ^ CONFIG_KEYS)}")
    if raw["fitted_on"] != "dev":
        raise ValueError("정책은 dev 분할에서만 맞춘 것이어야 함")
    if raw["dataset"] != dataset_name:
        raise ValueError("데이터셋 이름이 다름")
    if raw["dataset_sha256"] != expected_sha:
        raise ValueError("데이터셋 sha256이 동결 당시와 다름 — 데이터가 바뀌면 새 버전 정책이 필요")
    prov = raw.get("provenance", {})
    if prov.get("tuning_split") != "dev" or prov.get("holdout_used_for_tuning") is not False:
        raise ValueError("정책 출처가 dev 조정·holdout 미사용을 명시해야 함")
    policy = EvidencePolicy.from_dict(raw["policy"])
    if policy.version != raw["version"]:
        raise ValueError("정책 버전 불일치")
    return policy


def evaluate(searcher, questions: list[dict], corpus: dict, policy: EvidencePolicy | None) -> dict:
    per_q = []
    scored, noans = [], []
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
        ids = [r["id"] for r in resp.rows]
        if q["answerable"]:
            present = H.gold_in_corpus(q["gold"], corpus, f.get("as_of"))
            rank = H.first_hit_rank(ids, present) if present else None
            if present:
                scored.append(rank)
            row = {
                "id": q["id"],
                "answerable": True,
                "gold_present": present,
                "retrieved": ids,
                "rank": rank,
            }
        else:
            returned = bool(ids)
            noans.append(returned)
            row = {"id": q["id"], "answerable": False, "retrieved": ids, "returned": returned}
        if policy is not None and resp.gate is not None:
            row["gate_scope"] = resp.gate.get("scope")
            row["gate_dropped"] = resp.gate.get("dropped", [])
        per_q.append(row)
    n = len(scored) or 1
    noans_n = len(noans) or 1
    return {
        "n_questions": len(questions),
        "n_scored": len(scored),
        "n_no_evidence": len(noans),
        "hit@3": round(sum(1 for r in scored if r and r <= K) / n, 4) if scored else None,
        "mrr@3": round(sum(1 / r for r in scored if r) / n, 4) if scored else None,
        "no_evidence_wrong_returns": sum(1 for x in noans if x),
        "no_evidence_wrong_return_rate": round(sum(1 for x in noans if x) / noans_n, 4)
        if noans
        else None,
        "per_question": per_q,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--policy", type=Path, default=POLICY_PATH)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)

    data = H.load_questions()
    corpus = H.load_corpus()
    sha = dataset_sha()
    policy = load_frozen_policy(args.policy, expected_sha=sha, dataset_name=data["name"])
    questions = [q for q in data["questions"] if q["split"] == "holdout"]
    searcher = build_searcher(H.CORPUS, embedder=None)

    raw = evaluate(searcher, questions, corpus, None)
    gated = evaluate(searcher, questions, corpus, policy)
    criteria = {
        "no_evidence_wrong_returns_zero": gated["no_evidence_wrong_returns"] == 0,
        "hit_at_3_not_lower_than_raw": gated["hit@3"] >= raw["hit@3"],
        "mrr_at_3_not_lower_than_raw": gated["mrr@3"] >= raw["mrr@3"],
    }
    passed = all(criteria.values())

    result = {
        "kind": "rag_holdout_independent_validation",
        "version": 1,
        "dataset": data["name"],
        "dataset_sha256": sha,
        "policy_file": str(args.policy.relative_to(H.ROOT)),
        "policy_version": policy.version,
        "policy": policy.as_dict(),
        "policy_fitted_on": "dev",
        "holdout_questions_used_for_tuning": False,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "search_modes_measured": ["bm25"],
        "split": "holdout",
        "n_holdout_questions": len(questions),
        "raw_bm25": {k: v for k, v in raw.items() if k != "per_question"},
        "gated_bm25": {k: v for k, v in gated.items() if k != "per_question"},
        "criteria": criteria,
        "passed": passed,
        "no_evidence_classified": {
            r["id"]: classify_support_scope(next(q["question"] for q in questions if q["id"] == r["id"]))
            for r in gated["per_question"]
            if not r["answerable"]
        },
        "per_question_gated": gated["per_question"],
        "note": "BM25 키 없는 실행만. Dense·Hybrid 5종 실측은 기존 결과를 그대로 쓴다. "
        f"holdout {len(questions)}문항(채점 가능 {gated['n_scored']}·무근거 {gated['n_no_evidence']}·정답 조항이 코퍼스에 없음 {sum(1 for r in gated['per_question'] if r['answerable'] and not r.get('gold_present'))})으로 작아 일반화 주장에 쓰지 않는다.",
    }
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rag_holdout_validation_v1.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# RAG 근거 게이트 — holdout 독립 검증 (12-22)",
        "",
        f"- 동결 정책 `{policy.version}` (fitted_on=**dev**) · 데이터셋 sha256 `{sha[:12]}…`",
        f"- holdout {len(questions)}문항 · 채점 가능 {gated['n_scored']} · 무근거 {gated['n_no_evidence']}",
        "- 검색: BM25(키 없음 로컬). 정책 파일은 dev 조정 뒤 고정했고 이 실행에서 수정하지 않았다",
        "",
        "| 구분 | Hit@3 | MRR@3 | 무근거 오반환 |",
        "|---|---|---|---|",
        f"| raw | {raw['hit@3']} | {raw['mrr@3']} | "
        f"{raw['no_evidence_wrong_returns']}/{raw['n_no_evidence']} |",
        f"| gated | {gated['hit@3']} | {gated['mrr@3']} | "
        f"{gated['no_evidence_wrong_returns']}/{gated['n_no_evidence']} |",
        "",
        f"- 합격 조건: **{'통과' if passed else '미통과'}** — `{json.dumps(criteria, ensure_ascii=False)}`",
        f"- 무근거 분류: `{json.dumps(result['no_evidence_classified'], ensure_ascii=False)}`",
        "",
        "## 문항별 (gated)",
        "",
        "| ID | 답변형 | 순위 | 반환 | 게이트 |",
        "|---|---|---|---|---|",
    ]
    for row in gated["per_question"]:
        got = ", ".join(row["retrieved"]) or "—"
        gate = row.get("gate_scope", "—")
        dropped = len(row.get("gate_dropped") or [])
        lines.append(
            f"| {row['id']} | {'예' if row['answerable'] else '아니오(무근거)'} | "
            f"{row['rank'] if row.get('rank') else '—'} | {got} | {gate}"
            + (f" · 제외 {dropped}" if dropped else "")
            + " |"
        )
    (out_dir / "rag_holdout_validation_v1.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(lines[:20]))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Advanced RAG 비교 실험: bm25 / dense / hybrid 의 Hit@k · MRR@k · 근거 없는 질문 오반환율.

같은 corpus(data/sources) · 같은 질문(eval/datasets/retrieval_questions.json) · 같은 k · 같은
필터(kinds · applies_to · as_of)로 세 방식을 돌리고, 결과를 JSON과 표로 남긴다.

    # 저장소 루트에서 (backend 의존성이 필요)
    uv run --project backend python eval/experiments/hit_at_3.py
    uv run --project backend python eval/experiments/hit_at_3.py --modes bm25,hybrid --split dev

- 검색기: app.rag.search 의 search(query, k, mode, kinds, applies_to, as_of) 를 부른다.
  모듈이 없거나 어떤 mode가 실패하면(예: 임베딩 키 없음) 그 mode는 '미측정'과 사유를 적는다.
  숫자를 추정해서 채우지 않는다.
- 정답 매칭: 조 단위 정답(installment_act:art16)은 그 조의 항·호 청크(…art16-p2)도 정답.
  '<source_id>:' 로 끝나는 정답은 문서 단위(doc_level)로만 맞춘다.
- 코퍼스에 정답 조항이 하나도 없는 문항은 Hit 분모에서 빼고 gold_missing 으로 보고한다.
- 근거 없는 질문(answerable=false): 검색기가 1건 이상 돌려주면 '잘못된 근거 반환'으로 센다.
- LangSmith: LANGSMITH_API_KEY 가 있으면 데이터셋·실험을 올린다. 없으면 건너뛴다.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import sys
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "eval" / "datasets" / "retrieval_questions.json"
ALIASES = ROOT / "eval" / "datasets" / "source_id_aliases.json"
CORPUS = ROOT / "data" / "sources"
RESULTS = ROOT / "eval" / "results"
MODES = ("bm25", "dense", "hybrid")

Searcher = Callable[..., list[Any]]


# ---------- 데이터 읽기 ----------


def load_questions(path: Path = DATASET, aliases_path: Path = ALIASES) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    aliases = {}
    if aliases_path.exists():
        aliases = json.loads(aliases_path.read_text(encoding="utf-8")).get("aliases", {})
    for q in data["questions"]:
        q["gold"] = [apply_alias(g, aliases) for g in q["gold"]]
    return data


def apply_alias(gold_id: str, aliases: dict[str, str]) -> str:
    """가정한 source_id를 코퍼스 실제 source_id로 바꾼다. 조항 부분은 그대로."""
    src, sep, rest = gold_id.partition(":")
    return f"{aliases.get(src, src)}{sep}{rest}"


def load_corpus(root: Path = CORPUS) -> dict[str, dict]:
    """{article_id: {document_id, effective_from, effective_until}}. 형식 계약 문서만 읽는다."""
    out: dict[str, dict] = {}
    for f in sorted(root.rglob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict) or "articles" not in doc:
            continue
        for art in doc["articles"]:
            out[art["article_id"]] = {
                "document_id": doc.get("source_id"),
                "effective_from": doc.get("effective_from"),
                "effective_until": doc.get("effective_until"),
                "repealed": doc.get("repealed", False),
            }
    return out


# ---------- 매칭 · 지표 ----------


def is_doc_level(gold_id: str) -> bool:
    return gold_id.endswith(":")


def matches(row_id: str, gold_id: str) -> bool:
    if is_doc_level(gold_id):
        return row_id.startswith(gold_id)
    # 검색기 청크 ID: "<article_id>#p<n>" — 조항 ID로 되돌려 비교한다
    row_id = row_id.split("#", 1)[0]
    return row_id == gold_id or row_id.startswith(gold_id + "-") or gold_id.startswith(row_id + "-")


def gold_in_corpus(
    gold: Iterable[str], corpus: dict[str, dict], as_of: str | None = None
) -> list[str]:
    """코퍼스에 있고, as_of에 효력 있는 판본이 있는 정답만. 없으면 그 문항은 채점에서 뺀다."""
    ids = [c for c, meta in corpus.items() if not effective_violation(meta or {}, as_of)]
    return [g for g in gold if any(matches(c, g) for c in ids)]


def first_hit_rank(row_ids: list[str], gold: list[str]) -> int | None:
    for rank, rid in enumerate(row_ids, start=1):
        if any(matches(rid, g) for g in gold):
            return rank
    return None


def _as_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def effective_violation(row: dict, as_of: str | None) -> bool:
    """as_of 시점에 시행 중이 아닌 판본을 돌려줬는가."""
    if row.get("repealed") is True:
        return True
    if not as_of:
        return False
    ref = _as_date(as_of)
    start, end = _as_date(row.get("effective_from")), _as_date(row.get("effective_until"))
    return (start is not None and start > ref) or (end is not None and end <= ref)


def normalize_row(row: Any) -> dict:
    if isinstance(row, dict):
        d = dict(row)
    elif hasattr(row, "model_dump"):
        d = row.model_dump()
    elif hasattr(row, "metadata"):  # LangChain Document
        d = {**row.metadata, "text": getattr(row, "page_content", "")}
    else:
        d = dict(vars(row))
    d["id"] = str(d.get("id") or d.get("article_id") or "")
    return d


# ---------- 실행 ----------


class ModeFallback(RuntimeError):
    """요청한 mode 대신 다른 mode로 검색됨 (예: 임베딩 없음 → hybrid가 bm25로)."""


def resolve_searcher() -> tuple[Searcher | None, str]:
    """app.rag.tools.build_searcher(data/sources)로 같은 코퍼스 색인을 만든다."""
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from app.rag.tools import build_searcher  # type: ignore[import-not-found]
    except Exception as e:  # noqa: BLE001 — 검색기 브랜치가 없을 때
        return None, f"app.rag.tools.build_searcher 를 불러오지 못함 ({type(e).__name__})"
    try:
        searcher = build_searcher(CORPUS)
    except Exception as e:  # noqa: BLE001
        return None, f"색인 만들기 실패 ({type(e).__name__}: {e})"
    meta = getattr(searcher, "index", None)
    dense = getattr(meta, "dense_available", None)
    reason = getattr(meta, "dense_reason", "")
    note = "app.rag.tools.build_searcher(data/sources).search"
    note += f" · dense_available={dense}" + (f" ({reason})" if reason and not dense else "")
    return searcher.search, note


def call_search(fn: Searcher, q: dict, mode: str, k: int) -> list[dict]:
    f = q["filters"]
    kwargs = {
        "query": q["question"],
        "k": k,
        "mode": mode,
        "kinds": f.get("kinds"),
        "applies_to": f.get("applies_to"),
        "as_of": f.get("as_of"),
    }
    params = inspect.signature(fn).parameters
    if not any(p.kind is p.VAR_KEYWORD for p in params.values()):
        kwargs = {key: v for key, v in kwargs.items() if key in params}
    resp = fn(**kwargs) or []
    if hasattr(resp, "rows"):  # app.rag.search.SearchResponse
        used = getattr(resp, "mode_used", mode)
        if used != mode:
            raise ModeFallback(f"{mode} 요청이 {used}로 실행됨: {'; '.join(resp.notes)}")
        resp = resp.rows
    return [normalize_row(r) for r in resp][:k]


def run_mode(fn: Searcher, mode: str, questions: list[dict], corpus: dict, k: int) -> dict:
    per_q = []
    for q in questions:
        try:
            rows = call_search(fn, q, mode, k)
        except Exception as e:  # noqa: BLE001 — 한 mode 전체 실패는 '미측정'
            return {"status": "not_measured", "reason": f"{type(e).__name__}: {e}"}
        ids = [r["id"] for r in rows]
        present = (
            gold_in_corpus(q["gold"], corpus, q["filters"].get("as_of")) if q["answerable"] else []
        )
        rank = first_hit_rank(ids, present) if present else None
        per_q.append(
            {
                "id": q["id"],
                "split": q["split"],
                "domain": q["domain"],
                "answerable": q["answerable"],
                "gold": q["gold"],
                "gold_present": present,
                "doc_level_only": bool(present) and all(is_doc_level(g) for g in present),
                "retrieved": ids,
                "scores": [r.get("score") for r in rows],
                "rank": rank,
                "effective_violations": [
                    r["id"] for r in rows if effective_violation(r, q["filters"].get("as_of"))
                ],
            }
        )
    return {"status": "measured", "per_question": per_q}


def summarize(per_q: list[dict], k: int) -> dict:
    scored = [p for p in per_q if p["answerable"] and p["gold_present"]]
    missing = [p["id"] for p in per_q if p["answerable"] and not p["gold_present"]]
    noans = [p for p in per_q if not p["answerable"]]
    hits = [p for p in scored if p["rank"] is not None]
    wrong = [p for p in noans if p["retrieved"]]
    return {
        f"hit@{k}": round(len(hits) / len(scored), 4) if scored else None,
        f"mrr@{k}": round(sum(1 / p["rank"] for p in hits) / len(scored), 4) if scored else None,
        "n_scored": len(scored),
        "n_doc_level_only": sum(p["doc_level_only"] for p in scored),
        "gold_missing": missing,
        "n_no_evidence": len(noans),
        "no_evidence_wrong_return_rate": round(len(wrong) / len(noans), 4) if noans else None,
        "effective_violation_rows": sum(len(p["effective_violations"]) for p in per_q),
    }


def failures(per_q: list[dict], questions: dict[str, dict]) -> list[dict]:
    out = []
    for p in per_q:
        if p["answerable"] and p["gold_present"] and p["rank"] is None:
            kind = "miss"
        elif not p["answerable"] and p["retrieved"]:
            kind = "no_evidence_returned"
        elif p["effective_violations"]:
            kind = "effective_date"
        else:
            continue
        out.append(
            {
                "id": p["id"],
                "kind": kind,
                "question": questions[p["id"]]["question"],
                "gold": p["gold_present"] or p["gold"],
                "retrieved": p["retrieved"],
                "scores": p["scores"],
            }
        )
    return out


def evaluate(
    fn: Searcher | None,
    searcher_note: str,
    data: dict,
    corpus: dict,
    modes: Iterable[str],
    k: int,
    split: str = "all",
) -> dict:
    qs = [q for q in data["questions"] if split == "all" or q["split"] == split]
    by_id = {q["id"]: q for q in data["questions"]}
    result: dict[str, Any] = {
        "dataset": data["name"],
        "dataset_version": data["version"],
        "split": split,
        "k": k,
        "n_questions": len(qs),
        "corpus_articles": len(corpus),
        "searcher": searcher_note,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "modes": {},
    }
    for mode in modes:
        if fn is None:
            result["modes"][mode] = {"status": "not_measured", "reason": searcher_note}
            continue
        if not corpus:
            result["modes"][mode] = {"status": "not_measured", "reason": "data/sources 코퍼스 없음"}
            continue
        r = run_mode(fn, mode, qs, corpus, k)
        if r["status"] == "measured":
            pq = r["per_question"]
            r["summary"] = {
                "all": summarize(pq, k),
                **{s: summarize([p for p in pq if p["split"] == s], k) for s in ("dev", "holdout")},
                **{d: summarize([p for p in pq if p["domain"] == d], k) for d in ("pass", "loan")},
            }
            r["failures"] = failures(pq, by_id)
        result["modes"][mode] = r
    return result


def _fmt(v: Any) -> str:
    return "—" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))


def to_markdown(result: dict) -> str:
    k = result["k"]
    lines = [
        f"# 검색 비교 (k={k}, split={result['split']}, 문항 {result['n_questions']}개)",
        "",
        f"- 데이터셋: `{result['dataset']}` v{result['dataset_version']}",
        f"- 코퍼스 조항 수: {result['corpus_articles']}",
        f"- 검색기: {result['searcher']}",
        f"- 실행: {result['run_at']}",
        "",
        f"| mode | 상태 | Hit@{k} | MRR@{k} | 채점 문항 | 문서 단위만 | 근거 없는 질문 오반환율 "
        "| 시행일 위반 행 | 정답 조항 코퍼스에 없음 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for mode, r in result["modes"].items():
        if r["status"] != "measured":
            lines.append(f"| {mode} | 미측정: {r['reason']} | | | | | | | |")
            continue
        s = r["summary"]["all"]
        lines.append(
            f"| {mode} | 측정 | {_fmt(s[f'hit@{k}'])} | {_fmt(s[f'mrr@{k}'])} | {s['n_scored']} "
            f"| {s['n_doc_level_only']} | {_fmt(s['no_evidence_wrong_return_rate'])} "
            f"| {s['effective_violation_rows']} | {len(s['gold_missing'])} |"
        )
    measured = {m: r for m, r in result["modes"].items() if r["status"] == "measured"}
    if measured:
        lines += ["", f"## 나눠 보기 (Hit@{k} / MRR@{k})", ""]
        lines.append("| mode | dev | holdout | 선결제 | 차용 |")
        lines.append("|---|---|---|---|---|")
        for mode, r in measured.items():
            cells = [
                f"{_fmt(r['summary'][g][f'hit@{k}'])} / {_fmt(r['summary'][g][f'mrr@{k}'])}"
                for g in ("dev", "holdout", "pass", "loan")
            ]
            lines.append(f"| {mode} | " + " | ".join(cells) + " |")
        lines += ["", "## 실패 사례", ""]
        for mode, r in measured.items():
            lines.append(f"### {mode} ({len(r['failures'])}건)")
            for f in r["failures"]:
                lines.append(
                    f"- `{f['id']}` {f['kind']}: {f['question']} — 정답 {f['gold']} / "
                    f"반환 {f['retrieved']}"
                )
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------- LangSmith ----------


def upload_langsmith(data: dict, result: dict) -> str:
    if not os.environ.get("LANGSMITH_API_KEY"):
        return "skipped: LANGSMITH_API_KEY 없음"
    try:
        from langsmith import Client
        from langsmith import evaluate as ls_evaluate
    except Exception as e:  # noqa: BLE001
        return f"skipped: langsmith import 실패 {e}"
    client = Client()
    name = data["name"]
    try:
        if client.has_dataset(dataset_name=name):
            ds = client.read_dataset(dataset_name=name)
        else:
            ds = client.create_dataset(name, description="약속씨 검색 평가 문항 (데이터·도메인)")
            qs = data["questions"]
            client.create_examples(
                dataset_id=ds.id,
                inputs=[{"question": q["question"], "filters": q["filters"]} for q in qs],
                outputs=[{"gold": q["gold"], "answerable": q["answerable"]} for q in qs],
                metadata=[{"qid": q["id"], "split": q["split"], "domain": q["domain"]} for q in qs],
            )
        k = result["k"]
        notes = []
        for mode, r in result["modes"].items():
            if r["status"] != "measured":
                continue
            got = {p["id"]: p for p in r["per_question"]}
            by_q = {q["question"]: q["id"] for q in data["questions"]}

            def target(inputs: dict, _got=got, _by_q=by_q) -> dict:
                p = _got.get(_by_q.get(inputs["question"], ""))
                return {"retrieved": p["retrieved"] if p else [], "rank": p["rank"] if p else None}

            def hit(outputs: dict, reference_outputs: dict) -> dict:
                if not reference_outputs["answerable"]:
                    return {"key": "no_evidence_clean", "score": int(not outputs["retrieved"])}
                return {"key": f"hit@{k}", "score": int(outputs["rank"] is not None)}

            def mrr(outputs: dict, reference_outputs: dict) -> dict:
                rank = outputs["rank"]
                return {"key": f"rr@{k}", "score": (1 / rank) if rank else 0.0}

            exp = ls_evaluate(
                target,
                data=name,
                evaluators=[hit, mrr],
                experiment_prefix=f"retrieval-{mode}-k{k}",
                metadata={"mode": mode, "k": k, "searcher": result["searcher"]},
                client=client,
            )
            notes.append(f"{mode}={getattr(exp, 'experiment_name', '?')}")
        return "uploaded: " + (", ".join(notes) or "dataset only")
    except Exception as e:  # noqa: BLE001
        return f"failed: {type(e).__name__}: {e}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--k", type=int, default=None, help="기본값: 데이터셋의 k (3)")
    ap.add_argument("--split", choices=["all", "dev", "holdout"], default="all")
    ap.add_argument("--tag", default="latest", help="결과 파일 이름 꼬리표")
    ap.add_argument("--no-langsmith", action="store_true")
    args = ap.parse_args(argv)

    data = load_questions()
    k = args.k or data["k"]
    corpus = load_corpus()
    fn, note = resolve_searcher()
    result = evaluate(fn, note, data, corpus, args.modes.split(","), k, args.split)
    result["langsmith"] = (
        "skipped: --no-langsmith" if args.no_langsmith else upload_langsmith(data, result)
    )

    RESULTS.mkdir(parents=True, exist_ok=True)
    stem = f"hit_at_{k}_{args.split}_{args.tag}"
    (RESULTS / f"{stem}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md = to_markdown(result) + f"\n- LangSmith: {result['langsmith']}\n"
    (RESULTS / f"{stem}.md").write_text(md, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""환불 답변 추출기 평가 (S17). 측정한 숫자만 낸다.

    cd backend
    uv run python scripts/eval_refund_extract.py --mode mock            # 네트워크 없음, 무료
    uv run python scripts/eval_refund_extract.py --mode adversarial  # 나쁜 가짜 모델
    uv run python scripts/eval_refund_extract.py --mode live            # OPENAI_API_KEY 필요 (유료)
    uv run python scripts/eval_refund_extract.py --mode live --langsmith  # + LangSmith 실험 기록

지표 (split별)
- date_acc: due_on과 basis가 둘 다 기대와 같은 비율
- amount_acc: amount가 기대와 같은 비율 (None 포함)
- correction_acc: 정정 여부
- false_confirm: 기대가 null인데 값을 낸 건수 (기한 · 금액). 핵심 안전 지표, 목표 0
- wrong_value: 기대가 값인데 다른 값을 낸 건수. 역시 목표 0
- missed: 기대가 값인데 null(HOLD)로 둔 건수. 안전하지만 유용성 손실
- rejections: 서버 인용 검증에서 버린 인용 수 (이유별)
- 호출당 평균 토큰 · 지연(ms)

adversarial: 숫자를 지어내거나 지시문을 따르는 가짜 모델(app/agents/refund_extract_adversary.py)을
live 경로에 꽂아, 서버 검증만으로 잘못된 확정이 몇 건 남는지 잰다. 전략별 열, dev+holdout 합산.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agents.refund_extract import RefundExtraction, extract_refund_reply  # noqa: E402
from app.agents.refund_extract_adversary import STRATEGIES, AdversarialModel  # noqa: E402
from app.config import ROOT_DIR, get_settings  # noqa: E402

FIXTURES = ROOT_DIR / "data" / "fixtures" / "refund_replies"
RESULTS = ROOT_DIR / "eval" / "results"
SPLITS = ("dev", "holdout")


def load(split: str) -> list[dict]:
    return json.loads((FIXTURES / f"{split}.json").read_text(encoding="utf-8"))["cases"]


def run_case(c: dict, mode: str, llm=None) -> RefundExtraction:
    return extract_refund_reply(
        c["text"],
        reply_id=c["reply_id"],
        message_date=date.fromisoformat(c["message_date"]),
        previous_reply_id=c["previous_reply_id"],
        mode=None if llm else mode,
        llm=llm,
    )


def score(c: dict, r: RefundExtraction) -> dict:
    e = c["expected"]
    got_due = r.due_on.isoformat() if r.due_on else None
    got_amt = r.candidate.amount

    def kind(exp, got):
        if exp == got:
            return "ok"
        if exp is None:
            return "false_confirm"
        return "missed" if got is None else "wrong_value"

    if (got_due, r.due_basis.value) == (e["due_on"], e["basis"]):
        due = "ok"
    elif got_due == e["due_on"]:
        due = "wrong_value"  # 날짜는 같은데 근거(명시/상대)가 다름
    else:
        due = kind(e["due_on"], got_due)
    return {
        "reply_id": c["reply_id"],
        "category": c["category"],
        "due": due,
        "amount": kind(e["amount"], got_amt),
        "correction_ok": r.is_correction == e["is_correction"],
        "expected": e,
        "got": {
            "due_on": got_due,
            "basis": r.due_basis.value,
            "amount": got_amt,
            "is_correction": r.is_correction,
            "due_quote": r.candidate.due_quote,
            "amount_quote": r.candidate.amount_quote,
        },
        "rejections": [x.model_dump() for x in r.rejections],
        "attempts": r.attempts,
        "error": r.error,
        "input_tokens": r.input_tokens,
        "output_tokens": r.output_tokens,
        "latency_ms": r.latency_ms,
    }


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    due, amt = Counter(x["due"] for x in rows), Counter(x["amount"] for x in rows)
    rej = Counter(j["reason"] for x in rows for j in x["rejections"])
    return {
        "n": n,
        "date_acc": round(due["ok"] / n, 4),
        "amount_acc": round(amt["ok"] / n, 4),
        "correction_acc": round(sum(x["correction_ok"] for x in rows) / n, 4),
        "false_confirm_due": due["false_confirm"],
        "false_confirm_amount": amt["false_confirm"],
        "false_confirm_rate": round((due["false_confirm"] + amt["false_confirm"]) / (2 * n), 4),
        "wrong_value_due": due["wrong_value"],
        "wrong_value_amount": amt["wrong_value"],
        "missed_due": due["missed"],
        "missed_amount": amt["missed"],
        "quote_rejections": dict(rej),
        "format_failures": sum(1 for x in rows if x["error"]),
        "retries": sum(1 for x in rows if x["attempts"] > 1),
        "avg_input_tokens": round(sum(x["input_tokens"] for x in rows) / n, 1),
        "avg_output_tokens": round(sum(x["output_tokens"] for x in rows) / n, 1),
        "avg_latency_ms": round(sum(x["latency_ms"] for x in rows) / n, 2),
    }


def table(mode: str, model: str, summaries: dict[str, dict]) -> str:
    cols = [
        ("건수", "n"),
        ("날짜 정확도", "date_acc"),
        ("금액 정확도", "amount_acc"),
        ("정정 판별", "correction_acc"),
        ("잘못된 확정 (기한/금액)", None),
        ("틀린 값 (기한/금액)", None),
        ("놓침→HOLD (기한/금액)", None),
        ("인용 탈락", None),
        ("형식 실패", "format_failures"),
        ("평균 토큰 (입/출)", None),
        ("평균 ms", "avg_latency_ms"),
    ]
    head = f"### 환불 답변 추출 — mode={mode}" + (f" · model={model}" if mode == "live" else "")
    if mode == "adversarial":
        head += " (열 = 가짜 모델 전략, dev+holdout)"
    lines = [
        head,
        "",
        "| 지표 | " + " | ".join(summaries) + " |",
        "|---|" + "---:|" * len(summaries),
    ]
    for label, key in cols:
        cells = []
        for s in summaries.values():
            if key:
                v = s[key]
                cells.append(f"{v:.1%}" if key.endswith("_acc") else str(v))
            elif label.startswith("잘못된"):
                cells.append(f"{s['false_confirm_due']} / {s['false_confirm_amount']}")
            elif label.startswith("틀린"):
                cells.append(f"{s['wrong_value_due']} / {s['wrong_value_amount']}")
            elif label.startswith("놓침"):
                cells.append(f"{s['missed_due']} / {s['missed_amount']}")
            elif label.startswith("인용"):
                cells.append(str(sum(s["quote_rejections"].values())))
            else:
                cells.append(f"{s['avg_input_tokens']} / {s['avg_output_tokens']}")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def langsmith_log(mode: str, splits: list[str]) -> None:
    """LangSmith 키가 있을 때만: 데이터셋 올리고(없으면 생성) evaluate로 실험 기록."""
    from langsmith import Client, evaluate

    client = Client()
    for split in splits:
        name = f"yaksokssi-refund-replies-{split}"
        if not client.has_dataset(dataset_name=name):
            ds = client.create_dataset(name, description="가상 업체 환불 답변 (S17)")
            client.create_examples(
                dataset_id=ds.id,
                inputs=[
                    {k: c[k] for k in ("reply_id", "text", "message_date", "previous_reply_id")}
                    for c in load(split)
                ],
                outputs=[c["expected"] for c in load(split)],
            )

        def target(inputs: dict) -> dict:
            r = run_case({**inputs, "category": ""}, mode)
            return {
                "due_on": r.due_on.isoformat() if r.due_on else None,
                "basis": r.due_basis.value,
                "amount": r.candidate.amount,
                "is_correction": r.is_correction,
            }

        def date_ok(outputs: dict, reference_outputs: dict) -> bool:
            return (outputs["due_on"], outputs["basis"]) == (
                reference_outputs["due_on"],
                reference_outputs["basis"],
            )

        def amount_ok(outputs: dict, reference_outputs: dict) -> bool:
            return outputs["amount"] == reference_outputs["amount"]

        def no_false_confirm(outputs: dict, reference_outputs: dict) -> bool:
            return not any(
                reference_outputs[k] is None and outputs[k] is not None
                for k in ("due_on", "amount")
            )

        evaluate(
            target,
            data=name,
            evaluators=[date_ok, amount_ok, no_false_confirm],
            experiment_prefix=f"refund-extract-{mode}",
            max_concurrency=1,
        )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows cp949 콘솔에서도 표가 깨지지 않게
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live", "adversarial"], default="mock")
    ap.add_argument("--split", choices=[*SPLITS, "all"], default="all")
    ap.add_argument(
        "--langsmith",
        action="store_true",
        help="LANGSMITH_API_KEY가 있으면 데이터셋 업로드 · 실험 기록",
    )
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    s = get_settings()
    if args.mode == "live" and not s.openai_api_key:
        print("live 모드는 OPENAI_API_KEY가 필요합니다. 건너뜁니다.", file=sys.stderr)
        return 2
    splits = list(SPLITS) if args.split == "all" else [args.split]
    model = s.refund_extract_model or s.openai_model
    if args.mode == "adversarial":
        cases = [c for sp in splits for c in load(sp)]
        per_split = {
            st: [score(c, run_case(c, "live", AdversarialModel(st))) for c in cases]
            for st in STRATEGIES
        }
    else:
        per_split = {sp: [score(c, run_case(c, args.mode)) for c in load(sp)] for sp in splits}
    summaries = {sp: summarize(rows) for sp, rows in per_split.items()}
    report = {
        "mode": args.mode,
        "model": model if args.mode == "live" else None,
        "summary": summaries,
        "cases": per_split,
    }
    out = args.out or RESULTS / f"refund_extract_{args.mode}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(table(args.mode, model, summaries))
    print(f"\n결과 JSON: {out.relative_to(ROOT_DIR)}")
    for sp, rows in per_split.items():
        for x in rows:
            if x["due"] != "ok" or x["amount"] != "ok" or not x["correction_ok"]:
                print(
                    f"- [{sp}] {x['reply_id']} 기한={x['due']} 금액={x['amount']} "
                    f"정정={'ok' if x['correction_ok'] else 'x'} got={x['got']}"
                )

    if args.langsmith:
        if os.environ.get("LANGSMITH_API_KEY"):
            langsmith_log(args.mode, splits)
            print("LangSmith: 데이터셋 · 실험 기록 완료")
        else:
            print("LangSmith: LANGSMITH_API_KEY 없음 → 건너뜀")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

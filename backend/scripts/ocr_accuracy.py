"""한글 계약서 OCR 정확도 평가 하네스.

- 기준 자료: `backend/tests/fixtures/ocr/samples.json` — **합성(가짜) 한글 계약서** 3종.
  실제 사용자 계약서가 아니며, 결과를 실제 OCR 성능으로 주장하지 않는다.
- 지표: 원문 CER(문자 오류율, Levenshtein / 기준 길이), 필드별 정확 일치(exact match).
- 엔진:
  - `rule_text`(기본): 텍스트층만 규칙 추출. 실제 OCR 미실행(`real_ocr_executed=false`).
  - `paddleocr`: 설치되어 있으면 합성 계약서를 이미지로 렌더링해 로컬 OCR 실행(실측).
    미설치면 `not_run`으로 정직하게 표시한다.
  - `openai_vision`: `--live --yes-cost`와 OPENAI_API_KEY가 있을 때만 실제 호출(비용 발생).
    그전에는 `not_run` (호출 안 함).

실행 예:
    cd backend
    uv run python scripts/ocr_accuracy.py --engine rule_text --out /path/report.json
    uv run python scripts/ocr_accuracy.py --engine paddleocr
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.p0b.ocr_guard import FIELD_PATHS, dotted_get  # noqa: E402
from app.passes import ocr  # noqa: E402

DEFAULT_SAMPLES = ROOT / "tests" / "fixtures" / "ocr" / "samples.json"
FONT_CANDIDATES = (
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)


def normalize_text(text: str) -> str:
    """공백·줄바꿈을 한 칸으로 접는다 (레이아웃 차이로 CER이 흔들리지 않게)."""
    return " ".join((text or "").split())


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost))
        prev = cur
    return prev[-1]


def cer(ref: str, hyp: str) -> float:
    """문자 오류율 = 편집 거리 / 기준 문자열 길이 (0에 가까울수록 좋음)."""
    r, h = normalize_text(ref), normalize_text(hyp)
    if not r:
        return 0.0 if not h else 1.0
    return round(edit_distance(r, h) / len(r), 6)


def field_exact_match(gold: dict[str, Any], extracted: dict[str, Any]) -> dict[str, Any]:
    """gold_fields의 각 경로가 추출 필드와 정확히 같은지 본다(숫자는 정수 비교)."""
    per_field: dict[str, bool] = {}
    for path in FIELD_PATHS:
        if path not in (gold or {}):
            continue
        want = gold[path]
        got = dotted_get(extracted or {}, path)
        if isinstance(want, (int, float)) and not isinstance(want, bool):
            ok = (
                got is not None
                and not isinstance(got, bool)
                and got == want
                and float(got) == float(want)
            )
        elif want is None:
            ok = got in (None, "")
        else:
            ok = str(got).strip() == str(want).strip() if got is not None else False
        per_field[path] = bool(ok)
    total = len(per_field)
    matched = sum(1 for v in per_field.values() if v)
    return {
        "matched": matched,
        "total": total,
        "accuracy": round(matched / total, 4) if total else 0.0,
        "per_field": per_field,
    }


def _font_path() -> str | None:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def render_text_png(text: str, *, width: int = 1000, font_size: int = 22) -> bytes:
    """합성 계약서 텍스트를 흰 종이 PNG로 렌더링한다 (실제 OCR 엔진 측정용)."""
    from PIL import Image, ImageDraw, ImageFont

    font_file = _font_path()
    if not font_file:
        raise RuntimeError("한글 폰트를 찾지 못했어요 (Noto Sans CJK KR 필요)")
    font = ImageFont.truetype(font_file, font_size)
    lines: list[str] = []
    for raw in text.splitlines():
        # 긴 줄은 대략 접는다
        chunk = raw
        while len(chunk) > 42:
            lines.append(chunk[:42])
            chunk = chunk[42:]
        lines.append(chunk)
    line_h = int(font_size * 1.6)
    height = max(120, line_h * len(lines) + 60)
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 30
    for line in lines:
        draw.text((30, y), line, fill=(20, 20, 20), font=font)
        y += line_h
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def load_samples(path: Path | str | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_SAMPLES
    return json.loads(p.read_text(encoding="utf-8"))


def evaluate(
    engine: str = "rule_text",
    *,
    samples_path: Path | str | None = None,
    live: bool = False,
    yes_cost: bool = False,
    api_key: str | None = None,
    model: str = "gpt-6-luna",
) -> dict[str, Any]:
    data = load_samples(samples_path)
    samples = data.get("samples") or []
    results: list[dict[str, Any]] = []
    real_executed = False
    mode = {
        "rule_text": "sample_text_extraction_rule_stub",
        "paddleocr": "local_ocr_on_synthetic_image",
        "openai_vision": "external_vision_on_synthetic_image",
    }.get(engine, engine)

    paddle = None
    vision = None
    not_run_reason: str | None = None
    if engine == "paddleocr":
        paddle = ocr.PaddleOcrParser()
        if not paddle.available():
            not_run_reason = paddle.install_hint
    elif engine == "openai_vision":
        key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        if not live or not yes_cost:
            not_run_reason = "--live --yes-cost 옵션이 없어 실제 Vision 호출을 하지 않았어요"
        elif not key:
            not_run_reason = "OPENAI_API_KEY가 없어 호출하지 않았어요"
        else:
            vision = ocr.OpenAIVisionParser(key, model)
    elif engine != "rule_text":
        raise ValueError(f"모르는 엔진: {engine}")

    for sample in samples:
        base = {
            "sample_id": sample.get("sample_id"),
            "title": sample.get("title"),
            "synthetic": bool(sample.get("synthetic", True)),
            "ocr_executed": False,
        }
        if engine == "rule_text":
            extracted, warnings = ocr.extract_fields(sample["text"])
            hyp = sample["text"]  # 같은 텍스트를 그대로 사용 (CER 0은 당연, OCR 성능 아님)
            ocr_executed = False
            warnings_out = warnings
        else:
            if not_run_reason:
                results.append(
                    {
                        **base,
                        "status": "not_run",
                        "reason": not_run_reason,
                        "text_cer": None,
                        "field_exact": None,
                    }
                )
                continue
            try:
                png = render_text_png(sample["text"])
            except Exception as e:
                results.append(
                    {
                        **base,
                        "status": "not_run",
                        "reason": f"렌더링 불가: {e}",
                        "text_cer": None,
                        "field_exact": None,
                    }
                )
                continue
            parsed = (paddle or vision).parse(png, "image/png", f"{sample.get('sample_id')}.png")
            if parsed.ocr_status != ocr.OCR_RECOGNIZED:
                detail = "; ".join(parsed.warnings)[:200]
                results.append(
                    {
                        **base,
                        "status": "not_run",
                        "reason": f"OCR 미실행/실패 ({parsed.ocr_status}): {detail}",
                        "text_cer": None,
                        "field_exact": None,
                    }
                )
                continue
            extracted, hyp = parsed.fields, parsed.text
            ocr_executed = True
            real_executed = True
            warnings_out = parsed.warnings

        text_cer = cer(sample["text"], hyp)
        field_score = field_exact_match(sample.get("gold_fields") or {}, extracted)
        results.append(
            {
                **base,
                "status": "ok",
                "ocr_executed": ocr_executed,
                "text_cer": text_cer,
                "field_exact": field_score,
                "warnings": warnings_out,
            }
        )

    ran = [r for r in results if r["status"] == "ok"]
    cers = [r["text_cer"] for r in ran if r.get("text_cer") is not None]
    matched = sum(r["field_exact"]["matched"] for r in ran)
    total = sum(r["field_exact"]["total"] for r in ran)
    return {
        "harness": "ocr_accuracy",
        "version": 1,
        "engine": engine,
        "mode": mode,
        "sample_source": str(Path(samples_path) if samples_path else DEFAULT_SAMPLES),
        "sample_kind": "synthetic_ko_contract_samples",
        "samples_synthetic": bool(data.get("synthetic", True)),
        "real_ocr_executed": real_executed,
        "measured": real_executed,
        "note": "합성 샘플 기준 측정이다. real_ocr_executed=false면 실제 OCR 성능 수치가 아니라 "
        "규칙 추출/샘플 기준선일 뿐이다.",
        "summary": {
            "samples": len(samples),
            "ran": len(ran),
            "not_run": len(samples) - len(ran),
            "text_cer_mean": round(sum(cers) / len(cers), 6) if cers else None,
            "field_exact_matched": matched,
            "field_exact_total": total,
            "field_exact_accuracy": round(matched / total, 4) if total else None,
        },
        "samples": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="한글 계약서 OCR 정확도 평가 하네스 (합성 샘플)")
    ap.add_argument(
        "--engine", choices=["rule_text", "paddleocr", "openai_vision"], default="rule_text"
    )
    ap.add_argument("--samples", default=None)
    ap.add_argument("--live", action="store_true", help="실제 OCR/Vision 호출 (openai_vision)")
    ap.add_argument("--yes-cost", action="store_true", help="유료 호출 비용을 승인")
    ap.add_argument("--model", default="gpt-6-luna")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    report = evaluate(
        args.engine,
        samples_path=args.samples,
        live=args.live,
        yes_cost=args.yes_cost,
        model=args.model,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

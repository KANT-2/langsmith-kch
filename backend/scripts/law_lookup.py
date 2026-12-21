"""국가법령정보 조문 조회 CLI — 기준일에 유효한 판본만 근거로 돌려준다.

PowerShell (backend 폴더, .env에 LAW_API_OC=... 가 있을 때):
    uv run --env-file ..\\.env python scripts/law_lookup.py `
        --law "할부거래에 관한 법률" --article 제16조 --as-of 2026-12-21
    uv run python scripts/law_lookup.py --help

종료 코드: 0 = 법령 API 원문(기준일 유효) / 3 = API 실패, 확인해 둔 사본으로 대체 /
           4 = 유효 근거 없음(요청서 인용 차단 대상) / 2 = 인자 오류
OC 값은 출력하지 않는다.
"""

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="law_lookup",
        description="국가법령정보 조문을 기준일 유효 판본으로 조회 (OC: 환경변수 LAW_API_OC).",
    )
    ap.add_argument("--law", required=True, help='법령명 정식 이름, 예: "할부거래에 관한 법률"')
    ap.add_argument("--article", required=True, help="조, 예: 제16조 또는 제5조의2")
    ap.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=date.today(),
        help="적용 기준일 YYYY-MM-DD (기본 오늘)",
    )
    ap.add_argument("--out", type=Path, help="결과 JSON 저장 경로")
    args = ap.parse_args(argv)
    from app.rag import law_api

    oc = os.environ.get("LAW_API_OC", "")
    out = law_api.fetch_article(args.law, args.article, as_of=args.as_of, oc=oc)
    ev = out["evidence"]
    report = {
        "law": args.law,
        "article": args.article,
        "as_of": args.as_of.isoformat(),
        "oc_configured": bool(oc),
        "verification": ev["verification"],
        "origin": ev["origin"],
        "effective_date": ev["effective_date"],
        "law_id": ev["law_id"],
        "fallback": out["fallback"],
        "reason": out["reason"],
        "text": ev["text"][:2000],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    if ev["verification"] == "api_verified":
        return 0
    if ev["verification"] == "corpus_fallback":
        return 3
    return 4


if __name__ == "__main__":
    raise SystemExit(main())

"""GPT-6 Luna Vision 지원 여부 probe 스크립트.

기본은 dry-run이다. 네트워크를 타지 않고 필요한 키/모델/요청 모양만 보여 주며 상태는
`unverified`다. 실제 호출은 OPENAI_API_KEY가 있고 `--live`를 줬을 때만 한다(미세 과금 가능).

    cd backend
    uv run python scripts/ocr_vision_probe.py                # dry-run, unverified
    uv run python scripts/ocr_vision_probe.py --live         # 실제 확인 (키 있을 때만)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.passes.vision_probe import probe_vision  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GPT-6 Luna Vision capability probe")
    ap.add_argument("--live", action="store_true", help="실제 OpenAI API 호출 (키 필요)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--api-key", default=None, help="테스트용. 보통 OPENAI_API_KEY 환경변수를 쓴다")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    settings = get_settings()
    key = (
        args.api_key
        if args.api_key is not None
        else (settings.openai_api_key or os.environ.get("OPENAI_API_KEY", ""))
    )
    model = args.model or settings.openai_vision_model
    result = probe_vision(key, model, live=args.live)
    # 키 값은 절대 출력하지 않는다
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""승인 유효기간(24시간) 화면 검사용 서버. 제품 코드는 그대로 두고 승인 시계만 옮긴다 (로컬 전용).

cd backend && CLOCK_FILE=/tmp/clock uv run python ../frontend/e2e/approval_clock_server.py 18106
CLOCK_FILE에 적힌 초만큼 서버의 승인 시계를 앞으로 돌린다. 없으면 0.
"""

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.getcwd())

import uvicorn  # noqa: E402

from app.approval import service  # noqa: E402
from app.main import app  # noqa: E402

CLOCK = Path(os.environ["CLOCK_FILE"])


def shifted() -> datetime:
    text = CLOCK.read_text().strip() if CLOCK.exists() else ""
    return datetime.now(UTC) + timedelta(seconds=float(text or 0))


service.set_approval_clock(shifted)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")

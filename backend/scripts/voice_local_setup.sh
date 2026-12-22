#!/usr/bin/env bash
# 떼돈 무료 로컬 음성 설치 (macOS·Linux)
set -euo pipefail
cd "$(dirname "$0")/.."
export VOICE_MODEL_CACHE="${VOICE_MODEL_CACHE:-$HOME/.cache/ttedon-voice}"
uv pip install -r requirements-voice-local.txt
uv pip install silero-vad || true   # 선택: 없으면 음량 VAD로 대체
if [[ "${1:-}" == "--check" ]]; then
  exec uv run python scripts/voice_local_setup.py --check --cache-dir "$VOICE_MODEL_CACHE"
fi
uv run python scripts/voice_local_setup.py --download --cache-dir "$VOICE_MODEL_CACHE"
uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local

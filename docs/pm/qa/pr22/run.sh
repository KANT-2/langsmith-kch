#!/usr/bin/env bash
set -euo pipefail
scriptdir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo=${QA_REPO:?Set checkout path}; python=${QA_PYTHON:-python}
export OPENAI_API_KEY='' LANGSMITH_API_KEY='' LANGCHAIN_API_KEY='' ANTHROPIC_API_KEY='' LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false DATABASE_URL='' ALLOW_INCOMPLETE_APPROVAL=false STUB_STEP_DELAY_S=0 CORS_ORIGINS='["http://127.0.0.1:3971"]' NEXT_PUBLIC_API_URL=http://127.0.0.1:8971 NEXT_TELEMETRY_DISABLED=1 FIXTURES_DIR="$repo/backend/tests/fixtures" PYTHONPATH="$repo/backend"; "$python" -m uvicorn app.main:app --host 127.0.0.1 --port 8971 >"${TMPDIR:-/tmp}/pr22-api.log" 2>&1 & a=$!; cd "$repo/frontend"; npm run dev -- --hostname 127.0.0.1 --port 3971 >"${TMPDIR:-/tmp}/pr22-web.log" 2>&1 & f=$!; trap 'kill "$a" "$f" 2>/dev/null || true' EXIT
for i in {1..30}; do if curl --noproxy '*' -fs http://127.0.0.1:8971/health >/dev/null && curl --noproxy '*' -fs http://127.0.0.1:3971 >/dev/null; then ready=1; break; fi; sleep 1; done
test "${ready:-0}" = 1; kill -0 "$a" "$f"; node "$scriptdir/pr22-local.mjs"

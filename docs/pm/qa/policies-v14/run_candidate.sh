#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
candidate=${1:?Pass a clean temporary worktree}
test -f "$candidate/.git" || { echo "Refusing to patch a primary checkout" >&2; exit 2; }
test -z "$(git -C "$candidate" status --porcelain)" || { echo "Temporary worktree must be clean" >&2; exit 2; }
git -C "$candidate" merge-base --is-ancestor e96154638de54820c9894668783e714cf133f1e7 HEAD
git -C "$candidate" merge-base --is-ancestor 9a5dd063d0b67bfeeabb3e924a863e14679d8a57 HEAD
manifest=docs/pm/expected_cases_v1_4.json
before=$(git -C "$candidate" hash-object "$manifest")
git -C "$candidate" apply --check "$here/candidate.patch"
git -C "$candidate" apply "$here/candidate.patch"
test "$before" = "$(git -C "$candidate" hash-object "$manifest")"
cd "$candidate/backend"
export OPENAI_API_KEY="" ANTHROPIC_API_KEY="" LANGSMITH_API_KEY="" LANGCHAIN_API_KEY="" LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
unset ALL_PROXY all_proxy HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
if [[ -n ${QA_PYTHON:-} ]]; then command=("$QA_PYTHON"); else uv sync --frozen; command=(uv run python); fi
"${command[@]}" -m pytest -q -p no:cacheprovider tests/test_pm_policies_v14_candidate.py tests/test_personal_policy_p04_p06.py tests/test_store_interface.py

# PR #22 local browser acceptance
Run from an isolated checkout containing the chosen PR #22 UI and compatible FastAPI routes. Validated at 8d260b76b2d622a4b5c06a5cb68d81479b38d517. The backend is the repo's keyless, deterministic, in-memory path; the browser really calls it over HTTP. No mocked responses, database persistence, model access, or hosted validation.

Prerequisites: Node 24+, Python backend dependencies, curl, unused loopback ports 3971 and 8971, and frontend dependencies already installed (`npm ci` in frontend).

```sh
cd docs/pm/qa/pr22
npm ci
npx playwright install chromium
QA_REPO="$(git rev-parse --show-toplevel)" QA_PYTHON=/absolute/path/to/venv/bin/python bash run.sh
```

On Linux where the browser download CDN is unavailable, use `QA_BUNDLED_CHROMIUM=1` with the lockfile's bundled Chromium. Any assertion failure is non-zero. Final JSON records the real HTTP status, same-session outbox count, viewport checks and keyboard behavior. The runner verifies the expected blocked approval, not an end-to-end successful external send or exhaustive accessibility.

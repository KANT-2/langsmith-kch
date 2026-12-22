# v1.4 local acceptance evidence

These records are isolated local evidence, not hosted, live-provider, or release acceptance. Both TCP runs used the same pinned team revisions; their graph file hashes differ because only the bridge run applies the proposal in `apply_notice_integration.py`.

- `tcp_original.json`: actual localhost HTTP/SSE without the PM graph patch.
- `tcp_bridge.json`: actual localhost HTTP/SSE with the PM bridge to #20. Rules-based classifier, real #15/#23 validation, scripted model responses, memory store. No external sends or paid calls were performed; a missing effect counter is not represented as an observed zero.
- `playwright_pr22.json`: actual #22 UI on localhost and an actual local keyless API; targeted keyboard, approval and three viewport checks, not exhaustive accessibility.
- `holdout_probe.json`: public case summaries used only as unrelated-agreement negative controls. No original contract/notice binding or entitlement was inferred. `holdout_overlap.json` is a source/event and lexical check, not manual semantic review.
- The backend suite in the patched temporary checkout was 1,178 passed + 59 subtests. The PM manifest suite was 61 passed. Postgres tests are opt-in; no production-wired Postgres adapter or disposable local server was available. With neither configured: 3 skipped; required mode exits nonzero.

Run commands (use the disposable candidate checkout and backend interpreter):
```sh
python docs/pm/api_acceptance_v14.py --backend /path/to/candidate/backend
python docs/pm/holdout_probe_v14.py --backend /path/to/candidate/backend
python docs/pm/holdout_guard.py docs/pm/independent_holdout_sources_v1_4.json /path/to/candidate/backend/tests/fixtures/personal/public_notices.json --legacy-public-notices
python -m pytest -q docs/pm/qa/postgres/test_postgres_acceptance.py
```

The TCP matrix exits nonzero for observed failures and separately marks blocked cases. It never adds partial checks or holdout observations to the Stub denominator.

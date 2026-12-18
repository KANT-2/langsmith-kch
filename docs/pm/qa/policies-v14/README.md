# v1.4 P01–P07 isolated policy candidate

Apply only in a clean temporary integration worktree. The 93-case manifest and safety inventory are unchanged. Run `QA_PYTHON=/path/to/venv/bin/python bash docs/pm/qa/policies-v14/run_candidate.sh /path/to/worktree`.

Input refs: main `6676459`, #20 `9a5dd06`, #23 writer delta `5d8bdb2` over main (includes #15), #22 UI delta `8d260b7`, #21 `037703e`, #28 `e961546` (contains #25 `a891c16`). Reuse the prior pinned merge recipe, substituting #28 for #25 and omitting `apply_notice_integration.py`. Do not merge writer branches in full: the old stub was removed.

- P01: facts-only HOLD without trusted citations. No writer invocation or approval. The upstream resolver must check provenance and relevance before returning evidence.
- P02: server-confirmed corrections linked to the same agreement precede normal text deduplication. Exact correction replay is separate. Old pending drafts are invalidated before reevaluation.
- P03: only verified contract, reservation or usage evidence can trigger ACTION; contradictions and unknowns HOLD.
- P04–P06: same-cycle suppression covers D0 payment checks; confirmed tone only, no reopening a declined cycle; verified repayment conflict reopens review without crediting unverified funds.
- P07: incomplete HTTP approvals blocked even in demo config, stale version rejected, latest approval replay produces one simulated item. No external transport.

Backend base with #28: 1,181 passed + 59 subtests. Separate candidate P01–P07/#28 checks with synthetic reviewed evidence: 19 passed + 3 subtests. Full strict candidate vs unchanged legacy tests: 1,135 passed, 62 failed, 62 subtests passed. Failures include legacy draft-without-citations, text-only suspension and permissive approval setups. None is waived. Trusted retrieval and impact adapters are not connected to team runtime. No PostgreSQL acceptance or release clearance.

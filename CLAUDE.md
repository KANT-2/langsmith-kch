# Team development rules (proposal)
- Follow README and the approved product contracts. Keep roles and existing S scenario ownership.
- PM owns policy, scenario expectations and evaluation; tech lead owns shared schemas, API, graph integration, CI/deployment; data/domain owns sources and evidence; UX/UI owns screens and writer. Coordinate changes crossing these boundaries first.
- Never push directly to main or merge without team review and successful required checks. Keep changes small and grouped by purpose; do not rewrite teammates' branches.
- Preserve existing schemas and version public contracts deliberately. Shared schema changes require the tech lead and all affected role owners to review.
- Use fixtures with synthetic identifiers. Never commit API keys, session cookies, real names or contacts, raw private messages or sensitive traces.
- No actual external delivery. Only mock outbox after explicit approval, authorization and current snapshot recheck; concurrent approvals must be idempotent.
- Do not claim completion from mock data, placeholder adapters, static validation or CI alone. Record mode, fixture/version, exact commit, tests, real Run ID if available, failures and blockers. Do not fabricate results.
- Every PR identifies relevant S scenarios, acceptance checks, boundaries and dependency work. Update the individual work log; preserve team database properties.

## Release verification (v1.5)
- Preserve the 93 acceptance expectations and 38 mandatory safety cases. Report blocked, failed, unexecuted and passed separately; do not infer unobserved decisions or effects.
- Record the exact integration SHA and distinguish unit, stub, TCP, browser and LIVE evidence. A green CI is not release approval.
- Keep S16 on the roadmap and S17 conditional. Exclude #36 and keep #65 outside the submission scope unless separately approved.
- Unknown notice sources must not be treated as official. Confirmed preferences and verified evidence govern actions; paid calls require explicit approval.
- Keep draft integration branches separate from main; obtain PM approval before release or deployment.

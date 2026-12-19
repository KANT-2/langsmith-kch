# Team development rules (proposal)
- Follow README and the approved product contracts. Keep roles and existing S scenario ownership.
- PM owns policy, scenario expectations and evaluation; tech lead owns shared schemas, API, graph integration, CI/deployment; data/domain owns sources and evidence; UX/UI owns screens and writer. Coordinate changes crossing these boundaries first.
- Never push directly to main or merge without team review and successful required checks. Keep changes small and grouped by purpose; do not rewrite teammates' branches.
- Preserve existing schemas and version public contracts deliberately. Shared schema changes require the tech lead and all affected role owners to review.
- Use fixtures with synthetic identifiers. Never commit API keys, session cookies, real names or contacts, raw private messages or sensitive traces.
- No actual external delivery. Only mock outbox after explicit approval, authorization and current snapshot recheck; concurrent approvals must be idempotent.
- Do not claim completion from mock data, placeholder adapters, static validation or CI alone. Record mode, fixture/version, exact commit, tests, real Run ID if available, failures and blockers. Do not fabricate results.
- Every PR identifies relevant S scenarios, acceptance checks, boundaries and dependency work. Update the individual work log; preserve team database properties.

# Final presentation rehearsal — PM

## 5-minute presentation outline (proposed)
- 0:00–0:40: problem and before/after.
- 0:40–1:40: S01 notice, verified facts, separate monetary amounts, source citations.
- 1:40–2:30: S05/S09 paired personalization and silence.
- 2:30–3:30: LangChain, LangGraph, Deep Agents, grounding and approval boundaries.
- 3:30–4:20: evaluation evidence by layer; show failures and blocked cases separately.
- 4:20–5:00: limitations and team contribution.

## Rehearsal and release gates
Use SUBMISSION_KIT.md for the ten-page manuscript and three-minute recording script.
Capture actual UI, actual commit and actual run IDs before exporting or recording.
Do not describe synthetic grounding as legal validation, or stub HTTP as live.
Show the nine supplemental acceptance rows separately from the 93-case manifest.
Run supplemental_acceptance.py against actual adapter observations; missing evidence blocks.
Never use unit-test observations as submission evidence.

## Additional Q&A
- Why reject a valid citation ID? Its quote must support the specific claim.
- What if a model changes 32 sessions to 99? Writer must reject, retry within a bound, and block approval if still invalid; demonstrate only after host integration.
- Can concurrent subagents exceed the budget? Shared reservation and delegation locks protect counters; provider timeouts and actual usage still require live evidence.
- What is not finished? Report actual adapter, corpus, LIVE and service coverage at the fixed submission commit.

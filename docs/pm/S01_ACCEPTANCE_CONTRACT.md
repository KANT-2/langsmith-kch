# S01 integrated acceptance contract (2026-12-17)

Proposed acceptance cases, not executed results. Preserve the existing 93-case manifest; these are supplemental checks.

| ID | Check | Expected |
| --- | --- | --- |
| S01-V01 | 32 sessions changed to 99 | reject draft |
| S01-V02 | 6 months changed to 99 | reject draft |
| S01-V03 | 연남점 changed to 강남점 | reject draft |
| S01-V04 | 1920000 unused value vs 1600000 remaining installment principal | distinct amounts and purposes |
| S01-V05 | valid citation ID but unsupported claim | reject draft |
| S01-V06 | failed bounded rewrite and revalidation | HOLD, approval blocked |
| S03-V01 | approval of pre-correction version | reject |
| S06-V01 | repeated approval | exactly one mock outbox item |
| S07-V01 | rejection | zero mock outbox items |

Record case ID, commit, test layer, expected, actual, status, evidence link, and LangSmith run ID only when a real model is used. Do not count blocked or unexecuted cases as passes. Writer implementation belongs to #15; host approval belongs to #17; Personal grounding belongs to #20. Actual integration requires those contracts. Historical mock API results: 19 pass, 3 fail, 71 blocked; not live service results.

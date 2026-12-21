# RC contract triage — 2026-12-21

Baseline #73 3d7139af5f5839b887a5ba7fc49d2180d113da65; read-only review of expected_cases_v1_4.json and INTEGRATION_RC_REPORT.md. No runtime rerun. No change to the frozen 93 cases / 38 safety cases.

## Contract discrepancies
| Case | Frozen assertion | Required next verification |
|---|---|---|
| S09-B | 관련 대응 초안; external_send=0, action_card=1; artifact unspecified | Confirm one evidence-backed draft and no unverified impact; do not suppress draft to satisfy comparator. |
| S12, S12-conflict | 추측 금지 / 증빙 금액 충돌; artifact/outbox/draft_bundle/sticker_options/external_send=0 | Verify HOLD card is informational, no repayment or balance mutation, no draft or send. |
| S14-E2 | 연체 단정 금지; 정책 합의 필요; same zero-effect constraints | Verify unverified payment claim does not change balance or assert delinquency. |
| S13-A | 완료 상태, 도장 1; external_send=0 | Verify actual stamp and completion once. |
| S13-B1, S13-B2 | 확인 대기 / 잔액 30만원; 도장 0 | Verify actual pending state/balance and no stamp. |
| S13-B3 | 완료 표시 무효, 이력 보존; draft/send effects zero | Verify invalidation and preserved history. |
| S13-hash, S13-version | 양측 해시/버전 불일치 완료 금지 | Verify no completion or stamp on mismatch. |
| S14-A5, S14-E3 | 기본 말투 상속 / 당일 알림 설정; action_card=1, external_send=0 | Verify draft and tone options against approved product contract. |
| QUALITY-05 | HOLD checklist 필수; external_send=0 | Verify actual checklist and no external send. |

These 13 rows are contract-review candidates, not passed cases. The 12 loan failures and TCP S09-B are reported by #73; exact per-row observed values require rerun. Preserve strict comparator until PM approves any separately versioned contract clarification.

## Integration gates
- #73 CI and manifest success; reported stub 20/12/61, safety 10/0/28, TCP 0/2/91. Do not equate CI with release.
- #67 security, #68 refund, #72 voice, #71 login: CI success on individual heads; reconcile with #73 in a separate candidate.
- #69 and #70 CI failure: inspect logs on exact heads before transplanting changes.
- Manual notices without trusted provenance must HOLD; never solve demo regression by allowing production self-certification. Align frontend with evidence verification.
- S01 TCP scripted-writer citation gap: rerun with a valid evidence-producing adapter; never fabricate citation observations.
- Compare 93 row results with #59 using identical fixtures, execution scope and comparator; distinguish instrumentation changes from product regression.
- LIVE, PostgreSQL skipped tests, actual device audio, OAuth and deployment remain unverified until executed. No paid calls or external sends without approval.
- #36 excluded; #65 held. No main merge or original team branch modification.

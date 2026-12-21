# 심사 장면 실행 기록 — `941f5dd`

- commit: 941f5ddca14b5b6019f88c05e0b9199f2397fb5c
- working_tree_dirty: False
- ran_at: 2026-12-21T03:24:30+00:00
- python: 3.12.3
- os: Linux-6.18.44-fc-v3140-x86_64-with-glibc2.39
- mode: rule (OPENAI_API_KEY 없음)
- langsmith: off (키 없음, trace 링크 없음)
- embedder: 없음 (BM25만, Dense 미사용)
- allow_incomplete_approval: False
- send: 모의 발송함(outbox)만. 실제 문자·메일·전화 없음

| 장면 | 기대 | 실제 | 결과 |
|---|---|---|---|
| S1 정상 ACTION (사용자 A 폐업 공지) | ACTION, 카드사·센터 요청서 2건, 둘 다 원문 확인된 인용 있음 | ACTION ['closure_with_remaining'], 요청서 ['business', 'card_company'] | **pass** |
| S2 같은 공지 중복 → SILENT | 두 번째는 SILENT·요청서 0건, 첫 사건의 대기 요청서 2건 유지·승인 가능 | 두 번째 SILENT ['duplicate_notice'] 요청서 0건, 첫 사건 대기 요청서 2건, 첫 요청서 승인 200 | **pass** |
| S3 근거 부족 → HOLD (코퍼스 없음 / 소문만) | a: HOLD citation_not_verified, 요청서 0건 · b: HOLD | a: HOLD ['citation_not_verified'] 요청서 0건 · b: HOLD ['classification_uncertain'] | **pass** |
| S4 같은 공지, 다른 사용자 상태 → 다른 결과 | A: ACTION 카드사+센터 · B: ACTION 센터만(카드 경로 제외) · D: SILENT | pass-a: ACTION ['business', 'card_company']; pass-b: ACTION ['business']; pass-d: SILENT [] | **pass** |
| S5 정정 후 기존 초안 승인 차단 | 정정 뒤 옛 요청서 승인 → 409, 모의 발송 0건 | 정정 사건 HOLD ['classification_uncertain', 'correction_received']; 옛 요청서 승인 409 stale; 모의 발송 0건 | **pass** |
| S6 승인 중복 → 모의 발송 1건 / 거절 → 0건 | 승인 2번에도 모의 발송 1건, 거절한 요청서는 발송 0건·이후 승인 409 | 승인 200/200, 모의 발송 1건, 거절 200, 거절 후 승인 409; 기록 mock_sent 1건 | **pass** |
| S7 환불 수령 취소 후 잔액 복구 | 제출 범위에 넣을 경우에만: 수령 취소 → 잔액·회차 재계산 | 회차별 수령 원장(#36)은 이번 제출에서 보류해 실행하지 않음 (H9 예정일 확인은 S8) | **not_run** |
| S8 H9 환불 예정일 경과 확인 → 일부 환불 | 예정일 다음 날 확인 요청 1건(중복 0), 일부 환불은 해결 완료 아님, N29 알림·N28 정리 | 예정일 당일 0건, 다음 날 1건, 다시 돌려도 0건; 일부 환불 1,000,000원·남은 920,000원, 해결 완료 False; 알림 ['N20', 'N29'] | **pass** |
| S9 차용 상환일 D-3 능동 판단 (알림 켬 / 끔) | 알림 켠 약속은 D-3에 ACTION(문구 준비), 끈 약속은 D-3에 없음·D0에 SILENT reminder_off | D-3: {'loan-c72d0c1d8b': ('ACTION', 'deadline_reminder_due')} · D0: {'loan-c72d0c1d8b': ('SILENT', 'not_deadline_yet'), 'loan-dc00011991': ('SILENT', 'reminder_off')} | **pass** |
| DA Deep Agents 교차 검토 (폐업 공지 흐름) | deep_review 노드가 하위 역할에 위임하고 읽기 도구를 호출, 판정은 ACTION 유지 | deep_review 노드가 draft 직전에 연결돼 있음. 키가 없어 실행하지 않음 (처리 기록에 '실행하지 않았어요'만 남음) | **not_run** |

자세한 입력·trace: `scenarios-941f5dd.json`

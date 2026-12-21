# 심사 장면 실행 기록 — `aa1a1e8`

- commit: aa1a1e8474662f3d4c4fe65aa7b0300157ff9b20
- working_tree_dirty: False
- ran_at: 2026-12-21T02:25:06+00:00
- python: 3.12.13
- os: Windows-11-10.0.26300-SP0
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
| S7 환불 수령 취소 후 잔액 복구 | 제출 범위에 넣을 경우에만: 수령 취소 → 잔액·회차 재계산 | 제출 후보(main 기반)에 환불 후속 추적(#36·#50)이 들어 있지 않아 실행하지 않음 | **not_run** |
| DA Deep Agents 사용 위치 확인 (폐업 공지 흐름) | 실제 핵심 작업에 Deep Agents가 도구를 호출하고 trace가 남을 것 | 폐업 공지 그래프(notice_graph)는 LangGraph 노드만 쓰고 Deep Agents 호출이 없음. Deep Agents는 차용 판단 설명(app/loans/explain.py → personal_skill.explain_policy)에만 연결됨. 키가 없어 그 경로도 실행하지 않음 | **blocked** |

자세한 입력·trace: `scenarios-aa1a1e8.json`

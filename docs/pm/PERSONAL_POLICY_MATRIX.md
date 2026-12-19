# Personal 정책 전수 검증 매트릭스 (12/17)

각 행의 테스트는 `tests/test_personal_policy_matrix.py`가 실제로 존재하는지 검사한다. 근거 없는 '완료'는 만들 수 없다.
상태 표기는 다음과 같다.
- **독립 검증**: 이 브랜치의 결정형 테스트로 확인함
- **호스트 필요**: 저장 · 원자성 · 실제 API가 호스트(테크 리드) 담당

| # | 항목 | 상태 | 근거 테스트 |
|---|---|---|---|
| 1 | 개인화 기억 생성 · 조회 · 수정 · 삭제 | 독립 검증 (저장은 호스트) | `test_personal_checklist.py::test_preference_lifecycle` |
| 2 | 확인된 선호 vs 추론된 선호 | 독립 검증 | `test_personal_policy.py::test_unconfirmed_preferences` |
| 3 | 선호 변경 · 충돌 | 독립 검증 | `test_personal_checklist.py::test_changed_preference_does_not_override_earlier_decision_or_approval`, `test_personal_hardening.py::test_profile_conflict_and_invalid_version` |
| 4 | 이전 거절 · 승인 · 응답 기억 | 독립 검증 | `test_personal_policy.py::test_refusal_scope`, `test_personal_contract.py::test_declined_cycle_stays_silent` |
| 5 | 말투 추천 · 기본값 | 독립 검증 | `test_personal_policy.py::test_tone_reason_line`, `test_personal_policy.py::test_reminder_tones` |
| 6 | 알림 설정 · 기한 | 독립 검증 | `test_personal_contract.py::test_off_or_d3_d0` |
| 7 | D-3 · D0 · 기한 경과 | 독립 검증 | `test_personal_policy.py::test_timing`, `test_personal_contract.py::test_d0_no_automatic_claim`, `test_personal_policy_matrix.py::test_overdue_is_silent_never_a_late_reminder` |
| 8 | 같은 사건 반복 알림 차단 | 독립 검증 | `test_personal_policy.py::test_dedup_and_silence` |
| 9 | 의미상 중복 차단 | 독립 검증 | `test_personal_history_completion.py::test_s02_exact_and_semantic_replay`, `test_personal_hardening.py::test_korean_status_synonyms_do_not_hide_amount_changes` |
| 10 | 정정 vs 중복 구분 | 독립 검증 | `test_personal_policy.py::test_correction_precedes_duplicate` |
| 11 | 이전 이벤트 · 순서 불명 | 독립 검증 | `test_personal_fixtures.py::test_event_order`, `test_personal_checklist.py::test_event_arrival_order_older_correction_never_acts`, `test_personal_history_completion.py::test_s15_scope_and_order` |
| 12 | 동시 이벤트 | 독립 검증 (원자적 저장은 호스트) | `test_personal_policy_matrix.py::test_concurrent_identical_events_share_one_identity` |
| 13 | 사용자 · 계약 · 사건 격리 | 독립 검증 | `test_personal_fixtures.py::test_identity_does_not_cross_boundaries`, `test_personal_event_graph.py::test_cross_owner_skips_model`, `test_personal_policy.py::test_owner_mismatch` |
| 14 | 선결제 이용 이력 · 남은 이용권 | 독립 검증 | `test_personal_notice.py::test_s09_impact_branches`, `test_personal_event_graph.py::test_precheck_skips_model` |
| 15 | 차용 원금 · 이자 · 상환 증빙 | 독립 검증 | `test_personal_hardening.py::test_verified_payment_claim_without_balance_cannot_act`, `test_personal_history_completion.py::test_reused_event_identity_and_invalid_interest_value` |
| 16 | 부분 상환 · 잔액 | 독립 검증 | `test_personal_history_completion.py::test_s13_partial_reversed_and_duplicate_evidence` |
| 17 | 상환 완료 · 양측 확인 | 독립 검증 | `test_personal_history_completion.py::test_s13_completion_requires_both_current_confirmations` |
| 18 | 완료 이후 정정 · 증빙 취소 | 독립 검증 | `test_personal_hardening.py::test_repayment_history_and_completed_snapshot`, `test_personal_history_completion.py::test_s13_partial_reversed_and_duplicate_evidence` |
| 19 | 승인 이후 조건 변경 시 무효화 | 독립 검증 (재확인 · 저장은 호스트) | `test_personal_hardening.py::test_approval_all_versions_and_owner` |
| 20 | ACTION · SILENT · HOLD 일관성 | 독립 검증 | `test_personal_checklist.py::test_policy_invariants_hold_for_2000_random_combinations` |
| 21 | 승인 없는 외부 발송 차단 | 독립 검증 (발송함은 호스트) | `test_personal_policy.py::test_hold_has_no_artifact`, `test_personal_entry.py::test_failure_and_ungrounded_results_never_allow_drafts`, `test_personal_policy_matrix.py::test_personal_modules_have_no_transport` |

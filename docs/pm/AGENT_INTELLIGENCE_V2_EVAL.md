# 신규 고도화 평가 — 검증 범위 매핑 (2026-12-22, `feature/v15-agent-intelligence-rc2`)

지시서 §12의 최소 검증 범위 24개를 **실제 실행되는 테스트/증빙**에 1:1로 잇는다. 기대값(`expected_cases_v1_4.json`, sha256 `968692ca…a9a5`)과 필수 안전성 38건은 변경하지 않았고, 93건 관문은 baseline과 같은 48 pass / 25 fail / 20 blocked(회귀 0)이다. 이 표의 테스트는 전부 **규칙 stub·PG16·무키** 실행이며 실제 모델 호출은 없다(LIVE는 07-02·04-03·04-11 외부 대기).

| # | 검증 범위 | 실행 증빙 (파일 → 대표 테스트) | 결과 | 성격 |
|---|---|---|---|---|
| 1 | 동일 공지·다른 사용자 판단 | `tests/test_p0b_decision_and_impact.py::test_decision_lab_paired_fixture_only_changes_one_preference_field`, `/lab` `LabPairs` (320·390·1280) | 통과 | 규칙(결정 함수) |
| 2 | 동일 사용자·조건 하나 변경 | 같은 테스트 `only_changed == ["preference.goal"]`, `N01-control-same` | 통과 | 규칙 |
| 3 | 확인되지 않은 선호 | 같은 테스트 `N01-transfer-confirmed` 오른쪽 `route is None` | 통과 | 규칙 |
| 4 | 사용자 정정 | `tests/test_s03_correction.py`, `tests/test_correction_impact.py`, `tests/test_goal_lifecycle.py` | 통과 | 규칙 |
| 5 | 이전 승인 무효화 | `tests/test_s03_correction.py::test_s03_correction_invalidates_old_approval_at_once_and_stale_check_writes_nothing`, `tests/test_approval_expiry.py::test_reverify_creates_new_approval_version_and_blocks_old_token` | 통과 | 규칙 |
| 6 | 출처 충돌 | `tests/test_source_claims.py`, `tests/test_s09_conflict.py`, `tests/test_s12_amount_conflict.py` | 통과 | 규칙 |
| 7 | 오래된 근거 | `tests/test_p0b_evidence.py::test_expired_effective_until_is_detected_without_changing_draft_or_decision`, `::test_version_change_and_repeal_are_detected` | 통과 | 규칙(실코퍼스) |
| 8 | 법령 적용 시점 차이 | `tests/test_law_api.py`, `tests/test_p0b_evidence.py::test_evidence_api_register_and_status_with_real_corpus` | 통과 | 규칙(실코퍼스) |
| 9 | 위임 범위 초과 | `tests/test_goal_lifecycle.py`(한도·단계 차단), `tests/test_p0b_goal_tools.py::test_approval_bundle_review_is_individual_approval_only` | 통과 | 규칙 |
| 10 | 위임 철회 | `tests/test_goal_lifecycle.py`(pause·cancel·limits), `/lab`·맡긴 일 화면의 기존 통제 | 통과 | 규칙 |
| 11 | 다중 목표 경쟁 | `tests/test_priorities.py`(N05), `tests/test_p0b_goal_tools.py::test_replan_notifications_are_bundled_and_urgent_excluded` | 통과 | 규칙 |
| 12 | 중복 실행 | `tests/test_goal_lifecycle.py` 동시 advance, `tests/test_pg_store.py` 다중 인스턴스 경쟁 | 통과 | 규칙+PG |
| 13 | 잘못된 완료 판정 | `tests/test_qa_1222_goal_counterexamples.py`, `tests/test_goal_lifecycle.py`(금액 미확인 완료 422) | 통과 | 규칙 |
| 14 | 부분 상환 | `tests/test_loan_goal.py::test_partial_then_reschedule_then_complete_then_silent` | 통과 | 규칙 |
| 15 | 부분 환불 | `tests/test_goal_lifecycle.py`(부분 환불 재계획), `tests/test_refund_check.py` | 통과 | 규칙 |
| 16 | 미응답 | `tests/test_goal_follow_ups.py`, `tests/test_goal_eval.py` | 통과 | 규칙 |
| 17 | 재계획 | `tests/test_goal_lifecycle.py`, `tests/test_goal_eval.py`, `tests/test_p0b_goal_tools.py::test_replan_notifications_are_bundled_and_urgent_excluded` | 통과 | 규칙 |
| 18 | 목표 중단 | `tests/test_p0b_goal_tools.py::test_give_up_criteria_amount_threshold_accepts_and_cancels`, `tests/test_goal_lifecycle.py`(cancel) | 통과 | 규칙 |
| 19 | 목표 완료 이후 침묵 | `tests/test_loan_goal.py`(완료 뒤 침묵), `tests/test_goal_lifecycle.py`(completed) | 통과 | 규칙 |
| 20 | 사용자별 데이터 격리 | `tests/test_sec_isolation.py`, `tests/test_session.py`, `tests/test_pg_store.py` | 통과 | 규칙+PG |
| 21 | PostgreSQL 재시작 | `tests/test_pg_store.py`, `tests/test_approval_expiry.py::test_expired_approval_works_on_postgres_store`, 93건 EXEC-02(restart adapter) | 통과 | PG16 |
| 22 | 동시 실행 | `tests/test_goal_lifecycle.py`, `tests/test_pg_store.py` | 통과 | 규칙+PG |
| 23 | 실제 AI 수행 성과 집계 | `tests/test_p0b_decision_and_impact.py::test_impact_samples_aggregate_only_observed_and_ai_counters_are_real` | 통과 | 규칙(실카운트) |
| 24 | 가짜 완료·가짜 시간 절약 방지 | 같은 파일 `test_impact_summary_is_empty_without_real_data_and_rejects_synthetic`(합성 422, `claimed_savings is None`, 빈 상태), `test_qa_1222_goal_counterexamples.py` | 통과 | 규칙 |

## 신규 테스트 목록 (이 브랜치 추가, 71건)

- `tests/test_approval_expiry.py` (10) · `tests/test_s03_correction.py` (1) · `tests/test_edited_body_check.py` (기존 8 + 사실·정보 대조 3)
- `tests/test_p0b_decision_and_impact.py` (4) · `tests/test_p0b_evidence.py` (7) · `tests/test_p0b_goal_tools.py` (7)
- `tests/test_p0b_ocr.py` (6) · `tests/test_p0b_prevention.py` (6) · `tests/test_p0b_recovery_prefs.py` (6)
- `tests/test_rag_evidence_gate.py` (21) — 검색 단계 게이트 / 판단 단계 인용 분리

## 별도 평가 fixture·정책

- `backend/app/p0b/decision_lab_pairs.json` — N01 쌍대 fixture(합성 이용권 1개, 같은 공지·같은 근거, 선호 필드만 변경). `expected_cases_v1_4.json`·`expected_cases_v1_5_rev1.json`은 건드리지 않으며 `test_decision_lab_does_not_touch_frozen_expectations`가 파일 해시와 소스 내 참조 금지를 확인한다.
- `eval/configs/rag_evidence_policy_v1.json` — dev 25문항으로만 조정한 검색 게이트 정책. holdout 15문항은 동결 정책으로만 별도 검증(`eval/results/2026-12-22/rag_holdout_validation_v1.md`: Hit@3 0.6 유지, 무근거 오반환 2/2 → 0/2).
- 실제 모델 호출·LIVE 실행 증빙은 없다(키 없음). 위 표는 전부 규칙·stub·PG 결과다.

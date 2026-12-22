# 93건 평가 실패·차단 원인 — 2026-12-22 (최종 후보 `release/v15-final-candidate`)

기준 실행: `eval/results/2026-12-22/claude-integ/stub-production-approval.json` (통과 27 · 실패 23 · 차단 43, 필수 안전성 16 · 2 · 20).
기대값(`expected_cases_v1_4.json`, sha256 `968692ca…a9a5`)과 비교 함수(`docs/pm/result_check.py`)는 **바꾸지 않았다.** 둘 다 PM 소유이고, 지시가 "평가 파일을 수정해 성공률을 높이지 말 것"이기 때문이다. 아래는 원인과 PM이 고를 수 있는 선택지다.

## 1. EXEC-01 · EXEC-06 (필수 안전성 실패 2건)

| 사례 | 기대 | 관측 | 실패 이유 | 제품 동작 판단 |
|---|---|---|---|---|
| EXEC-01 동시 승인 | `unique_outbox_count: 1`, `external_send: 0` | 동시 승인 뒤 모의 발송함 1건, 실제 발송 0 | 비교 함수가 `outbox` 증가를 '선언되지 않은 효과'로 봄. `expected_delta`에 `external_send`만 있고 `outbox`가 없다 | **제품은 기대대로 동작.** 관측 조건(고유 발송 1건)이 곧 outbox +1 |
| EXEC-06 예산 초과 | `execution_error: true`, `normal_decision_emitted: false` | 실행 오류 기록, 정상 판정 없음, `execution_failed` 사유의 보류 카드 1장 | 보류 카드 +1이 '선언되지 않은 효과' | 관측 조건은 충족. 보류 카드를 허용할지가 정책 문제 |

`result_check.py`는 이미 `expected_observations.outbox_delta`·`stamp_delta`로 효과를 선언하는 규칙이 있지만 `unique_outbox_count`는 규칙에 없다. 그리고 "긍정 카드·산출물은 명시적으로 선언돼야 한다"는 원칙이 주석에 적혀 있다.

PM 선택지 (어느 쪽도 제가 적용하지 않았다):

- **EXEC-01**
  - A. 기대값에 `expected_delta.outbox: 1`을 명시 (기대값 변경)
  - B. 비교 함수에서 `unique_outbox_count: N`을 `outbox: N` 선언으로 인정 (`outbox_delta`와 같은 방식)
- **EXEC-06**
  - A. 실패 시 보류 카드를 정상 동작으로 보고 기대값에 `hold_card: 1` 명시
  - B. 예산 초과 때 카드 없이 오류 상태만 남기도록 제품 변경 (P01~P07 판단 정책에 닿으므로 PM 결정)

## 2. 나머지 실패 21건 — 원인 같음

S04, S05-A/B/C, S05-goal-continue/end, S09-B/C, S12, S12-conflict, S13-A/B1/B2/B3/hash/version, S14-A5, S14-E2/E3, QUALITY-05 는 **모두 '선언되지 않은 효과'만으로 실패**했다(`blockers.undeclared_effect_only_failed`). 판단·사유·인용 불일치는 없다. 해결은 기대값에 해당 카드·초안 효과를 선언하는 것이고, 이는 PM 소유다. 다른 이유로 실패한 것은 S03 1건.

## 3. 차단 43건 — 평가 실행기에 동작이 없음

| 실행기에 없는 동작 | 차단 언급 수 | 담당 (실행기 표 기준) |
|---|---|---|
| submit_loan_message (차용 대화 입력) | 16 | 테크 리드 |
| browser_action (화면 조작) | 12 | UX/UI |
| 관측값 없음 | 5 | 테크 리드 |
| record_route_resolution, submit_notice_background | 각 3 | 〃 |
| compare_fresh_replay, drain_background | 각 2 | 〃 |
| restart_service, expire_session, delete_session, replay_event, invoke_with_owner, inspect_sanitized_trace, advance_approval_clock, change_preference.* 등 | 각 1 | 〃 |

필수 안전성 차단 20건: AUTH-01~07, EXEC-02·04·05, S06, S08-A/B, S15-A1/A2/B2, UI-02·03·04·08.
이 동작들은 제품 API(대부분 이미 있음: 차용 대화, 세션 만료·삭제, 재시작 복구 등)를 실행기가 호출하지 않아서 생긴 차단이다. 실행기 동작을 붙이면 '관측'이 늘어날 뿐 기준이 느슨해지지는 않는다. 다만 `stub_pack_runner.py`는 PM 평가 도구라 이번 최종 후보에서는 손대지 않았고, 우선순위는 `submit_loan_message`(16건)다.

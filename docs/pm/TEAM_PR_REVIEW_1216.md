# 팀 PR 리뷰 · 병합 순서 (PM, 12/16 16:50 기준)

기준 문서는 기획안 v1.4다. 이 리뷰는 v1.4 정합성과 Personal 연결 지점, 12/17 · 12/18 게이트 충족 여부만 본다. 코드 스타일 세부 리뷰는 각 PR의 AI 리뷰(BOARD 004~007)를 따른다. 여기 적은 건 제안이고, 다른 사람 코드는 고치지 않았다.

## 1. 로컬 병합 시뮬레이션

main(39f9d36)에 아래 순서로 병합했다. 이 결과는 로컬 확인이며 push하지 않았다.

`#14 → #17 → #16 → #19 → #15 → #18 → #20 → #21`

- 충돌: 0건. 포함 관계는 #14 ⊂ #17, #16 ⊂ #19라서 #17 · #19를 병합하면 각각 #14 · #16도 함께 들어간다.
- backend: `ruff check` · `ruff format --check` 통과, `pytest` 283 passed(51 subtests). 여기에는 이번 #20 보강분이 아직 들어 있지 않고, 그 결과는 #20 PR 설명에 따로 적는다.
- frontend: `npm ci` · `lint` · `build` 통과.
- PM 검사: `validate_expectations` 93 cases 구조 통과, PM 단위 테스트 42 passed.
- 계약 검사: #19 기한 producer + #20 정책 6/6, #16 스키마 기반 완료 가드 6/6.

**권장 병합 순서**
1. #17(#14 포함): 12/17 공개 배포 필수(세션 격리 · 샘플 엔드포인트 제거)
2. #19(#16 포함): 차용 스키마 + 기한 점검
3. #15: 요청서 검사 · 재작성
4. #18 → #20: PM 문서 · 독립 Personal 모듈
5. #21: 협업 규칙

## 2. PR별 리뷰

### #17 세션 격리 (영우) · #14 포함
- ✅ 게스트 세션은 HttpOnly 쿠키이고 세션별 store를 쓴다. `GET /api/passes`도 세션 범위로 바뀌어 v1.4 11-E의 '배포 전 추가' 조건을 채운다.
- ✅ `allow_incomplete_approval` 기본값이 False이고, `/api/sample/events`가 제거됐다(작업 점유표 #3 · #8 충족 경로).
- **P0**: `/api/notices`가 아직 `app/graph/stub_pipeline.py`를 부른다. 12/17 S01 완주 게이트는 stub으로도 통과할 수 있다. 하지만 12/18 통합 게이트까지는 실제 그래프로 바꿔야 한다. 이때 Personal 진입점 `evaluate_notice_history_graph`(중복 · 순서 · 경로 사전 차단 + 분류)를 앞단에 연결해 주세요.
- **P1**: 공개 배포 설정값(`max_sessions` · TTL · 요청 상한)을 README와 기획안 10-1 '세션당 20회/일 · 동시 1건'과 맞춰 주세요.

### #19 기한 점검 (영우) · #16 포함
- ✅ 아래가 v1.4 08-1과 일치한다.
  - `source_kind`: internal(실제 점검) / replay(시연)
  - D-3 · 당일 알림 시점, 지나친 D-3은 소급하지 않음
  - 중복 키: 출처 · 사용자 · 약속 · 기한 · 조건 버전 · 시점
- ✅ D0 이벤트는 알림 설정과 무관하게 1건 만든다(입금 확인 HOLD 판단용). Personal 정책도 이 결정에 맞췄다(PERSONAL_POLICY 'v1.4 정합').
- **P0 연결 계약**: D0 이벤트를 정책에 넘길 때 호스트가 `payment_check_required = (잔액 > 0) and (확인된 상환 없음)`을 계산해 넘겨야 HOLD가 난다. 이 값은 서버 계산이다. 모델이 추정하면 안 된다.
- **P1**: 이벤트와 `seen_keys`를 같은 lock에서 저장한다는 계약을 Postgres 저장 구현에서 테스트로 고정해 주세요.

### #16 차용 · 개인 스키마 (영우)
- ✅ 기존 10종은 바뀌지 않았다. `Tone` 3종 · `Preference` · `EventEnvelope.source_kind`가 v1.4 09-2 · 08-1과 맞는다.
- **P1 이유 코드**: Personal이 내는 사유 중 공용 enum에 없는 것이 있다.
  - 해당 사유: `payment_check_required`, `impact_unknown`, `agreement_unconfirmed`, `event_order_uncertain`, `no_new_facts`, `unrelated_event`, `inactive_agreement`, `notice_action_required`
  - 제안서: `docs/pm/reason_mapping_proposal.json`에 정리했다.
  - 요청: 영우님이 '공용 enum 추가'와 '기존 값 alias' 중 하나로 정해 주세요. 정해지기 전까지 Personal은 임의 enum을 만들지 않는다(`resolve_shared_reason`이 막는다).

### #15 요청서 검사 · 재작성 (수아)
- ✅ 최대 2회 재작성이 v1.4 10-1과 일치한다.
- **P1**: v1.4 09-2 말투 가이드는 아직 반영 전이다. 해야 할 일은 셋이다.
  - 여름님 규칙 초안(12/17)을 받아 작성 스킬에 넣기
  - H7 · H7s에 Personal이 돌려주는 `tone_reason` 한 줄 표시하기
  - 금지 표현 검사에 '고소 · 추심 암시, 상대 성격 평가'를 추가하기
- **P1**: 차용 결과물(reminder · reply)도 같은 검사 공통부를 쓰도록 연결이 필요하다(30-B).

### #18 · #20 · #21 (나경)
- #18: PM 정책 v1.5 · 93개 기대값 · 평가 러너. 이번에 v1.4 정합을 반영했다(출처 배지 문구, D0 규칙, `history-pass` pair, 추적표 · 제출 키트 · 이 리뷰).
- #20: 독립 Personal 모듈. 이번에 말투 추천 정책(`tone_choice` · `tone_reason`)과 A~D 이력 paired를 추가했다. 서비스 연결은 #17의 P0 항목을 따른다.
- #21: CLAUDE.md · PR 템플릿 제안. 다른 PR과 충돌은 없다. 팀 확인 후 병합한다.

## 3. 게이트별 남은 일

| 게이트 | 남은 조건 | 담당 |
|---|---|---|
| 12/17 S01 + 공개 최소 배포 | #17 병합, 공개 URL, S01 UI 흐름, 실제 발송 0 | 영우 · 수아 |
| 12/18 통합 | stub → 실제 그래프 + Personal 진입점, 차용 API 4개, D0 `payment_check_required` 계산, 이유 코드 결정 | 영우 · 나경 |
| 12/19 평가 | LIVE 실행 · LangSmith Run ID, Single-call 비교, Dense vs Hybrid, 실패 1건 재실행, URL 체험 시간 | 전원 |
| 12/20 동결 | 고정 커밋 · README 재현 · 10쪽 · 3분 | 나경 · 전원 |

# 조건부 검토 18~20 범위 분리 (S16 로드맵 · S17 조건부 정책)

기준: 2026-12-22 · 브랜치 `feat/v15-award-20-flows` · 코드 `backend/app/award/scope.py` · API `GET /api/award/conditional-scope`.
18~20은 **제출 필수 기능보다 우선하지 않으며**, 아래 상태를 코드·API 응답·화면(`/lab`의 조건부 검토 카드)에 그대로 표시합니다.

| 번호 | 항목 | 상태 코드 | 구현 | 이번 범위에서 하는 일 | 하지 않는 일 |
|---|---|---|---|---|---|
| 18 | 중고 이용권 양수 안전 검토 | `read_only_review_available` | 읽기 전용 검토만 (`GET /api/award/passes/{id}/transfer-review`) | 내 이용권의 양도·승계 조항 유무, 남은 횟수·만료일, 계약서에 명시된 양도 신청 기한, 확인 질문 체크리스트 | 중고 거래 플랫폼 연결·게시, 타인 계약 정보 열람·조회, 양수 계약 체결·대금 이동, 양수인 신원 검증 |
| 19 | 주변 이용권 시세 비교 | `not_implemented_until_real_data` | 미구현 (`implemented:false`) | 상태와 미구현 사유를 API로 명시 | 임의·추정 시세 생성, 출처 없는 시세 표시, 약관 위반 가능 수집 |
| 20 | 가족 간 이용권 관리 | `blocked_until_consent_policy` | 차단 (`implemented:false`) | 상태와 차단 사유를 API로 명시 | 다른 사람의 이용권·사건·요청서 열람, 대리 승인·결제, 계정 간 데이터 공유 |

## 공통 보장 (API 응답 `guarantees`)

- `fake_data: false` — 가짜 데이터·합성 수치를 만들지 않습니다.
- `other_user_data_access: false` — 다른 사용자의 계약 정보를 읽지 않습니다. 모든 저장·조회는 현재 세션 저장소 안에서만 이뤄집니다(다른 세션은 404).
- 18 `read_only: true`, `write_actions: []` — 저장·변경·외부 쓰기가 없습니다.
- 19 `synthetic_prices: false` — 시세를 추정해 보여 주지 않습니다.
- 20 `consent_policy_required: true` — 다중 사용자 동의·권한 분리 정책 전에는 열지 않습니다.

## 다시 열기 전에 필요한 것

- 18: 실제 양도 거래를 붙이려면 (1) 양수인 본인 확인·서면 동의, (2) 사업자 동의 확인 절차, (3) 분쟁 시 책임 범위 정의가 먼저입니다. 지금은 위 체크리스트만 제공합니다.
- 19: (1) 시세 데이터 출처와 이용 라이선스, (2) 갱신 주기·표본 수·신뢰도 공개 기준, (3) 개인정보·사업자 정보 비식별 처리.
- 20: (1) 관계별 접근 동의와 철회 절차, (2) 권한 범위(읽기·요청·승인) 분리, (3) 개인정보 제3자 제공 고지.

## 검증

- `backend/tests/test_award_scope.py`: 상태 코드·보장 값 명시, 18 검토가 읽기 전용이며 저장하지 않음, 양도 조항이 없을 때 '사업자에게 서면 확인' 안내.
- `backend/tests/test_award_e2e_minji.py`: 민지 여정에서 조건부 18~20 기능이 사건·금액·발송에 관여하지 않음.
- API 응답 `GET /api/award/conditional-scope`의 `statuses`·`guarantees`·`out_of_scope`가 이 문서와 같은 값을 돌려줍니다.

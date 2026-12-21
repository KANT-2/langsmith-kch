# 실제 브라우저 검증 (통합 후보, 2026-12-21 밤)

- 브라우저: Google Chrome (headless, playwright-core) · 서버: 로컬 FastAPI(`PRODUCTION_MODE=false`, `ALLOW_INCOMPLETE_APPROVAL=false`, 키 없음) + `next build && next start`
- 데이터: `data/fixtures` 가상 사용자 A·B·C·D (#35). 외부 발송·결제 없음
- 스크립트: `sweep.mjs`(화면 폭별 점검), `flow.mjs`(심사 장면 흐름). 원본 결과 `viewports/sweep.json`, `flow/flow.json`

## 1. 화면 폭 점검: 16개 경로 × 320·375·390·430·1360px = 80회

| 항목 | 결과 |
|---|---|
| HTTP 200 | 75/80. 나머지 5회는 `/cases` 목록 경로(목록 화면이 없고 `/cases/[id]`만 있음, 링크하는 곳도 없음) |
| 가로 스크롤 | 0/80 |
| 화면 밖으로 나간 요소 | 0 (가로 스크롤 컨테이너 안의 카드 캐러셀 제외) |
| 11px 미만 글자 | 0 |
| 페이지 JS 오류 | 0 |
| 24px 미만 터치 영역 | 홈 2개, 이용권 상세 1개 (모든 폭 공통, 후속 확인 필요) |

수정한 것: 홈 "이번 주" 카드에서 같은 가게·같은 날짜 기한이 두 번 보여 중복 알림처럼 보이던 문제 → 이용권 주인 표시 (`viewports/390_.png`).

## 2. 심사 장면 흐름 (390×844)

| 단계 | 관측 | 결과 |
|---|---|---|
| 직접 붙여 넣은 공지 + 출처 "잘 모르겠어요" | HOLD `missing_notice_source`, 요청서 0, 승인 버튼 없음 (`01_hold.png`) | 통과 |
| 같은 공지 + 출처 "공식"(로컬 비운영 전용) | ACTION `closure_with_remaining`, 요청서 2건(카드사·센터), 인용 3·2개 (`02_action.png`) | 통과 |
| 화면에서 검토 → 승인 | 모의 발송함 0 → 1 (`04_review.png`, `05_after_approve.png`) | 통과 |
| 정정 공지 후 남은 옛 요청서 승인 | 409 `stale`, 모의 발송함 1 유지 | 통과 |
| 정정 후 옛 사건 화면 | 승인 버튼 없음 + "정정 공지로 다시 판단했어요" 안내와 최신 사건 이동 (`06_old_case_after_correction.png`) | 통과 (이번에 안내 추가) |

운영(`PRODUCTION_MODE=true`)에서는 화면에서 "공식"을 골라도 서버가 커뮤니티로 낮춰 HOLD예요. 데모의 ACTION 장면은 로컬 비운영 또는 서버 내부 경로(Gmail 연결·사업자 상태 조회)로만 나와요.

## 아직 안 한 것
키보드 초점 이동, 세션 만료·새로고침·뒤로 가기, 음성, 로그인 OAuth, 환불 달력 전액 환불 브라우저 조작, B·C·D 사용자별 흐름.

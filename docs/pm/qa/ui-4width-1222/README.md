# H01~H04 UI/UX 4폭(320·390·768·1280px) 전수 검증 — 2026-12-22

대상: `feat/v15-integrations-ui-qa` (기준 `feature/v15-agent-intelligence-rc2` #93 HEAD `c0101c6`)
환경: 백엔드 uvicorn(키 없음 stub, `ALLOW_INCOMPLETE_APPROVAL=false`, `CORS_ORIGINS=["http://127.0.0.1:3000"]`, `SESSION_CREATE_LIMIT=1000`) · `next build`+`next start` · headless Chromium(Playwright 1.66).
스크립트: `verify.py` · 원본 로그: `browser-log.json` · 각 폭마다 **새 세션(사용자)** 으로 모든 화면을 열고 조작하며 전체 페이지 스크린샷(`{폭}_{화면}.png`, 96장)을 남겼다.
실제 모델 호출·외부 발송·결제 없음.

## 결과: 4개 폭 × 87개 확인 = 348/348 통과, 페이지 오류 0, 콘솔 오류 0

| 구분 | 확인한 것 (모든 폭 동일) |
|---|---|
| 기준 | 한국어 폰트(Pretendard 서브셋) 로드 · `viewport` meta · 본문 U+FFFD(깨진 한글) 0 |
| 가로 넘침 | 페이지 `scrollWidth <= innerWidth`, 스크롤러 밖으로 나간 요소 0 (화면마다) |
| 접근성 이름 | 버튼·링크·입력칸의 접근성 이름 없음 0 (화면마다, 닫힌 `<details>` 제외) |
| 홈 `/` | 세션 생성 · 오늘의 브리핑 · 내 약속 |
| 등록 | `/register` · `/register/pass`(결제 전 체크리스트 펼침) · `/register/upload` |
| 이용권 | `/passes` · `/passes/pass-a`(이용 속도·계약서 조항 원문·쪽) |
| 사건 | `/cases/{id}`(요청서·회수 경로·분쟁 경로) · 승인 버튼 비활성(근거 인용 필요) 상태 확인 |
| 맡긴 일 | `/goals/{id}`(목표 기록·종료 기준) |
| 차용 | `/loans/new` · `/loans/{id}`(관계·말투) |
| 환불 달력 | `/refunds` |
| 기록·알림 | `/records` · `/notifications` |
| 설정 | **기기 알림(웹 푸시)** 카드(VAPID 미설정 안내·권한 상태·연결된 기기 수) · 하루 알림 수 **드롭다운**: 열림 → ESC 닫힘·초점 복귀 → 키보드(Enter·↓·Enter) 선택 |
| 실험실 | `/lab`(같은 공지 다른 사용자 쌍대 기대값 통과 · AI 수행 성과 실측 · 근거 재검증) |
| 그 밖 | `/memory` · `/agent` · `/notices` · `/notices/new` · `/login` · `/design` |
| 모달(시트) | `/login` 카카오 버튼 → `role=dialog` 열림 · 가로 넘침 없음 · **ESC 닫힘 + 초점 복귀** · `닫기` 버튼 닫힘 |
| 빈 상태 | 새 세션 `/notifications` → "알림이 없어요" |
| 오류·재시도 | `/api/passes`·`/api/loans` 500 주입 → `.td-err` + `다시 불러오기` 버튼 → 복구 후 `내 약속` 렌더 |

## 이번 검증에서 발견해 고친 UI 결함

1. **`/design` 320px 가로 넘침(+4px)** — `repeat(auto-fit,minmax(300px,1fr))` 그리드가 320 화면의 272px 본문보다 넓어 페이지가 324px로 넘쳤다. `minmax(min(300px,100%),1fr)`·`min(280px,100%)`·`min(200px,100%)`로 바꿔 수정 후 재검증 통과.
2. **문서형 표(`.sj-table`) 599px 이하 레이아웃** — 표가 테이블 레이아웃을 유지해 최소 너비가 커질 수 있었다. 모바일에서 `display:block` + 한 열 그리드(`minmax(0,1fr)`) + `overflow-wrap:anywhere`로 바꿔 어떤 표도 본문을 넘지 않게 함.
3. **디자인 시스템 예시 이름** — `/design` 헤더의 "사용자 A 님"을 H03에 맞춰 "민지 님"으로 통일.
4. 새 웹 푸시 설정 카드(`components/push-settings.tsx`)는 처음부터 4폭 모두 넘침·접근성 이름·오류 없는 상태로 추가.

## 한계

- stub 백엔드(규칙 분류·작성기, 모델 키 없음) 기준이다. 실제 모델 문구·LIVE 실행은 미검증.
- 근거 인용이 아직 없는 stub 사건에서는 승인 버튼이 비활성(ALLOW_INCOMPLETE_APPROVAL=false)이라 사건 화면의 승인 시트는 열리지 않았다. 시트(열림·ESC·초점 복귀)는 `/login` 시트로 검증했다.
- 실제 웹 푸시 권한 팝업·푸시 발송은 브라우저/서버 VAPID 키가 필요해 브라우저에서 켜 보지 못했다. 서비스 워커 파일·구독 API·상태 카드·만료 정리·재시도는 서버/단위 테스트(`test_g04_push_ops.py`, `lib/push.test.ts`)로 확인했다.
- 연결 재인증(`needs_reauth`) 화면 문구는 서버 상태값·백엔드 테스트로 확인했고, 브라우저에서는 정상 연결 상태만 보였다.

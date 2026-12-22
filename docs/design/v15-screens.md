# v1.5 화면 이식 현황 (브랜치 `design/v15-soft-forest`, 제출본과 별개)

> 2026-12-22 개편으로 메뉴와 화면 구성이 바뀌었어요. 최신 자리는 [UX_MAPPING_1222.md](UX_MAPPING_1222.md)를 보세요. 아래는 그 전 이식 기록이에요.

떼돈 v1.5 스튜디오 프로토타입(PM 반영본 HTML, 80개 화면)의 앱 화면을 Next.js로 옮긴 현황입니다.
화면 CSS는 `frontend/styles/v15-app.css`(`.td` 범위), 조각은 `frontend/components/td/`, 캐릭터 24종은 `frontend/public/characters/`.
앱 이름은 `frontend/lib/brand.ts` 한곳에서 바꿉니다(지금 "떼돈").

## 서버와 연결한 화면

| 프로토타입 | 경로 | 쓰는 API |
|---|---|---|
| H1 홈 · 오늘의 브리핑, H1-0 빈 홈 | `/` | `GET /api/records` `/cases` `/passes` `/loans` `/profile`, 사건별 `/drafts` |
| A1 내 약속 | `/passes` | `GET /api/passes` `/loans` `/cases` |
| A3p 이용권 상세 | `/passes/[id]` | `GET /api/passes` `/cases` |
| A3l 빌려준 돈 상세 + A5 받은 돈 기록 | `/loans/[id]` | `GET /api/loans/{id}`, `POST /repayments`, `PUT /preference` |
| LOAN 빌려준 돈 등록(직접 입력) | `/loans/new` | `POST /api/loans` |
| N1 받은 소식 + 공지 전달 | `/notices`, `/notices/new` | `GET /api/cases`, `POST /api/notices` |
| N2·H2·H3·H4·H4s·NT08 사건 상세 | `/cases/[id]` | 기존 화면 그대로(SSE·요청서 승인·거절·수정·정정), v1.5 틀만 씌움 |
| G3 알림함 | `/notifications` | `GET /api/notifications`, `POST /read` |
| R1 처리 기록 + R3 모의 보낸 편지함 | `/records` | `GET /api/records` `/cases` `/outbox` |
| G1 설정 · O1 이름 · 알림 빈도(하루 알림 수)·기본 말투·조용한 시간 (NT02~NT07 설정 부분) | `/settings` | `GET·PATCH /api/personal/profile`(`expected_version`, 409 `stale`이면 최신 값으로 복구), 적용값 `GET /api/notifications/settings` |
| 계정 · 외부 연결 상태 | `/settings` 아래 "계정과 연결" | `GET /api/me`, `POST /api/auth/logout`, 로그인 링크 `GET /api/auth/google/login`, `GET /api/connectors/status`, `DELETE /api/connectors/{provider}` — Google 키가 없으면(`oauth_mode: "stub"`) 로그인·연결 버튼 대신 "연결 안 됨" |
| G3 알림 미루기 | `/notifications` | `POST·DELETE /api/notifications/{id}/snooze`(7일), 미뤄 둔 목록 `GET /api/notifications/queue` |
| M1 기억하는 것 · M2 이용권별 기억 | `/memory` | `GET·POST·PATCH·DELETE /api/memories` (확인한 기억만 "판단에 씀", 지우면 바로 빠짐) |
| H9 환불 받았는지 확인 · A12 다음 행동 · A13 카드 할부 항변 안내 | `/cases/[id]/refund` (사건 상세·N28 알림에서 이동) | `GET·PUT /api/cases/{id}/refund-plan`, `POST /refund-check`(received·partial·not_received·later), `POST /re-request`(초안만) |
| A2-1 등록 방법 고르기 | `/register` | 아래 등록 화면으로 연결 (말로 등록만 준비 중) |
| A2-3 이용권 직접 입력 · DONE | `/register/pass` | `POST /api/passes` |
| A2-1 사진·문서 · A2-2 읽은 값 확인 · DONE | `/register/upload` | `POST /api/passes/intake/uploads` → 사용자가 칸 확인·수정 → `POST /api/passes/intake/{id}/confirm` |
| 이용권 정보 고치기 | `/passes/[id]/edit` | `GET·PATCH /api/passes/{id}` (`expected_version`, 409 `stale`이면 덮어쓰지 않고 최신 불러오기 안내) |
| V3 에이전트 대화 | `/agent` | `POST /api/agent/chat` (읽기만, 바꾸는 요청은 확인 카드로만 보이고 실행 안 함, 429 예산 안내) |
| 오늘 브리핑 듣기 | `/agent` 앱바 소리 버튼 | `POST /api/voice/briefing` (대본 + 재생·멈춤, 키가 없으면 무음 stub이라고 표시) |
| 홈 이번 주 요약 | `/` | `GET /api/briefings/weekly` (기한·환불 진행 건수) |

## 아직 미리보기·준비 중으로 둔 것

화면에 "미리보기 화면 · 아직 연결 안 됨" 띠나 "준비 중" 칩을 붙였습니다.

| 프로토타입 | 상태 | 이유 |
|---|---|---|
| H7s·H7 말 꺼낼 문구 | `/loans/[id]` 아래 미리보기 띠 | 화면에서 문구를 만들고 고르는 API가 없음 (상환일 점검이 만든 결과물만 있음) |
| A2-1 말로 등록 | `/register`에서 "준비 중" | `POST /api/voice/transcribe`는 있지만 녹음 → 등록 흐름 화면은 아직 안 붙임 |
| P1·NT 알림 미리보기 | `/settings`에서 "준비 중" | 잠금화면 미리보기용 API 없음 |
| C1~C5 도움말·문의·데이터와 계정 | `/settings`에서 "준비 중" | 서버 기능 없음 (데이터 지우기는 홈 아래 "내 데이터 초기화") |
| V3 확인 카드 실행 | `/agent` 카드는 "직접 하러 가기"·"그만두기"만 | `pending_confirmation`을 확정·취소하는 API가 없음. 화면은 대신 실행하지 않음 |
| 대화 기록 | `/agent` | 서버에 대화 기록 API가 없어 새로고침하면 처음부터 |

## 아직 옮기지 않은 화면 (서버 없음)

- 시작: G0 스플래시, NT01·NT01b 알림 권한·빈도, O2·O3 인사·첫 약속 유도
- 에이전트: V1 음성 입력(STT), V2 사진으로 맡기기 (사진 등록은 `/register/upload`로 대신)
- 받은 소식: REFUND 수령 기록(별도 화면 — H9 화면의 받은 금액 기록으로 대신), APPROVE·H4d 메일 앱으로 넘김
- 내 약속: A3p2 이용 중 예측, A8 완료 축하, A2s 소식 출처, A2p 챙김 방식(PERSONAL)
- 로드맵 S16: H8 연장 조건, PREDICT, A10 이월, A11 휴회
- 빌려준 돈: LOAN 차용증 원문 보기(문서 저장 없음), A6 상환 완료 축하
- 처리 기록: R2 판단 근거 상세(공지 사건은 `/cases/[id]`로 대신), R4 기록 내보내기
- 홈: G4 검색 · 설정: C1~C5 도움말·문의·데이터와 계정·탈퇴

## 서버에는 있지만 화면을 아직 안 붙인 API

`POST /api/loans/{id}/responses`(상대 응답 모의), `/confirmations`(양측 확인), `PATCH /terms`(조건 변경), `/repayments/{id}/revoke`(증빙 취소),
`/loan-artifacts/{id}/approve·decline`, `GET /api/loan-outbox`, `POST /api/loans/deadline-tick`(시연용 가상 시각), `POST /api/loan-cases/{id}/explain`(LLM 키 필요),
`PUT /api/notifications/settings`(저장된 PersonalProfile이 있으면 쓰이지 않는 옛 설정 — 설정 화면은 `/api/personal/profile` 하나에 저장),
`POST /api/passes/{id}/usage`, `GET·PUT /api/passes/{id}/preference`, `POST /api/passes/{id}/declines`, `POST /api/voice/transcribe`,
`GET /api/connectors/google/connect`·Gmail 동기화·Calendar·Drive·MCP, Web Push 구독, `POST /api/notifications/dispatch`·`/api/passes/refund-checks`(스케줄러·시연용).

## 확인한 것 / 못 한 것

- `npm run lint`, `npm test`(31), `npm run build` 통과. 로컬 백엔드(`FIXTURES_DIR=tests/fixtures`, 키 없음)에 curl로 기억 CRUD, 개인 프로필 PATCH·409 stale·조용한 시간 422,
  알림 설정 GET, 미루기·큐, H9(예정일 기록 → 점검 → 일부·못 받음·나중에), 이용권 직접 등록·문서 인식(PDF 규칙 추출)·확정·PATCH·409 stale,
  에이전트 대화(읽기·확인 카드·외부 발송 차단), 음성 브리핑(stub), `/api/me`, 연결 상태, 주간 브리핑 응답 모양을 확인.
- 브라우저 화면 확인은 못 했어요(작업 환경에 브라우저 없음). 390px 레이아웃은 기존 `.td` 조각만 써서 맞췄지만 눈으로 보지는 않았어요.
- 이미지 업로드는 키가 없으면 규칙 추출 stub이라 대부분 빈 초안이 나와요(못 읽은 칸으로 표시하고 직접 채움).

## 화면을 붙이며 찾은 서버 쪽 차이 (고치지 않음)

- 알림 항목 `kind`가 문서(`action`·`confirm`)와 달리 저장 알림(N29 등)에서 `info`로 와요. 화면은 `confirm`이 아니면 "알림" 칸에 넣어요.
- `GET /api/notifications/settings`의 `effective`는 PersonalProfile이 아직 저장 전(`profile_version: 0`)이면 옛 설정 문서(`PUT`으로 저장한 값)가 실제로 적용돼도 기본값을 보여 줘요 (`app/notifications/policy.py` `settings_for_items` vs `settings_for_item`).
- `/api/agent/chat`의 `pending_confirmation`을 확정·취소하는 엔드포인트가 없어요.
- 로그인이 stub인지 알려 주는 값이 `/api/me`에 없어, 화면은 `GET /api/connectors/status`의 `oauth_mode`로 대신 판단해요.
- `PATCH /api/profile`(옛 이름 API)로 이름을 바꾸면 저장된 PersonalProfile의 `display_name`은 따라가지 않아요(반대 방향만 맞춰 줌). 설정 화면은 `/api/personal/profile`만 써요.

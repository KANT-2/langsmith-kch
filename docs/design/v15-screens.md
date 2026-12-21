# v1.5 화면 이식 현황 (브랜치 `design/v15-soft-forest`, 제출본과 별개)

떼돈 v1.5 스튜디오 프로토타입(PM 반영본 HTML, 80개 화면)의 앱 화면을 Next.js로 옮긴 현황입니다.
화면 CSS는 `frontend/styles/v15-app.css`(`.td` 범위), 조각은 `frontend/components/td/`, 캐릭터 24종은 `frontend/public/characters/`.
앱 이름은 `frontend/lib/brand.ts` 한곳에서 바꿉니다(지금 "약속씨").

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
| G1 설정 중 부를 이름(O1) | `/settings` | `GET·PATCH /api/profile` |
| A2-1 등록 방법 고르기 | `/register` | 빌려준 돈·공지 붙여넣기만 연결 |

## 서버가 아직 없어 미리보기로 둔 화면

화면에 "미리보기 화면 · 아직 연결 안 됨" 띠나 "준비 중" 칩을 붙였습니다.

| 프로토타입 | 상태 | 필요한 서버 기능 |
|---|---|---|
| V3 에이전트 대화 | `/agent` 정해진 질문 4개만 예시 답 + 연결된 화면으로 이동 | 자유 대화(의도 파악) API |
| M1 기억하는 것, M2 기억 반영 | `/memory` 예시 기억, 지우기 비활성 | 기억 저장·조회·삭제 API |
| A2-1 사진·말로 등록, A2-2·A2-2b·A2-3·PRE·DONE | `/register`에서 "준비 중" | 문서·사진 인식, 새 이용권 등록 API |
| G1 알림 빈도·말투·조용한 시간·미리보기, P1, NT02~NT07 | `/settings`에서 "준비 중" | 알림 설정 저장 API |
| H7s·H7 말 꺼낼 문구 | `/loans/[id]` 아래 미리보기 띠 | 화면에서 문구를 만들고 고르는 API (지금은 상환일 점검이 만든 결과물만 있음) |

## 아직 옮기지 않은 화면 (서버 없음)

- 시작: G0 스플래시, NT01·NT01b 알림 권한·빈도, O2·O3 인사·첫 약속 유도
- 에이전트: V1 음성, V2 사진으로 맡기기
- 받은 소식: H9 환불 받았는지 확인, REFUND 수령 기록, A12 미수령 다음 행동, A13 카드 할부 항변 안내, APPROVE·H4d 메일 앱으로 넘김
- 내 약속: A3p2 이용 중 예측, A8 완료 축하, A2s 소식 출처, A2p 챙김 방식(PERSONAL)
- 로드맵 S16: H8 연장 조건, PREDICT, A10 이월, A11 휴회
- 빌려준 돈: LOAN 차용증 원문 보기(문서 저장 없음), A6 상환 완료 축하
- 처리 기록: R2 판단 근거 상세(공지 사건은 `/cases/[id]`로 대신), R4 기록 내보내기
- 홈: G4 검색 · 설정: C1~C5 도움말·문의·데이터와 계정·탈퇴

## 서버에는 있지만 화면을 아직 안 붙인 API

`POST /api/loans/{id}/responses`(상대 응답 모의), `/confirmations`(양측 확인), `PATCH /terms`(조건 변경), `/repayments/{id}/revoke`(증빙 취소),
`/loan-artifacts/{id}/approve·decline`, `GET /api/loan-outbox`, `POST /api/loans/deadline-tick`(시연용 가상 시각), `POST /api/loan-cases/{id}/explain`(LLM 키 필요).

## 확인한 것 / 못 한 것

- `npm run lint`, `npm test`(17), `npm run build` 통과. 로컬 백엔드(`FIXTURES_DIR=tests/fixtures`)에 curl로 공지 전달·알림·빌려준 돈 등록·상환·알림 설정 응답 모양을 확인.
- 브라우저 화면 확인은 못 했어요(작업 환경에 브라우저 없음). e2e `u05.mjs`가 찾는 문구("받은 소식 확인하기", `/notices`의 공지 폼, "모의 발송함" 탭, "모의 발송함에 저장됨")는 유지했지만 실행해 보지는 않았어요.

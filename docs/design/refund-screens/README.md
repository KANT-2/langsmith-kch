# S17 환불 후속 추적 화면 — 상태별 스크린샷

> 다른 사람·GPT에게 넘길 때는 [HANDOFF-GPT.md](HANDOFF-GPT.md)부터 읽으세요.

화면: `/refunds/[id]` (`frontend/components/refund-screen.tsx`) · 시트 `frontend/components/refund-sheet.tsx` (N6 → H9 → A13 단계 전환) · 홈 '오늘의 한 가지' 카드 (`frontend/app/page.tsx`) · H4d 모의 발송 완료 배너의 '환불 진행 확인하기' (`frontend/components/case-screen.tsx`).

각 파일은 `-390.png`(모바일)와 `-1440.png`(데스크톱) 두 장입니다. 페이지는 전체 길이, 시트는 열린 화면 그대로 찍었습니다.

- **`api-*`**: 실제 백엔드(`claude/be-refund-api-13fdf8` 커밋 `8c818e4`)에 `NEXT_PUBLIC_REFUND_SOURCE=api`로 붙여 찍은 것. 업체 답변은 `POST /api/cases/{case_id}/refund-replies`로 넣고, D+1 확인은 `POST /api/refunds/check`(as_of 12/26)로 돌렸습니다. 이 백엔드 브랜치에는 이용권·사건 API가 없어서 홈의 '확인할 일'은 오류로 보이고, 요청서 준비일은 "날짜 기록 없음"으로 나옵니다.
- **숫자 `01`~`20`**: 연습용 자료(`frontend/lib/refund-fixtures.ts`, `NEXT_PUBLIC_REFUND_SOURCE=fixture`). 화면에 "연습용 자료로 보여 드려요"가 보입니다. 연습용 대역도 요청·응답은 서버 계약과 같은 모양입니다.
- **`18-h4d`**: 팀 백엔드(이 브랜치의 `backend/`)로 공지 → 사건 → 요청서 승인(모의 발송)까지 진행한 뒤 배너의 '환불 진행 확인하기'.

### 실제 백엔드 (`api-*`)

| 파일 | 상태 |
|---|---|
| api-01-home | 홈 '오늘의 한 가지' 환불 카드 (수령 확인 대기) |
| api-02-candidate · api-03-candidate-sheet-N6 | 후보: "다음 주 금요일까지" → 12/25(서버 계산), 금액 확인 필요 |
| api-04-hold-date | HOLD `due_unresolved` ("처리되는 대로") |
| api-05-hold-amount-sheet | HOLD `amount_conflict` (240만 원 > 미사용 192만 원) |
| api-06-hold-request-sheet | HOLD `request_unconfirmed` |
| api-07-scheduled | 화면에서 confirm → 예정 |
| api-08-awaiting · api-09 · api-10 | D+1 `receipt_check_due` · H9 시트 · A13 시트 |
| api-11-no-response | 재생 tick → SILENT `already_asked_this_cycle`, 다시 알리지 않음 |
| api-12-not-received-followup | "아직이에요" → `not_received_followup`, 서버가 만든 확인 문의 초안(발송 안 함) |
| api-13-pending-terms · api-14-pending-terms-sheet | 업체 정정 → `pending_terms`(확인 전) · 반영 시트 |
| api-15-corrected | 반영 후 ~~12월 25일~~ → 1월 8일, 조건 버전 2 |
| api-16-partial | 증빙 있는 90만 원 → `partial_receipt`, 남은 102만 원 |
| api-17-receipt-unverified · api-18-attach-evidence-sheet | 증빙 없는 102만 원(합산 안 함) → 같은 `receipt_id`로 증빙 붙이기 |
| api-19-completed | 증빙 확인 → `fully_received`, '약속 완료' 도장 |

### 연습용 자료

| 파일 | 상태 | fixture id |
|---|---|---|
| 01-home | 홈 H1 '오늘의 한 가지' 환불 카드 (수령 확인 대기) | — |
| 02-candidate · 03-candidate-sheet-N6 | 후보: 업체 답변 12/18 "다음 주 금요일까지" → 12/25, 금액 확인 필요 | rf-candidate |
| 04-hold-date · 17-hold-date-validation | HOLD 날짜 모호 ("처리되는 대로"), 날짜 없이 등록 시 오류 | rf-hold-date |
| 05-hold-amount-sheet | HOLD 금액 충돌 (업체 240만 원 vs 계약 기준 192만 원, 미리 채우지 않음) | rf-hold-amount |
| 06-hold-request-sheet | HOLD 실제 요청 미확인 (체크해야 등록 가능) | rf-hold-request |
| 07-scheduled | 예정 (업체가 안내한 날짜 12/25) | rf-scheduled |
| 08-awaiting · 09-awaiting-sheet-H9 | 수령 확인 대기 · 받았어요/아직이에요/기한이 바뀌었어요 | rf-awaiting |
| 10-receipt-sheet-A13 | 수령 기록 (전액/일부, 금액, 날짜, 증빙) | rf-awaiting |
| 11-due-changed-sheet | 기한 변경 입력 | rf-awaiting |
| 12-not-yet-result | "아직이에요" 뒤 화면 | rf-awaiting |
| 13-no-response | 미응답: 같은 기한으로 다시 알리지 않음 | rf-no-response |
| 14-partial | 부분 수령 (90만 원 받음, 남은 102만 원 — 팀 공용 S01 예시) | rf-partial |
| 15-completed | 완료: 정적 '약속 완료' 도장 (서버 status=completed일 때만) | rf-completed |
| 16-corrected | 정정: ~~12월 25일~~ → 12월 31일, 조건 버전 2 | rf-corrected |
| 19-pending-terms · 20-pending-terms-sheet | 업체 정정 확인 전(`pending_terms`) · 반영 시트 | rf-pending-terms |
| 18-h4d-mock-sent-link | H4d: 실제 백엔드에서 공지 → 사건 → 요청서 승인(모의 발송) 뒤 배너의 '환불 진행 확인하기' (→ `/refunds/rf-candidate`, 같은 이용권 pass-a로 연결) | — |

## API 계약

원본은 백엔드 브랜치의 `docs/refund-api.md`입니다. 프론트는 그대로 따릅니다.

- 응답은 `RefundView`(`refund`·`latest_case`·`replies`·`terms_history`·`pending_terms`·`followups` …)를 그대로 받고, `frontend/lib/refunds.ts`의 `toRefund()`가 화면 모델로 자리만 옮깁니다. 단계는 `refund.status` + `latest_case.reasons` + `confirmed_received`로 고르고, 완료는 `status === "completed"`일 때만입니다.
- confirm → `RefundView`, answer·receipts → `Outcome`(`.refund`로 다시 그림). 요청: `expected_terms_version`, `answer: "not_received" | "due_changed"`, `reminder_enabled`, receipts `{receipt_id, amount, on, evidence_ref?, evidence_hash?}`.
- `receipt_id`는 화면이 `crypto.randomUUID()`로 만들고 같은 제출의 재시도에는 같은 값을 씁니다. 증빙 없이 남긴 기록은 같은 `receipt_id`로 증빙을 붙여 다시 보냅니다. `evidence_hash`는 파일 SHA-256(16진수)이고, 파일 자체는 보내지 않습니다.
- 변경 요청마다 `Idempotency-Key`(같은 내용 재시도는 같은 키).
- 세션: `POST /api/session`, `credentials: "include"`. 읽기는 401이면 세션을 새로 받아 한 번 더 묻고, 쓰기는 다시 보내지 않습니다(새 세션에는 그 약속이 없어요).
- 409 `stale_terms` → 시트를 닫고 최신 내용을 다시 불러와 알립니다. 그 밖의 오류는 서버 `message`를 보여 줍니다.
- 서버가 주지 않는 것: 업체 이름(이용권 API → 없으면 `frontend/fixtures` 이용권 자료), 요청서 준비일(사건의 요청서 `created_at`).

연습용 자료로 넘어가는 경우: `NEXT_PUBLIC_REFUND_SOURCE=fixture`, 또는 비워 둔 상태에서 서버 연결 실패·`/api/refunds` 경로 없음(FastAPI 기본 404/405). `api`면 넘어가지 않습니다.

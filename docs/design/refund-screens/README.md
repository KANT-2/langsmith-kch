# S17 환불 후속 추적 화면 — 상태별 스크린샷

화면: `/refunds/[id]` (`frontend/components/refund-screen.tsx`) · 시트 `frontend/components/refund-sheet.tsx` (N6 → H9 → A13 단계 전환) · 홈 '오늘의 한 가지' 카드 (`frontend/app/page.tsx`) · H4d 모의 발송 완료 배너의 '환불 진행 확인하기' (`frontend/components/case-screen.tsx`).

각 파일은 `-390.png`(모바일)와 `-1440.png`(데스크톱) 두 장입니다. 페이지는 전체 길이, 시트는 열린 화면 그대로 찍었습니다.
18번은 백엔드(`FIXTURES_DIR=backend/tests/fixtures`, 로컬 확인용 `ALLOW_INCOMPLETE_APPROVAL=true`)를 띄우고 실제 흐름으로 찍었습니다. 나머지는 `next build && next start`, 백엔드에 `/api/refunds`가 아직 없어서 연습용 자료(`frontend/lib/refund-fixtures.ts`)로 돌린 상태입니다. 화면에 "연습용 자료로 보여 드려요" 표시가 보이는 이유입니다.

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
| 14-partial | 부분 수령 (100만 원 받음, 남은 92만 원) | rf-partial |
| 15-completed | 완료: 정적 '약속 완료' 도장 (서버 status=completed일 때만) | rf-completed |
| 16-corrected | 정정: ~~12월 25일~~ → 12월 31일, 조건 버전 2 | rf-corrected |
| 18-h4d-mock-sent-link | H4d: 실제 백엔드에서 공지 → 사건 → 요청서 승인(모의 발송) 뒤 배너의 '환불 진행 확인하기' (→ `/refunds/rf-candidate`, 같은 이용권 pass-a로 연결) | — |

## 프론트가 기대하는 API 계약 (백엔드와 맞출 것)

필드 이름은 `backend/app/schemas/refund.py`(RefundPromise)와 같고, 화면용 요약을 서버가 붙입니다. 타입 원본: `frontend/lib/refunds.ts`의 `Refund`.

- `GET /api/refunds` → `Refund[]`
- `GET /api/refunds/{id}` → `Refund`
  - RefundPromise 필드 + `business_name`, `as_of`(판정 기준일), `decision`, `reasons: RefundReasonCode[]`, `summary`, `checklist`, `unused_value`, `confirmed_received`, `remaining`, `replies[]`(원문·`due_quote`·`amount_quote`·`corrects_reply_id`), `terms_history[]`(이전 조건 + `replaced_on`), `remind_on_due`, `last_asked_on`, `candidate`(pending_review일 때 `{reply_id, due_on, due_basis, amount}`), `request_drafted_on`, `request_confirmed_on`
- `POST /api/refunds/{id}/confirm` `{terms_version, request_confirmed: true, due_on, amount|null, remind_on_due}` → `Refund` (N6)
- `POST /api/refunds/{id}/answer` `{terms_version, answer: "not_yet"|"due_changed", new_due_on?, reply_body?}` → `Refund` (H9. "받았어요"는 receipts로 바로 감)
- `POST /api/refunds/{id}/receipts` `{receipt_version, amount, on, kind: "partial"|"full", evidence_name|null}` → `Refund` (A13)
- 버전이 낡으면 `409 {"error": "stale"}` — 화면은 시트를 닫고 다시 불러옵니다.

연습용 자료로 넘어가는 경우: `NEXT_PUBLIC_REFUND_SOURCE=fixture`, 또는 비워 둔 상태에서 서버 연결 실패·`/api/refunds` 경로 없음(FastAPI 기본 404/405). 서버가 준 다른 오류는 그대로 보여 줍니다. `NEXT_PUBLIC_REFUND_SOURCE=api`면 넘어가지 않습니다.

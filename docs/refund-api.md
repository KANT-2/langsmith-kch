# 환불 후속 추적 API (S17)

업체가 답변으로 한 "언제까지 얼마를 돌려주겠다"를 세 번째 약속(`AgreementKind.REFUND`)으로 등록하고,
예정일 다음 날(D+1) 수령을 확인해 증빙이 다 모이면 완료로 닫는다.

- 코드: `backend/app/refund/` (서비스·저장소·라우터), 판정 규칙 `backend/app/events/refund.py`
- 데이터 모양: `backend/app/schemas/refund.py` (`RefundPromise`, `RefundReceipt`, `RefundCase` …)
- 테스트: `backend/tests/test_refund_api.py`, `test_refund_service.py`, `test_refund_s17.py`
- 실제 발송·입금 확인·결제 연동은 없다. 후속 문의는 초안만 만든다

## 공통 규칙

| 항목 | 규칙 |
|---|---|
| 사용자 | 먼저 `POST /api/session`으로 게스트 세션을 받는다(HttpOnly 쿠키 `kch_session`, 서버가 만든 무작위 ID). 쿠키의 세션이 서버에 살아 있어야 하고, owner_id는 세션 ID의 해시(`guest-…`)라 응답·기록에 세션 ID가 남지 않는다. 쿠키가 없거나 지어낸 값·만료 세션이면 401. 본문에 `owner_id`를 넣으면 422 (모든 입력이 `extra=forbid`) |
| 데이터 삭제 | `DELETE /api/session`(204) 또는 세션 만료(마지막 사용 후 `SESSION_TTL_S`, 기본 24시간)면 그 사용자의 환불 원장도 지운다 |
| 격리 | 다른 사용자의 약속은 모든 경로에서 404. 같은 `refund_id`·`receipt_id`·증빙 해시·Idempotency-Key도 사용자마다 따로 |
| 금액 | `int`, 단위 원. 약속 금액은 서버가 `amount_quote` 원문을 다시 읽은 값만 쓴다. 모델 금액(`candidate.amount`)은 대조에만 쓴다 |
| 날짜 | 기한은 서버가 `due_quote` + `message_date`로 계산한다 ("다음 주 금요일" → 날짜). 모호하면 기한 없음 → HOLD |
| 인용 | `due_quote`, `amount_quote`는 `reply_text`에 그대로 있어야 한다. 없으면 422 `quote_not_in_reply` |
| 멱등 | 변경(POST) 경로는 `Idempotency-Key` 헤더(128자 이하)를 받는다. 같은 키 + 같은 요청 → 처음 응답 그대로(새 판정 없음). 같은 키 + 다른 요청 → 409 `idempotency_key_reused`. 오류 응답은 저장하지 않는다 |
| 자연 멱등 | 키가 없어도 같은 `reply_id`·`receipt_id`를 같은 내용으로 다시 보내면 상태는 그대로고 SILENT `duplicate_event` 판정 한 건만 남는다 |
| 원자성 | 요청 하나의 이벤트·판정·tick 키(`seen_keys`)·순번(`sequence`)·멱등 기록은 사용자별 lock 안에서 함께 저장되거나 함께 버려진다 |
| 판정 | `decision`은 `ACTION`/`SILENT`/`HOLD`, `reasons`는 `RefundReasonCode`. HOLD면 `case.checklist`가 비지 않는다 |

### 상태 전이

```
답변 접수 ─► pending_review ──confirm──► active ──증빙 확인된 수령 합 ≥ 금액──► completed
                                          │  ▲
                                          │  └ confirm: 대기 중 업체 정정 반영 (terms_version+1)
                                          └ answer due_changed: 사용자가 바뀐 기한 입력 (terms_version+1)
```

- `completed`는 수령 등록 경로의 완료 판정 함수만 만든다. 약속 금액을 모르거나 증빙 대기 수령이 있으면 완료하지 않는다
- 조건(기한·금액)이 바뀌면 `terms_version`+1. D+1 tick 키에 버전과 기한이 들어가므로 옛 기한의 tick은 다시 나오지 않고,
  대기 중 후속 문의 초안은 `invalidated`가 된다
- 예정 중(`active`) 약속에 업체 정정이 오면 바로 바꾸지 않고 `pending_terms`에 두었다가 사용자가 confirm할 때 반영한다.
  검토 대기(`pending_review`) 중 정정은 바로 반영하고 버전을 올린다 (확인 화면이 옛 조건이면 confirm이 409)

## 경로

| 메서드 · 경로 | 하는 일 | 성공 | 응답 |
|---|---|---|---|
| `POST /api/cases/{case_id}/refund-replies` | 업체 답변 원문 + 추출 후보 접수 → 판정. 새 답변이면 `pending_review` 약속 생성, 정정이면 기존 약속에 반영 | 202 | `Outcome` |
| `POST /api/refunds/{refund_id}/confirm` | 사용자 확인. 검토 대기 → 예정, 또는 대기 중 정정 반영 | 200 | `RefundView` |
| `POST /api/refunds/{refund_id}/receipts` | 수령 기록. 증빙 있으면 확인, 없으면 대기 (같은 `receipt_id`에 증빙을 붙여 다시 보내면 확인으로 승격) | 200 | `Outcome` |
| `POST /api/refunds/{refund_id}/answer` | 받았어요 / 아직이에요 / 기한 바뀜 | 200 | `Outcome` |
| `GET /api/refunds` | 내 환불 약속 목록 | 200 | `RefundView[]` |
| `GET /api/refunds/{refund_id}` | 약속 하나 + 판정 기록 | 200 | `RefundDetail` |
| `POST /api/refunds/check` | `as_of` 기준 D+1 수령 확인 tick 실행 | 200 | `CheckOut` |

### 요청 본문

**refund-replies** (`ReplyIn`)

| 필드 | 형 | 설명 |
|---|---|---|
| `reply_text` | str (1–5000자) | 업체 답변 원문 |
| `candidate` | `RefundReplyCandidate` | `reply_id`, `message_date`, `due_quote?`, `amount_quote?`, `amount?`, `corrects_reply_id?` |
| `pass_id`, `counterparty_ref` | str | 이용권 · 업체 식별자 |
| `request_confirmed` | bool = false | 사용자가 "실제로 업체에 요청했어요"를 눌렀는지 |
| `unused_value` | int? | S01 사건의 미사용 금액. 후보 금액이 이보다 크면 HOLD `amount_conflict` (사건 저장소 연결 전 임시 입력) |

`candidate.corrects_reply_id`가 있으면 정정이다. 그 답변이 이 사용자에게 없으면 409. `due_quote`가 없는 정정은 기한을 그대로 둔다.
같은 `case_id`에 진행 중 약속이 있는데 정정이 아닌 새 답변이 오면 409 `promise_exists`.

**confirm** (`ConfirmIn`)

| 필드 | 형 | 설명 |
|---|---|---|
| `expected_terms_version` | int ≥ 1 | 화면이 본 조건 버전. 다르면 409 `stale_terms` (본문에 현재 `terms_version`) |
| `request_confirmed` | bool? | 검토 대기 중 "실제로 요청했어요" |
| `due_on` | date? | 검토 대기 중에만. 모호한 기한을 사용자가 정함 (`due_basis=explicit_date`) |
| `amount` | int? | 검토 대기 중에만. 금액을 모르거나 충돌할 때 사용자가 정함 |
| `reminder_enabled` | bool? | 수령 확인 알림. `false`면 D+1 tick이 SILENT `reminder_off` |

**receipts** (`ReceiptIn`): `receipt_id`, `amount`(>0), `on`(date), `evidence_ref?`, `evidence_hash?` (둘 다 채우거나 둘 다 비움)

**answer** (`AnswerIn`)

| `answer` | 추가 필드 | 결과 |
|---|---|---|
| `received` | `receipt?` (`ReceiptIn`) | 수령 있으면 receipts와 같음. 없으면 HOLD `receipt_unverified` |
| `not_received` | — | ACTION `not_received_followup` + 후속 문의 초안 1건(`case.artifact_ids`). 같은 버전에 대기 초안이 있으면 SILENT `duplicate_event` |
| `due_changed` | `new_due_on?` | 있으면 ACTION `correction_received`, `terms_version`+1. 없으면 HOLD `due_unresolved` |

모두 `expected_terms_version`이 필요하다. 완료된 약속에는 SILENT `already_completed`.

**check** (`CheckIn`): `as_of`(시간대 포함 시각), `replay_id?`(1–64자). `replay_id`가 있으면 재생 이벤트(`source_kind=replay`)이고 실제 점검과 키가 따로라 서로 막지 않는다. 같은 `replay_id`로 다시 돌리면 0건.

### 응답 모양

```jsonc
// Outcome
{
  "decision": "ACTION",
  "reasons": ["receipt_check_due"],
  "case": { "case_id": "rc-…", "event_id": "…", "refund_id": "rf-…", "decision": "ACTION",
            "reasons": ["receipt_check_due"], "summary": "…", "checklist": [], "artifact_ids": [],
            "supersedes_case_id": null, "created_at": "…" },
  "refund": { /* RefundView */ }
}
// RefundView
{
  "refund": { /* RefundPromise */ },
  "confirmed_received": 900000,       // 증빙 확인된 수령 합
  "remaining": 1020000,               // 금액 모르면 null
  "pending_terms": null,              // 확인 전 업체 정정 {reply_id, due_on, due_basis, amount, received_at}
  "followups": [ { "draft_id": "fd-…", "terms_version": 1, "body": "…", "status": "pending_approval", "created_at": "…" } ],
  "latest_case": { /* RefundCase */ },  // 가장 최근 판정 (같은 요청 재전송 SILENT duplicate_event는 건너뜀). 화면 단계·문구의 기준
  "replies": [ { "reply_id": "rp-1", "message_date": "2026-12-18", "reply_text": "…원문…",
                 "due_quote": "다음 주 금요일까지", "amount_quote": "192만 원",
                 "corrects_reply_id": null, "received_at": "…" } ],   // 받은 순서
  "terms_history": [ { "terms_version": 1, "due_on": "2026-12-25", "due_basis": "relative_resolved",
                       "amount": 1920000, "reply_id": "rp-1", "replaced_at": "…" } ],  // 바뀌기 전 조건. 비면 정정 없음
  "reminder_enabled": null,           // null = 안 고름(D+1에 물어봄), false = 끔
  "last_asked_at": null,              // D+1 수령 확인을 마지막으로 물은 기준 시각(as_of)
  "unused_value": 1920000,            // 출발 사건 미사용 금액 (답변 접수 때 받은 값, 없으면 null)
  "request_confirmed_at": "…"         // "실제로 요청했어요"를 확인한 시각 (확인 전이면 null)
}
// RefundDetail = RefundView + "cases": RefundCase[]  (오래된 것부터)
// CheckOut = { "events": EventEnvelope[], "outcomes": Outcome[] }
```

사용자 답변(`answer`)은 `EventKind`에 없어서 이벤트 봉투를 만들지 않는다. 그 판정의 `case.event_id`는 `answer-` 로 시작한다.

### 판정 사례 (테스트로 확인)

| 사례 | 입력 | 판정 |
|---|---|---|
| N6 후보 | 요청 확인 + 분명한 기한 | ACTION `promise_candidate` |
| S17-A | 예정 중, 예정일 다음 날 check | ACTION `receipt_check_due` |
| S17-B | 완료 뒤 check / answer / receipts | tick 0건 / SILENT `already_completed` |
| S17-C | "곧 처리해 드릴게요" | HOLD `due_unresolved` |
| S17-D | 192만 원 중 90만 원 증빙 | ACTION `partial_receipt`, `remaining`=1,020,000 |
| S17-E | 예정 중 "1월 8일로 변경" | ACTION `correction_received` → confirm 후 옛 기한 tick 0건 |
| S17-F | 다른 `receipt_id`로 같은 `evidence_hash` | SILENT `duplicate_event`, 합산 안 함 |
| S17-F' | 이번 기한에 이미 물어본 뒤 재생 tick | SILENT `already_asked_this_cycle` |
| S17-G | `request_confirmed=false` | HOLD `request_unconfirmed` |
| S17-H | 답변 금액 > `unused_value` | HOLD `amount_conflict` |
| S17-I | 확인된 수령 합 = 금액 | ACTION `fully_received`, `completed` |
| S17-P | A와 같고 `reminder_enabled=false`만 다름 | SILENT `reminder_off` |
| 금액 대조 | `candidate.amount` ≠ 원문 금액 | HOLD `amount_conflict`, 약속 금액은 원문 값 |

### 화면이 서버에서 받지 않는 것

- 업체 표시 이름(`business_name`): 서버는 `counterparty_ref`만 안다. 화면이 이용권 자료에서 찾는다
- 요청서 준비 날짜: S01 사건·요청서 쪽 정보다. 사건 API와 연결되면 그쪽에서 가져온다
- 단계(후보·예정·확인 대기·일부·완료): `refund.status` + `latest_case.reasons` + `confirmed_received`로 화면이 고른다. 완료는 `refund.status == "completed"`일 때만

## 오류 코드

본문: `{"error": "<코드>", "message": "<설명>", ...추가 필드}`. 입력 형식 오류(필드 누락·모르는 필드·음수 금액)는 FastAPI 기본 422(`detail`).

| HTTP | `error` | 언제 | 추가 필드 |
|---|---|---|---|
| 401 | (`detail`) | 세션 쿠키가 없거나, 서버에 없는(지어낸·만료·삭제된) 세션 | — |
| 404 | `not_found` | 약속이 없거나 다른 사용자의 것 | — |
| 409 | `stale_terms` | `expected_terms_version`이 현재와 다름 | `terms_version` |
| 409 | `request_unconfirmed` | 실제 요청 확인 없이 confirm | — |
| 409 | `due_required` | 기한 없이 confirm (`due_on`을 보내야 함) | — |
| 409 | `not_confirmable` | 완료·취소된 약속을 confirm | `status` |
| 409 | `not_active` | 검토 대기·취소 약속에 수령·답변 | `status` |
| 409 | `promise_exists` | 같은 사건에 진행 중 약속이 있는데 정정 아닌 새 답변 | `refund_id` |
| 409 | `correction_target_not_found` | 정정 대상 답변이 이 사용자에게 없음 | `reply_id` |
| 409 | `closed` | 끝난 약속에 업체 정정 | `status` |
| 409 | `reply_conflict` | 같은 `reply_id`로 다른 내용 | `refund_id` |
| 409 | `receipt_conflict` | 같은 `receipt_id`로 다른 금액·날짜·증빙 | `receipt_id` |
| 409 | `idempotency_key_reused` | 같은 Idempotency-Key로 다른 요청 | — |
| 422 | `quote_not_in_reply` | 인용이 답변 원문에 없음 | `quote` |
| 422 | `invalid_override` | 예정 중 약속의 confirm에 `due_on`·`amount` | — |

## curl 예시

로컬 서버: `cd backend && uv run uvicorn app.main:app --reload` (기본 http://127.0.0.1:8000).
아래 `rf-…`는 앞 응답의 `refund.refund.refund_id`로 바꾼다. 쿠키는 `-c`/`-b`로 파일(`jar.txt`)에 담아 이어 쓴다.

```bash
# 0) 게스트 세션 시작 → 201, Set-Cookie: kch_session=… (HttpOnly). 다시 부르면 200 created=false
curl -s -X POST http://127.0.0.1:8000/api/session -c jar.txt -b jar.txt

# 1) 업체 답변 접수 → 202, ACTION promise_candidate, pending_review
curl -s -X POST http://127.0.0.1:8000/api/cases/case-s01/refund-replies \
  -b jar.txt -H 'Content-Type: application/json' -H 'Idempotency-Key: reply-rp-1' \
  -d '{
    "reply_text": "회원님, 남은 금액 192만 원은 다음 주 금요일까지 환불해 드리겠습니다.",
    "candidate": {"reply_id": "rp-1", "message_date": "2026-12-18",
                  "due_quote": "다음 주 금요일까지", "amount_quote": "192만 원", "amount": 1920000},
    "pass_id": "pass_a", "counterparty_ref": "biz_a_pilates",
    "request_confirmed": true, "unused_value": 1920000
  }'

# 2) 사용자 확인 → active (기한 2026-12-25)
curl -s -X POST http://127.0.0.1:8000/api/refunds/rf-…/confirm \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{"expected_terms_version": 1}'

# 3) 예정일 다음 날 점검 → ACTION receipt_check_due (같은 as_of로 다시 부르면 0건)
curl -s -X POST http://127.0.0.1:8000/api/refunds/check \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{"as_of": "2026-12-26T09:00:00+09:00"}'

# 3') 시연 재생: 키가 따로라 tick은 나오지만, 3)에서 이미 물었으므로 SILENT already_asked_this_cycle
curl -s -X POST http://127.0.0.1:8000/api/refunds/check \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{"as_of": "2026-12-26T09:00:00+09:00", "replay_id": "S17-A"}'

# 4) 아직이에요 → 후속 문의 초안 (발송하지 않음)
curl -s -X POST http://127.0.0.1:8000/api/refunds/rf-…/answer \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{"answer": "not_received", "expected_terms_version": 1}'

# 5) 일부 수령 (증빙 포함) → ACTION partial_receipt
curl -s -X POST http://127.0.0.1:8000/api/refunds/rf-…/receipts \
  -b jar.txt -H 'Content-Type: application/json' -H 'Idempotency-Key: rcp-r1' \
  -d '{"receipt_id": "r1", "amount": 900000, "on": "2026-12-26",
       "evidence_ref": "transfer-1.png", "evidence_hash": "sha256:…"}'

# 6) 업체 정정 → ACTION correction_received, pending_terms에 대기, 옛 기한 초안 invalidated
curl -s -X POST http://127.0.0.1:8000/api/cases/case-s01/refund-replies \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{
    "reply_text": "안내드린 환불 일정이 1월 8일로 변경되었습니다.",
    "candidate": {"reply_id": "rp-2", "message_date": "2026-12-22",
                  "due_quote": "1월 8일로 변경되었습니다", "corrects_reply_id": "rp-1"},
    "pass_id": "pass_a", "counterparty_ref": "biz_a_pilates"
  }'

# 7) 정정 확인 → terms_version 2, 기한 2027-01-08. 옛 기한(12/25) tick은 더 나오지 않음
curl -s -X POST http://127.0.0.1:8000/api/refunds/rf-…/confirm \
  -b jar.txt -H 'Content-Type: application/json' \
  -d '{"expected_terms_version": 1}'

# 8) 조회
curl -s http://127.0.0.1:8000/api/refunds -b jar.txt
curl -s http://127.0.0.1:8000/api/refunds/rf-… -b jar.txt

# 9) 세션 끝내기 → 204. 이 사용자의 환불 기록도 지워지고 이후 요청은 401
curl -s -X DELETE http://127.0.0.1:8000/api/session -b jar.txt -c jar.txt
```

## 알려진 한계

- 저장소는 메모리 구현만 있다. 서버를 다시 켜면 사라진다. Postgres 구현은 같은 인터페이스(`RefundRepository.unit`)로 붙인다
- 세션 저장소(`app/session.py`, `app/api/session.py`)는 팀 브랜치 `feat/tech-session-isolation`에서 옮겨 온 것이다(바깥 모양 같음, 세션별 승인 저장소만 뺌). 팀 브랜치를 합칠 때는 그쪽 파일을 쓰고 `add_drop_listener`만 옮긴다. `get_owner`는 `sessions.get()`이 None인지만 보므로 그대로 동작한다
- 세션도 메모리에만 있다. 서버를 다시 켜면 모든 게스트가 401 → `POST /api/session`부터 다시 시작한다
- `unused_value`는 사건 저장소가 연결될 때까지 요청 본문으로 받는다 (서버 사실이 아닌 클라이언트 입력)
- 증빙 확인은 `evidence_ref` + `evidence_hash`가 있는지까지만 본다. 이체 내역 이미지의 금액·날짜를 서버가 대조하지 않는다
- 후속 문의 초안은 승인·모의 발송 흐름이 아직 없다 (초안 생성과 무효화까지만)
- 날짜 해석은 `resolve_due`가 아는 표현("M월 D일", "이번/다음 주 X요일", "내일", "모레")만 날짜로 바꾼다. 나머지는 HOLD

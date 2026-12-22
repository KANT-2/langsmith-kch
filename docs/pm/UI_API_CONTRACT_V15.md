# 떼돈 v1.5 — Claude UI/UX 개편용 API 계약 (V15)

> 기준 브랜치: `feat/v15-rc-final` (main `38ff47e` 위에 `#93`~`#99` 통합: `#93 c0101c6`, `#94 3fe498a`, `#97 157ab53`, `#95 481f524`, `#96 10a9444`, `#98 6172093`, `#99 b9eddf9`)
> 이 문서의 모든 필드·상태·오류 코드는 **이 통합 후보의 실제 백엔드 코드**에서 확인했다. 전체 엔드포인트 목록은 [`docs/api.md`](../api.md), JSON Schema는 [`docs/schemas/`](../schemas/)에 있다.
> 이번 작업에서 백엔드는 **기존 응답에 누락 필드만 추가**했다(§11). 기존 필드 이름·의미·상태 코드는 바꾸지 않았다.

## 0. 공통 원칙 — UI가 계산하지 않는 것

| 항목 | 서버가 주는 값 (UI는 그대로 표시) |
|---|---|
| 금액·잔액·진행률 | `expected_refund_amount`, `received_amount`, `remaining_amount`, `progress_pct`, `balance`, `repayment_progress.*`, `money.unused_value`, `money.remaining_installment_principal`, `recovery-comparison.routes[].amount` |
| 완료·해결 여부 | `RefundCheck.status`, `Loan.status`, `Goal.status`, `Case.decision`, `Draft.status`, `goal.needs_approval`, `goal.needs_user_confirmation` |
| 다음 행동·이동 경로 | `goal.next_action`, `priorities[].action_label`, `priorities[].href`, `notifications[].action_label`, `notifications[].route`, `notifications[].priority` |
| 횟수·기간·예측 | `usage-pace`의 `total_sessions`, `used_sessions`, `remaining_sessions`, `days_left`, `exhaust_on`, `status`, `projected_*`, `message` |
| 마감일 | `due_on`, `expires_on`, `next_billing_on`, `expected_refund_on`, `next_check_on`, `briefings/weekly.deadlines[].date` |

- **모르는 값은 `null`(또는 상태 `unknown`)이다. `0`·`false`·"완료"로 바꿔 표시하지 않는다.** (예: `progress_pct: null` → "아직 확인 전", `balance: null` → "미확인", `days_left: null` → "기간 미확인")
- 금액은 전부 **정수 원(KRW)**. 날짜는 `YYYY-MM-DD`, 시각은 시간대가 붙은 ISO-8601(서버 저장은 주로 `+09:00` KST).
- 모든 `/api/*` 요청은 **세션 쿠키(`kch_session`, HttpOnly)** 가 필요하다. `fetch(..., {credentials: "include", cache: "no-store"})`, SSE는 `new EventSource(url, {withCredentials: true})`.
- 다른 세션의 사건·요청서·이용권은 **404**(존재를 숨김). 권한 없음은 403.

### 0.1 오류 본문 두 가지 모양

1. **업무 오류** (409·일부 404·422·429): `{"error": "<코드>", "detail": "<한국어 문장>", ...추가 필드}`
   - 예: `{"error":"stale","detail":"...","draft":{…},"new_case_id":null,"new_draft_id":"draft-…"}`
   - 추가 필드는 엔드포인트별 표에 적었다(예: `invalid_amount` → `expected_refund_amount`, `received_amount`, `remaining_amount`).
2. **FastAPI 기본** — 세션 401(`{"detail":"세션이 없거나 만료됐어요. …"}`), 요청 검증 422(`{"detail":[{loc,msg,type}]}`), 단순 404(`{"detail":"..."}`).

프론트 `ApiError`(`frontend/lib/api.ts`)는 `status`와 본문 `data`를 들고 있고, `error.data.error` 코드로 문구를 고른다. 새 UI도 같은 규칙을 따르면 된다.

### 0.2 세션·로딩·빈 상태·재시도 계약 (자세한 것은 §10)

| 상황 | 계약 |
|---|---|
| 앱 첫 진입 | `POST /api/session` 한 번. 살아 있는 쿠키가 있으면 `200 {created:false, expires_in_s}`, 새로 만들면 `201 {created:true, expires_in_s}`. 같은 요청을 동시에 여러 번 보내도 되지만 화면은 한 번만 보낸다 |
| 세션 만료(401) | 요청이 401을 받으면 **진행 중 쓰기(승인·응답)를 다시 보내지 말고** 세션을 새로 시작해 화면을 다시 읽는다. 화면에 "세션이 끝났어요. 홈에서 다시 시작해 주세요." |
| 로딩 | 목록·상세는 화면이 직접 표시. 사건 상세를 처음 열면 `GET /api/cases/{id}`가 `202 {"status":"running","case_id"}`이거나 SSE 단계 이벤트로 진행을 보여 준다(§10.4) |
| 빈 상태 | 목록은 `[]`(또는 `{"items":[],"unread":0}`)로 온다. **404는 목록이 비었을 때가 아니라 단건 자원이 없을 때만** 온다. 빈 문구는 "0%"·"완료" 같은 추정 대신 "아직 없어요/기록 전이에요" |
| 5xx·네트워크 오류 | 읽기는 같은 요청을 사용자 동작(다시 시도 버튼)으로 1회 다시 할 수 있다. 쓰기는 화면 상태를 다시 읽고 사용자가 다시 누를 때만 보낸다 |
| `409 busy` | 같은 이용권의 새 공지를 처리 중. `retry_after_s`(보통 2초) 또는 SSE `case.done` 뒤 한 번만 다시 시도 |
| `409 stale` | 최신 상태를 다시 받아 보여준다(`new_case_id`/`new_draft_id`/`current_version`/`latest`). 자동 재전송 금지 |
| 429·503 | `Retry-After` 헤더(초)가 있으면 그 시간을 안내하고 자동 반복하지 않는다. 없으면 잠시 뒤 다시 시도 안내 |
| `429 service_budget_exceeded` | 오늘 서비스 전체 AI 한도. `Retry-After: 3600`. 세션을 새로 만들어도 같은 응답 |

---

## 1. 환불 · 상환

### 1.1 환불 (H9 환불 예정일 경과 확인) — `app/api/refunds.py`, `app/schemas/refund.py`

| 요청 | 성공 | 실패 / 규칙 |
|---|---|---|
| `PUT /api/cases/{case_id}/refund-plan` `{"expected_refund_on":"YYYY-MM-DD","route"?:Route}` | `200 RefundCheck` | 404 사건 없음 · 409 `not_refund_case`(요청서 경로 없는 사건) / `already_resolved` / `superseded` · 422 `invalid_route`(+`routes[]`) |
| `GET /api/cases/{case_id}/refund-plan` | `200 RefundCheck` | 기록 전이면 **404** (빈 상태) |
| `POST /api/passes/refund-checks` `{"as_of"?:ISO8601,"replay_id"?:str}` | `200 {as_of,count,events[],checks[{case_id,round,event_id}]}` | 예정일이 지난(당일 제외) WAITING/LATER 건에 `prepay_refund_check` 이벤트·알림 N28 생성. 같은 키는 한 번만. 정정·대체 사건 자동 제외 |
| `GET /api/passes/refund-checks` | `200 {seen[],checks:RefundCheck[]}` | 세션의 전체 환불 확인 문서(읽기 전용) |
| `POST /api/cases/{case_id}/refund-check` `{"response":"received"\|"partial"\|"not_received"\|"later","received_amount"?:int,"at"?:ISO8601,"client_request_id"?:str(8–80)}` | `200` (§1.1.2 결과 모양) | 409 `no_refund_plan` / `not_due`(예정일 전) / `superseded` / `already_resolved` · 422 `amount_required` / `invalid_amount`(+금액 3필드) · `partial`에 `received_amount` 없으면 422 검증 오류 |
| `POST /api/cases/{case_id}/re-request` | `201 새 Draft`(`pending_approval`, `supersedes_draft_id`=보낸 초안) | 409 `no_sent_draft`(첫 요청서 승인 전이면 `pending_draft_id`·`next_action{type:"approve_draft",draft_id,label,href}`, 초안 없으면 `next_action{type:"prepare_draft",label,href}`) / `pending_draft`(+`draft_id`) / `superseded` / `already_resolved` |

#### 1.1.1 `RefundCheck` 필드 (GET·PUT 공통)

| 필드 | 의미와 기준 |
|---|---|
| `case_id`, `pass_id` | 사건·이용권 |
| `expected_refund_on` | 약속한(또는 현재 라운드의) 환불 예정일. 이 날이 **지나야** 확인을 여쭤본다 |
| `route` | 해결 기록에 남길 경로(`business` 등) |
| `status` | `waiting`(응답 전) / `received`(다 받음 → 해결 완료) / `partial`(일부 받음 → 남은 금액 계속) / `not_received`(못 받음 → 후속 조치) / `later`(나중에 → 유예) / `superseded`(정정·대체로 접힘) |
| `checked_event_id`, `checked_on`, `checked_at` | 예정일 경과로 **확인이 나간** 이벤트 id·기준 날짜·시각. `checked_event_id != null`이면 화면은 "확인을 여쭤본 상태"(알림 N28/응답 대기) |
| `responded_at` | 마지막 사용자 응답 시각 |
| `expected_refund_amount` | **최초 예상 환불액**(계약 기준 남은 수업 금액, `verify.money` 계산). 새 예정일을 다시 잡아도 바뀌지 않는다. 계산 불가면 `null` |
| `received_amount` | **확인된 누적 수령액**. `partial`을 여러 번 하면 합산되고, `received`면 최종 누적. 아직 받은 기록이 없으면 `null` |
| `remaining_amount` | `expected_refund_amount − received_amount`. 예상액을 받기 전에는 `null`, 다 받으면 `0` |
| **`progress_pct`** *(이번 보강)* | 서버 계산 진행률 0–100. `status == received`면 100, 그 외에는 최초 예상액과 누적 수령액이 **모두 알려진 경우에만** `floor(received / expected × 100)`(최대 100). 예상액을 모르거나 받은 기록이 없으면 `null` — **UI가 0%로 채우지 않는다** |
| **`next_check_on`** *(이번 보강)* | 다음에 앱이 확인할 날. `waiting`이면 `expected_refund_on`, `later`면 `snooze_until`, 그 외(`partial`·`not_received`·`received`·`superseded`)는 `null`. 이미 확인이 나간 뒤(`checked_event_id != null`)에는 예정일이 지난 날짜가 그대로 올 수 있으니 화면은 `checked_event_id`로 "확인 필요"를 판단한다 |
| `snooze_until` | `later` 응답 뒤 다시 여쭤볼 날(응답일 KST + 3일) |
| `reask_count` | `later` 뒤 다시 물어본 횟수 |
| `next_steps[]`, `next_steps_detail[]` | `not_received`/`partial` 뒤 A12/A13 후속 조치. 상세 각 항목 `{step, kind(re_request\|card_installment\|card_dispute\|consumer_agency), code(A12\|A13 화면 묶음 코드 — 단계별 고유 ID는 kind), title, detail, action, available}` |
| `installment_dispute` | 카드 할부 항변 정보 `{months, paid_count, remaining_count, remaining_amount, next_billing_on}` 또는 `null` |
| `history[]` | 지난 응답(회차별). `{response, at, expected_refund_on, received_amount(그 회차에 받은 금액), remaining_amount, received_total(그 시점 누적), snooze_until, request_id}` |
| `created_at`, `updated_at` | 시각 |

**산정·변경 규칙**
- `PUT refund-plan`: 최초 예정액이 이미 있으면 그대로 유지하고 `received_amount`·`remaining_amount`도 유지한다. `status → waiting`, 같은 예정일이면 기존 확인 이력을 유지, 날짜가 바뀌면 확인 이력(`checked_*`)을 비우고 새 라운드 키로 다시 점검한다. 새 예정일 등록은 `received`만 막고 `partial`·`not_received`·`later` 뒤에는 허용(이력 보존).
- `received`: 남은 금액과 **1원이라도 다르면** 422 `invalid_amount`(해결로 기록하지 않음). 예상액도 입력 금액도 모르면 422 `amount_required`. 성공 시 `REFUND_RECEIVED(settles_all=true)` 해결 기록 · `received_amount`=누적 · `remaining_amount:0` · `progress_pct:100` · `next_check_on:null` · 알림 N30. 이후 같은 이용권 공지는 SILENT(`already_resolved`).
- `partial`: `0 < 금액 < 남은 금액`만 허용(남은 금액과 같거나 크면 422 `invalid_amount`). 누적 합산 · `remaining_amount` 계산 · 알림 N29. 해결 기록은 `settles_all=false`.
- `not_received`: `status:"follow_up"`, A12/A13 저장, 남은 금액 유지.
- `later`: `status:"later"`, `snooze_until = 응답일(KST)+3일`, `next_check_on = snooze_until`. 그날 tick이 새 라운드로 다시 묻는다.
- **중복 방지**: 같은 응답을 다시 눌러도 같은 결과(`responded_at` 유지). `client_request_id`가 같으면 같은 입금으로 보고, 다른 id는 같은 금액이라도 새 입금으로 센다. `partial` 응답에 `client_request_id`를 꼭 넣는다.

#### 1.1.2 `POST /api/cases/{case_id}/refund-check` 결과 모양

```json
{
  "case_id": "case-…", "pass_id": "pass-a", "expected_refund_on": "2027-01-20", "route": "business",
  "response": "partial", "status": "partial", "settles_all": false, "silent_after": false,
  "next_steps": ["…"], "next_steps_detail": [{ "step": 1, "kind": "re_request", "code": "A12", "title": "…", "detail": "…", "action": "…", "available": true }],
  "installment_dispute": null,
  "expected_refund_amount": 1920000, "received_amount": 300000, "remaining_amount": 1620000,
  "progress_pct": 15, "next_check_on": null, "snooze_until": null, "responded_at": "2026-12-22T10:42:06+09:00",
  "notifications": ["N29"], "catalog_codes": ["N29"]
}
```
- `status`: `resolved`(received) / `partial` / `follow_up`(not_received) / `snoozed`(later). `response`는 저장된 `RefundCheck.status` 값.
- `response: "received"`일 때 `progress_pct`는 100, `remaining_amount`는 0.

### 1.2 상환 (빌려준 돈) — `app/api/loans.py`, `app/loans/service.py`

| 요청 | 성공 | 실패 / 규칙 |
|---|---|---|
| `GET /api/loans` | `200 LoanView[]` (각 항목에 `cases` 없음) | — |
| `GET /api/loans/{loan_id}` | `200 LoanView` + `cases: [{case, meta}]` | 404 `not_found` |
| `POST /api/loans/{loan_id}/repayments` `{"amount":int,"on":"YYYY-MM-DD","evidence_ref":str,"principal_applied"?:int,"interest_applied"?:int}` | `200 LoanView` | 409 `not_active` / `duplicate_repayment` · 422 `invalid_repayment` / `overpaid` |
| `POST /api/loans/{loan_id}/confirmations` | `200` (양측 확인이 같은 버전·해시에 모이면 `status:"completed"`) | 409 등 코드 |

**`LoanView` 필드**

| 필드 | 의미와 기준 |
|---|---|
| `loan` | `LoanAgreement`: `loan_id, owner_id, role(lender\|borrower), counterparty_ref, principal(원금\|null), due_on, interest{kind, annual_rate_pct, basis_ref}, funded_status, terms_version, repayment_version, status(pending_review\|active\|completed\|cancelled), repayments[{repayment_id, amount, on, evidence_ref, principal_applied, interest_applied, status(pending\|confirmed\|reversed)}]` |
| `balance` | `principal − confirmed_principal_paid`. **증빙 확인(`confirmed`)된 원금 상환만 뺀다.** 원금을 모르면 `null` |
| **`repayment_progress`** *(이번 보강)* | `{principal, confirmed_received_amount, confirmed_principal_paid, pending_amount, balance, progress_pct, next_check_on}` |
| `repayment_snapshot` | `{version, hash}` — 양측 확인 대상 버전 |
| `preference` | `{reminder:"d3"\|"d0"\|"off"\|null, tone, goal:"deadline_matters"\|"flexible"\|null, version}` |

- `repayment_progress.confirmed_received_amount`: 증빙 확인된 상환 **금액 합계**(원금+이자 배분 포함).
- `repayment_progress.confirmed_principal_paid`: 그중 **원금**으로 들어간 합(잔액 계산에 쓰는 값). 무이자 명시면 확인된 상환 전액이 원금.
- `repayment_progress.pending_amount`: 기록됐지만 아직 확인 전(`pending`)인 상환 합계 — **잔액에서 빼지 않는다.**
- `repayment_progress.progress_pct`: `completed`면 100, 그 외에는 원금과 확인된 원금 상환이 알려진 경우에만 `floor(confirmed_principal_paid / principal × 100)`, 원금을 모르면 `null`.
- `repayment_progress.next_check_on`: `status == active`면 `due_on`, 끝났거나 검토 전이면 `null`.
- **완료 판정은 서버의 `loan.status == "completed"`만 신뢰한다.** 잔액이 0이어도 양측 확인 전에는 완료가 아니다.

### 1.3 환불·상환 공통 상태·재시도

- 환불 기록 전(404) → 빈 상태 "아직 환불 예정일을 적지 않았어요" + 예정일 입력(PUT).
- 확인 요청이 오기 전(`checked_event_id == null`)에는 `POST refund-check`가 409 `not_due` — 확인 폼을 미리 열지 않는다.
- 401 → §10.2. 쓰기 실패(5xx/네트워크)는 자동 재전송하지 않고 결과를 GET으로 다시 읽어 확인한다.

---

## 2. 이용권

`app/api/passes.py`, `app/schemas/pass_.py`, `app/p0b/prevention.py`

| 요청 | 성공 | 실패 |
|---|---|---|
| `GET /api/passes` | `200 Pass[]` | 401 |
| `GET /api/passes/{pass_id}` | `200 Pass` | 404 `not_found` |
| `POST /api/passes` | `201 Pass` | 409 `pass_exists`, 422 검증 |
| `PATCH /api/passes/{pass_id}` `{"expected_version":int, "contract"?:…, "payment"?:…, "business"?:…, "usage"?:…}` | `200 Pass` (`contract.version` +1) | 409 `stale`(+`current_version`,`latest`) · 422 `invalid_pass`(+`errors[]`) · 404 |
| `POST /api/passes/{pass_id}/usage` `{"delta"?:1}` \| `{"sessions"?:1}` \| `{"used_sessions"?:int}` (빈 본문=1회) | `200 Pass` | 422 `invalid_usage` · 409 `stale` |
| `GET /api/passes/{pass_id}/usage-pace?as_of=YYYY-MM-DD` | `200` (§2.2) | 404 `not_found` |

### 2.1 `Pass` (원본 기록 — 계산값을 저장하지 않는다)

- `pass_id`, `member{member_id, display_name}`, `business{business_id, name, branch, biz_reg_no}`
- `contract{product_name, total_sessions(≥1\|null), price(≥0\|null), signed_on, expires_on\|null, prepayment_guarantee(unknown\|not_stated\|stated\|verified), clauses[{clause_id, title, text}], version}`
- `payment{method(card_installment\|card_lump_sum\|bank_transfer\|cash), amount, paid_on, card_label, installment: {months, paid_count, next_billing_on}\|null}`
- `usage{used_sessions(int\|null), last_used_on\|null}`
- `resolutions[{kind(refund_received\|installment_stopped\|successor_accepted\|claim_filed), route, settles_all, recorded_at, note}]`

`total_sessions`·`price`·`used_sessions`가 `null`이면 "미확인"이다(0이 아니다). 남은 횟수·금액·속도 예측은 서버 계산 엔드포인트(§2.2, `usage-pace`)를 쓴다.

### 2.2 `GET /api/passes/{pass_id}/usage-pace` — 전체/사용/남은 횟수 · 남은 기간 · 소진 예상

| 필드 | 의미와 기준 |
|---|---|
| `pass_id`, `as_of`, `expires_on` | 기준 날짜는 `as_of`(쿼리, 없으면 오늘 KST) |
| **`total_sessions`**, **`used_sessions`**, **`remaining_sessions`** *(이번 보강으로 항상 포함)* | `max(total − used, 0)`. total 또는 used를 모르면 `null`. 만료일이 없어도 이 세 값은 서버가 계산해 준다 |
| **`days_left`** *(이번 보강)* | `(expires_on − as_of).days`. 만료일이 없으면 `null`, 이미 지났으면 음수 |
| `status` | `unknown`(예측 불가) / `expired` / `all_used` / `insufficient_data` / `likely_exhaust`(이 속도면 만료 전에 다 씀) / `likely_unused`(다 못 쓰고 남음) |
| `reason` | `unknown`·`insufficient_data`일 때: `no_expiry_date` / `missing_usage` / `insufficient_usage_history` / `expired` / `all_used` |
| `message` | 화면에 그대로 보여 줄 서버 문장 |
| `method` | `usage_log_rate`(실사용 로그 두 점 사이) / `contract_elapsed_rate`(계약일→마지막 이용) / `null` |
| `sample` | `{events, span_days, used_in_span}` — 예측 표본 |
| `rate_per_week`, `scope:"count_only"` | 예측일 때만 |
| `projected_used_at_expiry`, `projected_unused_sessions`, `projected_unused_value` | 예측일 때만(금액은 단순 환산, 가격을 모르면 0) |
| `will_exhaust_before_expiry`, `exhaust_on` | 예측일 때만. `exhaust_on`은 `likely_exhaust`일 때 날짜, 아니면 `null` |
| `confidence` | `low`(관측 7일 미만) / `medium`(<21일) / `high` |
| `basis` | 계산 근거 문장 |

**규칙**
- 예측은 **관측 기간 3일 이상 + 이용 증가 > 0**일 때만 한다. 아니면 숫자를 만들지 않고 `insufficient_data`와 `message`만 준다. UI는 이때 "기록이 부족해 예측하지 않아요"를 보여 준다.
- `status`가 `likely_exhaust`/`likely_unused`일 때만 소진 예상(`exhaust_on`/`projected_*`)을 표시한다.
- `remaining_sessions`·`days_left`·`exhaust_on`은 다시 계산하지 않는다.

---

## 3. 맡긴 일 (목표)

`app/api/goals.py`, `app/tasks/lifecycle.py`, `app/tasks/loan_goal.py`

### 3.1 선결제 목표 — `/api/goals*`

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/goals` `{"case_id":str,"start_paused"?:bool,"idempotency_key"?:str(≤80)}` | `201` 새 Goal / `200` 같은 사건의 진행 중 Goal | 404 `case_not_found` · 409 기타 `GoalError` |
| `GET /api/goals` | `200 Goal[]` — `priority()` 순(기한 지남→승인 필요→확인 필요(on_hold)→기한 순) | — |
| `GET /api/goals/{goal_id}` | `200 Goal` | 404 `goal_not_found` |
| `POST /api/goals/{goal_id}/advance` | `200 Goal` — 지금 다시 확인(같은 관측이면 도구·모델 호출 0) | 404 |
| `POST /api/goals/{goal_id}/pause` | `200 Goal` (`status:"paused"`) | 404 |
| `POST /api/goals/{goal_id}/resume` | `200 Goal` (이어서 `advance`) | 404 · 409 `restricted` |
| `POST /api/goals/{goal_id}/cancel` | `200 Goal` (`status:"cancelled"`) | 404 |
| `PUT /api/goals/{goal_id}/limits` / `PUT /api/goals/{goal_id}/policy` | `200 Goal` | 409 `stale`, 422 `confirmation_required` |

**`Goal` 필드** (실제 응답 키 순)

| 필드 | 의미 |
|---|---|
| `goal_id`, `kind`(`refund_recovery`), `title`, `pass_id`, `case_ids[]`, `done_condition` | 기본 정보. `case_ids[-1]`이 현재 기준 사건 |
| `status` | `replan_needed`(계획 전) / `running` / `retrying`(도구 1회 실패, 다음 확인에 재시도) / `waiting_approval`(승인 대기) / `waiting_external`(응답·입금 대기) / `partial`(일부 환불 받음) / `on_hold`(막힘·사람 확인 필요) / `paused`(사용자가 멈춤) / `completed` / `cancelled` |
| `plan_version`, `plan_history[]` | 계획 버전 |
| `steps[]` | `{step_id, kind, title, status(pending\|running\|done\|waiting_approval\|waiting_external\|blocked\|failed\|skipped\|cancelled), tools[], evidence[{tool, ok, error?}], result{}, attempts, error, started_at, finished_at}` |
| `replan_reasons[]` | `{at, version, reason}` — 계획이 바뀐 이유 |
| `approval` | `{draft_ids[], plan_version, approved_draft_ids[]}` |
| `next_check_on` | 다음 확인 날짜(예: 환불 예정일) 또는 `null` |
| `planner` | `{kind:"rules"\|"deep_agents", model_calls}` |
| `created_at`, `updated_at`, `completed_at` | 시각 |
| `history[]` | `{at, message, step?}` — 처리 기록 |
| `report` | `{completed, skipped, calls, success, replans, failures}` |
| `policy` | `{reply_days(7), max_follow_ups(3), follow_up_gap_days(7)}` |
| `follow_ups_sent`, `idempotency_key`, `version` | — |
| **`progress`** | `{done, total, current, current_title}` — `done`은 **`done`+`skipped`**(생략 포함), `current`는 완료·생략·취소가 아닌 첫 단계의 `kind`, **`current_title`** *(이번 보강)*은 그 단계 제목. 없으면 둘 다 `null` |
| `needs_approval` | `status == waiting_approval` |
| **`needs_user_confirmation`** *(이번 보강)* | **`status in ("waiting_approval","on_hold")`** — 사용자가 승인하거나 막힌 정보를 확인해야 하는 상태 |
| **`next_action`** *(이번 보강)* | 지금 사용자가 할 다음 행동 또는 `null`(아래 표) |

**`next_action` 계약**

| `kind` | 언제 | 필드 | `href`(현재 화면 경로) |
|---|---|---|---|
| `approve_draft` | `status == waiting_approval` | `label:"요청서 검토하고 승인하기"`, `draft_id`(승인 대기 초안), `case_id`, `step_id` | `/cases/{case_id}` |
| `resolve_blocker` | `status == on_hold` | `label` = 막힌 단계의 `error` 또는 `result.need`(없으면 "확인할 정보를 알려 주세요"), `step_id`, `case_id` | `/goals/{goal_id}` |
| `resume` | `status == paused` | `label:"다시 이어 가기"` | `/goals/{goal_id}` |
| `null` | 그 외(`running`/`waiting_external`/`partial`/`retrying`/`replan_needed`/`completed`/`cancelled`) | — | — |

- **승인·발송은 여기서 하지 않는다.** `approve_draft`면 초안 화면에서 `POST /api/drafts/{id}/approve`(§ 공개 API 문서)를 쓴다. `goal.needs_approval`만 보고 승인하지 않는다.
- 완료 여부는 `status == "completed"`만. `progress.done/total`로 "완료"를 만들지 않는다(건너뜀 포함 수치).

### 3.2 차용 목표 — `/api/loan-goals*`

| 요청 | 성공 |
|---|---|
| `POST /api/loan-goals` `{"loan_id":str}` | `201 LoanGoal` (같은 약속 진행 중이면 그 목표) |
| `GET /api/loan-goals` | `200 LoanGoal[]` |
| `POST /api/loan-goals/{goal_id}/advance` | `200 LoanGoal` |
| `POST /api/loan-goals/{goal_id}/cancel` | `200 LoanGoal` |

**`LoanGoal` 필드**: `goal_id, loan_id, title("빌려준 돈 끝까지 받기"), status(running\|waiting_external\|partial\|on_hold\|completed\|cancelled), plan_version, steps[{kind,title,status,result}], history[], replan_reasons[], created_at, updated_at, next_check_on, progress{done,total}, needs_user_confirmation(이번 보강), next_action(이번 보강)`.
- `needs_user_confirmation = status == "on_hold"`.
- `next_action`: `on_hold`일 때 `{kind:"resolve_blocker", label, loan_id, step_id, href:"/loans/{loan_id}"}`, 아니면 `null`.
- `progress.done`은 `status == "done"`만 센다.

### 3.3 오류·빈 상태·재시도

- 목표가 없으면 `GET /api/goals` → `[]` (빈 상태 "아직 맡긴 일이 없어요").
- `POST /api/goals/{id}/advance`가 같은 관측이면 `updated_at`이 그대로이고 도구 호출 0 — 여러 번 눌러도 비용이 들지 않지만 버튼은 요청 중 비활성화한다.
- 409 `stale`(limits/policy) → 다시 읽고 `version`을 맞춘다. `restricted` → 위임 범위·종료일 확인.

---

## 4. 위험 (발생 이유 · 근거 · 실제 행동 마감일 · 추천 대안)

위험 카드는 **하나의 전용 엔드포인트가 아니라 기존 사건·이용권 계약·환불 확인·기간 목록의 서버 값을 조합**한다. 아래 대응표대로 읽고, **표에 없는 값(마감일·금액)을 추정해 만들지 않는다.**

### 4.1 `GET /api/cases/{case_id}` — `Case` (`app/schemas/case.py`)

| 필드 | 의미 |
|---|---|
| `decision` | `ACTION`(요청서·알림) / `HOLD`(확인 필요) / `SILENT`(조용히 넘김) |
| `reasons[]` | 판정 이유 코드(`ReasonCode` — `app/schemas/common.py`). 예: `closure_with_remaining`, `expiry_shortened`, `missing_notice_source`, `status_conflict`, `citation_not_verified`, `recommend_declined`, `already_resolved`, `no_remaining_sessions` … |
| `summary` | 화면 한 줄 요약(서버 작성) |
| `classification` | `{notice_type(closure\|suspension\|transfer\|rumor\|other), effective_on, ends_on, successor_name, is_official, evidence_quote}` 또는 `null`(사전 차단에서 멈춘 경우) — **공지에서 읽은 사실 + 원문 발췌** |
| `money` | `{unused_value, remaining_installment_principal, next_billing_on, remaining_sessions, basis}` — 서로 다른 돈이라 **합산 금지**, `basis`가 계산 근거 |
| `routes[]`, `excluded_routes[{route, reason}]` | 이 사건에서 준비한 경로 / 뺀 경로와 이유 |
| `checklist[]` | 사용자가 확인할 것(HOLD면 필수, ACTION이면 참고) |
| `draft_ids[]`, `recommendation`, `supersedes_case_id`, `created_at` | — |

- 진행 중(아직 판단 전) 사건을 GET하면 `202 {"status":"running","case_id"}`. 실패는 `500 {"status":"error","detail"}`.
- 정정으로 대체된 사건은 최신 사건의 `supersedes_case_id`로 찾는다.

### 4.2 네 가지 하위 요소를 어디서 읽나

| 화면 요소 | 출처 (서버 값만 표시) |
|---|---|
| **발생 이유** | `Case.decision` + `Case.reasons[]`(코드) + `Case.summary`. 빌려준 돈은 `LoanCase.case.decision/reasons/summary` |
| **근거** | ① `Case.money.basis`(금액 계산 근거) ② `Case.classification.evidence_quote`(공지 원문 발췌) ③ 요청서 `Draft.citations[]`(원문 검증된 인용: `citation_id, source_id, article, quote, source_version`)·`Draft.evidence[]` ④ `GET /api/passes/{pass_id}/source-claims`(출처별 주장 지도, `claims[]`, `conflicts[{kind, claims, action}]`) ⑤ `GET /api/cases/{case_id}/correction-impact`(정정 전후 무엇이 무효/유지인지) ⑥ 계약서 조항 `Pass.contract.clauses[]` / `GET /api/passes/{id}/clauses/verify`(`quote_verified`) |
| **실제 행동 마감일** | 서버가 가진 날짜만: `Pass.contract.expires_on`(이용 기한) · `Pass.payment.installment.next_billing_on`(다음 할부 청구일) · `RefundCheck.next_check_on`/`expected_refund_on`(환불 예정일, 없으면 `null`) · `Loan.due_on`(상환일) · `Goal.next_check_on`(다음 확인일) · `GET /api/briefings/weekly.deadlines[]`(이번 주 기한: `{type(pass_expiry\|installment\|refund_expected\|loan_due), code, pass_id?, case_id?, loan_id?, business?, title, date, remaining_count?, remaining_amount?, status?}`) |
| **추천 대안** | ① `Case.routes[]`(이 사건의 경로)와 `excluded_routes[]`(제외 이유) ② `GET /api/cases/{case_id}/recovery-comparison`(경로별 회수 가능액 비교) ③ `GET /api/cases/{case_id}/dispute-routes`(분쟁 경로 안내) ④ 거절한 같은 조건 추천은 7일 쿨다운(`GET /api/passes/{id}/declines`) |

**`recovery-comparison` 응답**
- `case_id, pass_id, decision`
- `routes[]`: `{route, label, in_case, available, resolved, filed, excluded_reason, amount, known, value_kind(money\|sessions\|none), remaining_sessions?, reason, basis, time_cost{minutes, time_cost_krw}}`
- `sum_allowed:false`, `sum_note`("서로 다른 경로의 금액은 같은 돈이 아니어서 합산하지 않아요"), `money`(MoneySummary), `user_choice_remains:true`
- `time_cost`: `{hourly_value_krw, recommendation(proceed\|silent_suggestion\|unknown), best_route, max_known_amount, message, routes{<route>:{minutes, time_cost_krw, net_krw}}, user_choice_remains}`
- 화면은 `available`인 경로와 `excluded_reason` 있는 경로를 구분해 보여 주고, **여러 경로 금액을 더하지 않는다**(`sum_allowed:false`).

**`dispute-routes` 응답**: `{case_id, pass_id, settled, decision, routes[{route, title, available, already_filed, unavailable_reason, basis[], steps[{step,title,detail}], contacts[{name,number}], required_docs[]}], money, note}`. `settled:true`면 안내를 멈춘다.

**오류·빈 상태**: 경로 없음/자료 없음은 각 목록이 `[]` 또는 `null`. `GET /api/cases/{id}` 404(없는 사건), 202(처리 중). `recovery-comparison`·`dispute-routes`는 사건이 없으면 404 `not_found`.

> **현재 공백(인계)**: 계약 조항·법령에서 계산하는 "계약상 행동 마감일 8종"은 이 통합 후보(#93~#99)에 없다. 현재는 위 6개 서버 날짜와 `briefings/weekly.deadlines`만 실제 마감일로 표시하고, 없으면 "확인 필요/미확인"으로 둔다. C 트랙(계약 기반 예방 관리)이 API를 추가하면 이 절에 연결한다.

---

## 5. 홈 — 오늘 가장 중요한 행동 1가지와 선택 이유

### 5.1 `GET /api/priorities` — `app/api/goals.py` → `app/tasks/insights.py::cross_priorities`

이용권 목표 · 차용 목표 · 목표 없는 열린 ACTION 사건을 **서버가 한 줄로 정렬**해 돌려준다. **배열의 첫 항목(`rank == 1`)이 오늘 가장 중요한 행동 1가지**이고, `why[]`가 선택 이유다. 숨김 없음(모든 항목을 이유와 함께).

```json
[{
  "kind": "pass_goal", "id": "goal-…", "title": "선결제 이용권 환불 끝까지 챙기기",
  "href": "/goals/goal-…", "action_label": "요청서 검토하고 승인하기",
  "status": "waiting_approval", "due": null, "amount": 1920000,
  "needs_approval": true, "needs_user_confirmation": true, "deadline_matters": false,
  "rank": 1, "why": ["승인이 필요해요", "걸린 금액 1,920,000원"]
}]
```

| 필드 | 의미 |
|---|---|
| `kind` | `pass_goal`(이용권 맡긴 일) / `loan_goal`(빌려준 돈 맡긴 일) / `case`(목표 없는 열린 사건) |
| `id` | 목표 id 또는 사건 id |
| **`title`** *(보강)* | 목표 제목 / 사건 요약 |
| **`href`** *(보강)* | 화면 경로: `/goals/{id}` · `/loans/{loan_id}` · `/cases/{id}` |
| **`action_label`** *(보강)* | 지금 할 행동 문구(서버가 상태로 결정) |
| `status` | 목표 상태 또는 `"action_open"` |
| `due` | 다음 확인일·기한(없으면 `null`) |
| `amount` | 걸린 금액(미사용 가치/차용 잔액, 모르면 `null`) |
| `needs_approval` | 승인 대기 여부 |
| **`needs_user_confirmation`** *(보강)* | 사용자 확인이 필요한지(승인 대기·on_hold) |
| `deadline_matters` | 차용 목표에서 "기한이 중요" 확인된 경우 |
| `rank` | 1부터 |
| `why[]` | 선택 이유 문장(예: "확인할 날이 지났어요", "다음 확인 2027-01-10", "승인이 필요해요", "확인할 정보가 있어요", "기한이 중요하다고 고르셨어요", "걸린 금액 1,920,000원") |

**정렬 기준(서버)**: ① 기한 지남(`due <= 오늘`) → ② 승인 필요 → ③ `on_hold` → ④ 나머지, 같은 묶음에서 ⑤ `deadline_matters` 먼저 → ⑥ `due` 빠른 순 → ⑦ `amount` 큰 순. 완료·취소 목표는 제외.

- 빈 배열 `[]` → "오늘 바로 확인할 일은 없어요" (0건을 억지로 만들지 않는다).
- 화면은 `[0]`을 히어로 카드로, 나머지를 목록으로 쓴다. `why`가 비면 "기다리는 중".

### 5.2 홈을 이루는 다른 서버 값

| 영역 | 엔드포인트 / 필드 |
|---|---|
| 오늘의 브리핑 숫자 | `GET /api/cases`의 `decision`(ACTION/HOLD/SILENT) — 대체: `GET /api/notifications.unread`, `GET /api/briefings/weekly.counts` |
| 이번 주 기한·환불 | `GET /api/briefings/weekly` → `counts{deadlines, refunds_in_progress, refunds_partial, …}`, `deadlines[]` |
| 맡긴 일 | `GET /api/goals` → `next_action`, `needs_user_confirmation`, `progress` |
| 약속 | `GET /api/passes`(원본), `GET /api/loans` → `balance`, `repayment_progress` |
| 알림 | `GET /api/notifications` → `items`, `unread` (항목의 `priority`, `action_label`, `route`) |
| 실측 성과 | `GET /api/impact/summary` (§9) |

---

## 6. 알림

`app/api/notifications.py`, `app/notifications/catalog.py`, `app/notifications/store.py`

### 6.1 `GET /api/notifications?at=ISO8601`

`200 {"items": Notification[], "unread": int}` — `at`을 주면 그 시각 기준 `user_snooze` 중인 항목을 숨긴다. 최신순(`created_at` 내림차순).

| 필드 | 의미 |
|---|---|
| `notification_id` | `ntf-…` |
| `code` | 카탈로그 코드 `N01`~`N50` (지금 데이터로 발행되는 코드: N01·N02·N03·N09·N10·N20·N23·N24·N25·N26·N27·N28·N29·N30·N36·N37 등) |
| `kind` | `action`(꼭 확인) / `confirm`(확인 필요·응답) / `info`(안내) |
| `title`, `body` | 서버 문구 그대로 |
| `target` | 진입 대상: `{type:"case", case_id, pass_id}` · `{type:"loan", loan_id, case_id}` · `{type:"refund", case_id, pass_id, expected_refund_on}` · `{type:"pass", pass_id}` · `{type:"draft", draft_id, case_id, pass_id}` · `{type:"goal", goal_id, case_id}` |
| `created_at` | 시각 |
| `read` | 읽음 여부 |
| **`priority`** *(이번 보강)* | 카탈로그 우선순위 `P0`(가장 높음)~`P4`, 모르는 코드면 `null` |
| **`classification`** *(이번 보강)* | `risk`(운영 종료 N20·환불 예정일 확인 N28 등 — 조용한 시간·일일 한도 예외) / `general` / `null` |
| **`action_label`** *(이번 보강)* | 필요한 행동 한 줄. 예: N20 "운영 종료 공지 확인하고 요청서 검토하기", N24 "확인 필요한 자료 보기", N25 "요청서 검토하고 승인하기", N27 "보낸 요청의 답변 확인하기", N28 "환불 받았는지 답하기", N36/N37 "상환일 확인하기". 모르는 코드는 `kind` 기준 기본 문구 |
| **`route`** *(이번 보강)* | 관련 화면 진입 경로(서버 계산): refund → `/cases/{case_id}/refund`, case → `/cases/{case_id}`, loan → `/loans/{loan_id}`, pass/draft → `/passes/{pass_id}`, goal(case_id 있음) → `/cases/{case_id}`. 대상이 없으면 `null` |

**규칙**
- 정정·대체된 사건의 옛 N20·N28, 해결된 이용권의 옛 N09/N10/N20, 모두 거절한 요청서의 N20은 목록에서 빠진다. 차용 알림은 조건 버전이 바뀌면 빠진다.
- `unread` = 목록에서 `read == false`인 개수(배지).
- 우선순위 정렬은 화면이 `priority`(P0→P4)와 `created_at`으로 할 수 있다. **P0(운영 종료) → P1(승인·확인 필요) → P2~P4(안내)** 순을 권장.

### 6.2 조작

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/notifications/{notification_id}/read` | `200 {notification_id, read:true}` | 404 알림 없음 |
| `POST /api/notifications/{id}/snooze` `{"reason"?: "user_snooze"\|"quiet_hours"\|"daily_limit", "days"?:1–30, "until"?:ISO8601, "at"?:ISO8601}` | `200 {notification_id, reason, defer_until, code, title, queued, duplicate}` | 404 · 422 `invalid_until` |
| `DELETE /api/notifications/{id}/snooze` | `200 {notification_id, cleared}` | — |
| `GET /api/notifications/queue?at=` | `200 {at, items, active, due}` | — |
| `GET /api/notifications/settings` | `200 {quiet_hours, daily_notification_limit, effective, profile_version}` | — |
| `PUT /api/notifications/settings` `{quiet_hours?, daily_notification_limit?}` | `200` | 422 `invalid_quiet_hours` / `invalid_daily_limit` |
| `POST /api/notifications/dispatch` `{"at"?, "commit"?:bool, "push"?:bool}` | `200 {at, quiet_hours, daily_notification_limit, overrides, sent_general_today, delivered[], held[], queue[], push[]}` | — |

- `user_snooze` 기본 7일, 7일 안 재요청은 더 짧게 당기지 않음(중복 `duplicate:true`).
- 알림함 빈 상태: `items:[]` → "알릴 일이 생기면 여기에 모아 둘게요. 조용히 지나간 일은 처리 기록에 남아요."

---

## 7. 기록 (시간순 처리 내역 + 상태 변경 이유)

### 7.1 `GET /api/records?case_id=`

`200 Record[]` — **저장된 순서(오래된 것 → 최신)** 로 온다(메모리·Postgres 모두 동일). 최신부터 보고 싶으면 화면이 뒤집는다. `case_id`를 주면 그 사건 기록만.

| 필드 | 의미 |
|---|---|
| `record_id` | `rec-…` |
| `case_id` | 이용권 사건 id, 차용 사건 id, 또는 `null`(약속과 무관한 기록) |
| `kind` | `notice_received`(공지 받음) / `decided`(판단·기록: ACTION/HOLD/SILENT, H9 응답, 차용 판단) / `draft_ready`(요청서 준비) / `approved` / `rejected` / `invalidated`(정정 등으로 무효) / `edited`(본문·정보 수정) / `mock_sent`(모의 발송함 저장) |
| `at` | 시각 |
| `message` | **서버가 쓴 처리 내역·상태 변경 이유**. 예: `"공지 notice-… 받음"`, `"ACTION: …"`, `"HOLD: …"`, `"H9 환불 확인: 일부만 받았어요 → 300,000원 받음 (누적 300,000원), 남은 금액 1,620,000원 계속 챙김"`, `"[차용 ACTION] 일부 상환 반영"` |

### 7.2 상태 변경 이유를 구조로 읽기

- 같은 사건의 **판정·이유 코드**는 `GET /api/cases/{case_id}`의 `decision`, `reasons[]`, `summary`(차용은 `GET /api/loans/{loan_id}`의 `cases[].case`).
- 요청서 상태 변경(`pending_approval`/`mock_sent`/`rejected`/`invalidated`/`superseded`)은 `GET /api/cases/{case_id}/drafts`의 `Draft.status`, `origin`, `supersedes_draft_id`, `created_at`.
- 정정 영향: `GET /api/cases/{case_id}/correction-impact`.
- 맡긴 일의 처리 내역: `Goal.history[]`(`{at, message, step?}`), 계획 변경 이유 `Goal.replan_reasons[]`, 차용 목표도 `history[]`·`replan_reasons[]`.
- 이번 주 해결 기록: `GET /api/briefings/weekly.resolved.items[]`(`{kind, pass_id, business, route, settles_all, recorded_at, note}`).
- 모의 보낸 편지함: `GET /api/outbox` → `[{outbox_id, draft_id, route, saved_at}]` (실제 발송 아님).

**규칙**: `message`는 그대로 표시할 문장이다. `message`를 파싱해 판정·금액을 만들지 말고, 구조가 필요하면 위 엔드포인트에서 읽는다. 빈 상태 `[]` → "아직 처리 기록이 없어요."

---

## 8. OCR (원문 · 필드별 근거 · 불확실성 · 수정 가능 상태)

`app/api/passes.py`, `app/p0b/ocr_guard.py`, `app/passes/ocr.py`, `app/schemas/pass_intake.py`

### 8.1 `POST /api/passes/intake/uploads` (multipart `file`, 선택 `consent_external="true"`)

| 성공 | 실패 |
|---|---|
| `201 Intake` (초안만 저장, 원본 파일은 저장하지 않음) | 400 `empty_file` · 413 `file_too_large`(기본 10MB) · 415 `unsupported_file_type`(JPG/JPEG/PNG/WEBP/PDF만) · 428 `external_ocr_consent_required`(+`policy{external_target, payload, stored}`) · 429 `ocr_budget_exceeded`(+`Retry-After`, `kind`) |

**`Intake` 필드**

| 필드 | 의미 |
|---|---|
| `intake_id`, `status`(`"draft"`), `filename`, `content_type`, `size_bytes`, `parser`, `created_at` | 기본 |
| **`editable`** *(이번 보강)* | `true` — 인식 초안은 confirm 전에 값을 고칠 수 있다 |
| `draft`, `extracted`, `original_draft` | 추출된 이용권 초안(`business`/`contract`/`payment`/`usage`)과 원본 초안 |
| `missing_fields[]` | 확정 전에 채워야 할 필드 경로 |
| `warnings[]`, `quality_warnings[]` | 사용자 안내(재촬영 권장 등) |
| `quality` | `{status, applied[], exif_rotated, resized, blur_score, is_blurry, possibly_cropped, retake_recommended, warnings[], processed_size[], note}` 또는 `null` |
| `text_preview` | 마스킹 원문 앞 2,000자 |
| `pages[]` | `{page, text, source, ocr_status, engine, width, height, lines[{text, bbox, confidence, char_start, char_end}]}` — **원문(마스킹)·줄 좌표** |
| `page_count`, `page_source` | 쪽 수, 쪽 구분 방식(`page_marker` 등) |
| `clauses[]` | `{clause_id, title, text, page, page_known, bbox}` — 조항 원문·좌표 |
| `field_evidence[]` | **필드별 근거**: `{field, value, page, char_start, char_end, matched_text, bbox, page_width, page_height, confidence}` (근거를 못 찾으면 빈 배열) |
| `field_meta` | **필드별 불확실성**: 키는 필드 경로(`contract.price` 등), 값 `{present, uncertain, reason, confidence, source, page, char_start, char_end, bbox}` |
| `source_text_masked` | 개인정보를 마스킹한 전체 원문(저장 원문은 이것뿐) |
| `source_text_sha256` | 원문 해시 |
| `privacy` | `{masked, count, kinds[], source_stored}` |
| `ocr_status` | `recognized`(실제 OCR/Vision, `ocr_measured:true`) · `text_layer`(PDF 글자층, OCR 아님) · `stub_text`(규칙 추출) · `ocr_pending`(사진인데 실제 OCR 미실행) · `unavailable`(엔진 미설치) · `failed` |
| `ocr_engine`, `ocr_measured`, `ocr_model`, `ocr_meta` | 엔진·실측 여부 |
| `ocr` | `{charged, day_limit, month_limit, external, consent_external, engine, model, status, measured, real_ocr}` |
| `edits[]`, `revisions[]` | 수정 이력(업로드 직후 빈 배열) |

**`field_meta.reason`** (불확실 사유, 코드 고정): `missing`(값 없음) · `unverified_not_ocr`(규칙·텍스트층에서 읽음 — 실제 OCR 아님) · `unverified_not_located`(원문 위치 미발견·비OCR) · `not_located_in_source`(원문에서 위치를 못 찾음) · `low_confidence`(신뢰도 < 0.75). `null`이면 확실.
**`field_meta.source`**: `ocr` · `rule_stub_text_layer` · `rule_stub` · `unverified_no_source`.

### 8.2 `POST /api/passes/intake/{intake_id}/confirm`

- 본문(선택): `{"member"?, "business"?, "contract"?, "payment"?, "usage"?, "draft"?}` — 초안 위에 덮어쓸 값(예: `{"contract":{"product_name":"15회 이용권","price":300000}}`).
- `201 Pass`(새로 확정) / `200` 같은 `Pass`(이미 확정) · 404 · 422 `missing_fields`(+`errors`)
- 고친 필드는 intake `edits[]`·`revisions[]`에 `via:"intake_confirm"`으로 남고, `GET /api/passes/{id}/ocr-record`의 `edits`에서 보인다.

### 8.3 `GET /api/passes/{pass_id}/ocr-record`

`200 {pass_id, has_record, …}` · 404 `not_found`

| 필드 | 의미 |
|---|---|
| `has_record` | 저장된 OCR 기록 존재 여부. `false`면 `pages:[]`, `field_evidence:[]`, `field_meta:{}`, `edits:[]`, `ocr:null` |
| **`editable`** *(이번 보강)* | `true` — 등록된 이용권도 `PATCH /api/passes/{pass_id}`(`expected_version: pass.contract.version`)로 고칠 수 있고, 고친 이력이 `edits`에 `via:"pass_patch"`로 쌓인다 |
| `contract_version`, `intake_id` | 기록과 연결된 계약/인테이크 버전(기록이 있을 때) |
| `page_count`, `page_source`, `pages[]`, `clauses[]` | §8.1과 같은 모양(조항은 `page_known` 추가) |
| `field_evidence[]`, `field_meta`, `quality`, `ocr{status, engine, measured, verified, model, note?}` | §8.1과 같은 의미 (기록용 `ocr`에는 `verified`·`note`가 추가) |
| `source_text_masked`, `source_text_sha256`, `privacy` | 원문(마스킹)·해시·마스킹 요약 |
| `edits[]` | `{field, before, after, at, via(intake_confirm\|pass_patch)}` |
| `revisions[]` | `{at, via, edits[{field, before, after}]}` |

- 관련: `GET /api/passes/{id}/clauses` · `/clauses/verify`(`quote_verified`), `GET /api/ocr/capability`(엔진 상태·외부 동의 필요 여부·한도), `GET /api/ocr/usage`.
- **정직한 표시 규칙**: `ocr.measured == false`이거나 `ocr_status`가 `text_layer`/`stub_text`/`ocr_pending`/`unavailable`/`failed`이면 "실제 OCR로 확인됨"이라고 표시하지 않는다. `field_meta[path].uncertain == true`인 필드는 "확인 필요" 뱃지와 `reason` 문구를 보여 준다. 근거 좌표(`field_evidence[].bbox`, `pages[].lines[].bbox`)가 `null`이면 하이라이트를 만들지 않는다(추측 금지).

### 8.4 오류·재시도

- 401 → 세션 재시작. 428 외부 전송 동의 → 동의 체크 후 `consent_external=true`로 다시 업로드(동의 없이는 호출·비용 차감 0). 429 OCR 한도 → `Retry-After` 안내. 확정 409/422는 `errors`를 항목별로 표시.
- 수정 저장이 409 `stale`이면 `latest`(최신 Pass)로 화면을 다시 채운다.

---

## 9. 리포트 (검증된 금액 · 실제 작업 성과 — 예상/실제/잠재 분리)

### 9.1 `GET /api/impact/summary` — 실제 작업 성과(실측만) `app/p0b/impact.py`

| 필드 | 의미 |
|---|---|
| `mode:"observed_only"`, `generated_at` | 실측만 집계 |
| `has_data`, `empty_state`, `message` | 표본도 맡긴 일도 없으면 `empty_state:true`, 수치를 만들지 않는다 |
| `samples` | `{total, sample_counts:{manual,assisted}, by_arm:{manual?/assisted?:{n, completed_n, completion_rate, mean_duration_s, median_duration_s, total_errors, mean_errors, total_user_clicks, mean_user_clicks}}}` — `source:"observed"` 표본만 |
| `ai_observed` | `{has_data, tasks_tracked, tasks_completed, steps_done, tool_calls, tool_success, tool_failures, replans, drafts_prepared, mock_outbox_items, source:"stored_goals_observed"}` — 저장된 목표·도구 실행·요청서에서 센 실제 카운터 |
| `work_reduction` | 두 팔(manual·assisted) 표본이 **모두** 있을 때만 `available:true`와 `manual_n, assisted_n, duration_diff_s, errors_diff_mean, clicks_diff_mean, completion_rate_diff, note`. 아니면 `available:false, reason, sample_counts` |
| `claimed_savings` | 항상 `null` — 환산 절약 주장 없음 |
| `note` | "합성·추정 표본은 받지 않아요…" |

- `POST /api/impact/samples`는 `source != "observed"`면 422 `synthetic_not_accepted`. 합성 데이터를 성과로 표시하지 않는다.

### 9.2 `GET /api/briefings/weekly?as_of=ISO8601` — 주간 요약 (`app/notifications/briefing.py`)

`200 {week_start, week_end, as_of, generated_at, summary, counts{deadlines, refunds_in_progress, refunds_waiting, refunds_received, refunds_partial, refunds_not_received, refunds_later, resolved, notifications_delivered}, deadlines[], refunds{counts, items[{case_id, pass_id, business, expected_refund_on, status, expected_refund_amount, received_amount, remaining_amount, snooze_until, overdue}]}, resolved{count, items[{kind, pass_id, business, route, settles_all, recorded_at, note}]}, notifications{delivered, risk, general}, resolved_kinds}`.
- 주는 월요일~일요일(KST). `as_of`가 속한 주.

### 9.3 `GET /api/goals/{goal_id}/export?format=json|markdown|html|pdf`

- `format=json`(기본): `200 {report_version, goal_id, kind, generated_at, sections[{heading, lines[], table{columns[], rows[][]}}], document{}, markdown, html, privacy, note}` — 저장된 값만, 개인정보 마스킹.
- `markdown` → `text/markdown`(filename `{goal_id}-report.md`), `html` → `text/html`.
- `pdf` → `200 application/pdf`(`Content-Disposition: attachment; filename="ttedon-record-{goal_id}.pdf"`, `Cache-Control: no-store`). 실패: 404 `goal_not_found` · 500 `pdf_font_missing` / `pdf_generation_failed`(빈 PDF로 대체하지 않음).
- 안전성: `GET /api/evidence/status`(`{as_of, refs, findings, open_findings, last_run_on, next_due_on, interval_days, due, auto_applied, note}`), `GET /api/evidence/revalidations` — 실제 작업 이력.

### 9.4 금액 분류 — UI가 섞지 말 것

| 구분 | 서버 필드 | 해석 |
|---|---|---|
| **예상** | `RefundCheck.expected_refund_amount`, `MoneySummary.unused_value`(단순 환산, `basis`), `remaining_installment_principal`, `recovery-comparison.routes[].amount`(경로별) | "받을 수 있을 것으로 계산된 금액". 실제 수령 아님. 경로 금액끼리 합산 금지(`sum_allowed:false`) |
| **실제(확인된 수령)** | `RefundCheck.received_amount`(누적), `history[].received_total`, `RefundCheck.status == received`, `Pass.resolutions[]`(`REFUND_RECEIVED`), `loan.repayment_progress.confirmed_received_amount` / `confirmed_principal_paid`, `loan.balance`, `loan.status == completed` | 증빙·사용자 확인으로 기록된 돈. `received_amount:null`을 0원으로 표시 금지 |
| **잠재** | `RefundCheck.remaining_amount`, `MoneySummary.unused_value`, `recovery-comparison.time_cost.max_known_amount`, `impact.work_reduction`(표본 있을 때만), `impact.ai_observed.*` | 아직 받지 못한/예방 가능한 금액·업무 감소. "실제 성과"로 합치지 않는다. `claimed_savings`는 항상 null |

- 월간 돈 약속 리포트 전용 엔드포인트는 이 통합 후보(#93~#99)에 아직 없다(다른 트랙에서 추가 예정). 그때까지는 위 환불·차용·주간 브리핑·수행 기록 PDF를 조합한다.

---

## 10. 공통 계약 (로딩 · 빈 상태 · 오류 · 권한 만료 · 재시도)

### 10.1 세션

| 요청 | 응답 |
|---|---|
| `POST /api/session` | `201 {created:true, expires_in_s}` 새 세션 / `200 {created:false, expires_in_s}` 기존 유지 / `429`(같은 IP 10분 10개 초과, `Retry-After:60`) / `503`(세션 500개 초과, `Retry-After:60`) |
| `DELETE /api/session` | `204` 데이터 삭제 + 쿠키 삭제(진행 중 처리·SSE도 중단) — 되돌릴 수 없음, 화면 확인 필수 |
| `GET /api/me` | `200 {authenticated, user{email,name,provider}\|null, user_id, email, name}` / 쿠키 없으면 401 |
| `POST /api/auth/logout` | `200 {logged_out:true}` |

- 쿠키는 HttpOnly `kch_session`. 앱은 세션 시작을 한 번만 보내고(중복 호출 방지), 401을 받으면 저장해 둔 세션 약속을 버리고 새로 시작한다. **옛 초안·옛 승인 요청을 새 세션에 다시 보내지 않는다.**

### 10.2 권한 만료(세션 401) 처리

- 모든 `/api/*`(세션 생성·`/health*` 제외)는 쿠키가 없거나 만료면 `401 {"detail":"세션이 없거나 만료됐어요. POST /api/session으로 다시 시작해 주세요"}`.
- 401을 받은 화면: 진행 중 쓰기 중단 → "세션이 끝났어요. 홈에서 다시 시작해 주세요." → 홈에서 `POST /api/session` 후 데이터를 다시 읽는다. 화면이 스스로 옛 쓰기를 재전송하지 않는다.
- 외부 연결 권한 만료는 401이 아니라 **409 `reauth_required`**(`GET /api/connectors/status`의 `needs_reauth`, `reauth_reason`)다. 이때 "다시 연결" 버튼으로 `GET /api/connectors/google/connect`를 연다. 암호화 키가 없으면 503 `connector_key_missing`.
- 다른 세션 자원은 404, 허용되지 않은 도구 호출(MCP)은 403.

### 10.3 SSE · 처리 중 사건

- `POST /api/notices` → `202 {notice_id, case_id, case_url, stream_url}`
- `GET /api/cases/{case_id}/stream` — `event:` 이름 = `ProgressStep`, `data:` = `ProgressEvent {step, case_id, at, detail}`.
  - 단계 순서: `event.received → precheck.done → contract.read → rules.search → verify.done → draft.ready → case.done`(중간 생략 가능)
  - `case.done`의 `detail`은 판정(`ACTION`/`SILENT`/`HOLD`). 받으면 `GET /api/cases/{id}`로 사건을 읽는다.
  - `case.error`는 실패(`detail` 안내). **다시 시도 버튼**으로 새로 처리하지, 자동 재시도하지 않는다.
  - 늦게 연결해도 지나간 단계를 다시 보낸다. 연결이 끊기면 `GET /api/cases/{id}`를 2초마다 → `200`이면 중단(`202` 처리 중, `500` 실패). 120초 안에 끝나지 않으면 `case.error`를 보내고 닫는다.
- 음성 스트림(`POST /api/agent/chat/stream`)은 `start → text* → audio* → done`, 오류는 `error {code, detail, retryable, retry_after_s}`; 이어 보기 `GET /api/agent/chat/stream/{stream_id}?after=N`, 취소 `POST …/cancel`.

### 10.4 로딩 · 빈 상태 · 오류 · 재시도 요약

| 영역 | 로딩 | 빈 상태 | 오류/재시도 |
|---|---|---|---|
| 목록(이용권·사건·목표·알림·기록) | 요청 중 "불러오고 있어요"(role=status) | `[]` → 영역별 안내 문구, 추정 수치 금지 | 5xx/네트워크 → 다시 불러오기 버튼. 부분 실패(홈)는 나머지 영역 유지 |
| 단건(사건·이용권·목표·환불 확인) | 사건 처리 중이면 `202`/SSE 진행, 그 외 스켈레톤 | 404면 "찾지 못했어요"(환불 예정일 404는 "기록 전" 빈 상태) | 409 `stale` → 최신 재조회, `busy` → `retry_after_s` 뒤 1회 |
| 쓰기(승인·거절·수정·응답·스누즈) | 버튼 비활성 + 진행 문구 | — | 중복 클릭 금지. 성공 응답으로 화면 상태 교체. 실패 시 오류 문구 + 상태 재조회. 자동 재전송 금지 |
| 승인 | — | — | 409 `stale`/`rejected`/`busy`/`incomplete`. `incomplete`면 `missing_info`·`info_issues`·`draft` 표시 |
| 음성·AI | 스트림 단계/대화 예산 | — | 429 `request_budget_exceeded`/`token_budget_exceeded`(+`budget`), 429 `voice_budget_exceeded`(+`budget`) |

### 10.5 오류 코드 빠른 표

| 코드 | 상태 | 의미 / 화면 |
|---|---|---|
| `stale` | 409 | 공지·계약·기록이 바뀜. `new_case_id`/`new_draft_id`/`current_version`/`latest`로 다시 읽기 |
| `busy` | 409 | 새 공지 처리 중. `retry_after_s` |
| `incomplete` | 409 | 인용·원문 대조·빈칸 문제. `missing_info`, `info_issues`, `draft` |
| `not_editable`, `already_sent`, `rejected` | 409 | 요청서 상태상 불가 |
| `superseded`, `already_resolved`, `already_answered` | 409 | 정정·해결됨 |
| `version_conflict` | 409 | (차용 선호) 다른 화면이 먼저 바꿈 → 새 값 확인 |
| `invalid_amount`, `amount_required` | 422 | 환불 응답 금액 확인 (§1.1) |
| `external_ocr_consent_required` | 428 | 사진 외부 Vision 동의 필요 |
| `ocr_budget_exceeded`, `voice_budget_exceeded`, `request_budget_exceeded`, `token_budget_exceeded` | 429 | 한도. `Retry-After`/`budget` |
| `service_budget_exceeded` | 429 | 서비스 전체 AI 한도, `Retry-After:3600` |
| `invalid_*` (예: `invalid_quiet_hours`, `invalid_usage`, `invalid_pass`, `invalid_route`, `invalid_message`) | 422 | 입력 값 오류 |
| `not_found` / `goal_not_found` / `goal_not_found` | 404 | 자원 없음·다른 세션 |

---

## 11. 이번 통합 후보에서 추가한 서버 필드 (기존 필드 변경 없음)

| 영역 | 위치 | 추가 필드 |
|---|---|---|
| 환불 | `RefundCheck`(GET/PUT refund-plan, `GET /api/passes/refund-checks`, `POST refund-check`) | `progress_pct`, `next_check_on` (저장 모델 + 응답) |
| 상환 | `LoanView`(`GET /api/loans`, `GET /api/loans/{id}`, repayments 응답) | `repayment_progress{principal, confirmed_received_amount, confirmed_principal_paid, pending_amount, balance, progress_pct, next_check_on}` |
| 이용권 | `GET /api/passes/{id}/usage-pace` | `total_sessions`, `used_sessions`, `remaining_sessions`(만료일 없을 때도), `days_left` |
| 맡긴 일 | `Goal`(`/api/goals*`), `LoanGoal`(`/api/loan-goals*`) | `next_action`, `needs_user_confirmation`, `progress.current_title`(Goal) |
| 홈 | `GET /api/priorities` 항목 | `title`, `href`, `action_label`, `needs_user_confirmation` |
| 알림 | `GET /api/notifications` 항목 | `priority`, `classification`, `action_label`, `route` |
| OCR | `POST /api/passes/intake/uploads`, `GET /api/passes/{id}/ocr-record` | `editable: true` |

- `docs/schemas/RefundCheck.schema.json`을 다시 내보냈다.
- 회귀 테스트: `backend/tests/test_ui_contract_fields.py` 10건 (환불 진행률·다음 확인일, 상환 요약, 이용권 요약, 목표 next_action/needs_user_confirmation, 우선순위 항목, 알림 항목, OCR editable).
- 기존 테스트·동결 기대값(`expected_cases_v1_4.json` sha256 `968692ca…a9a5`)은 바꾸지 않았다.

## 12. UI 개편에서 이어 붙일 때 남는 것 (인계)

1. **계약상 행동 마감일 API**(C 트랙): §4의 "실제 행동 마감일"은 지금 이용권·결제·환불·차용·목표 날짜와 주간 기한 목록뿐이다. 계약 조항별 마감일 API가 붙으면 `/api/cases/{id}` 또는 별도 엔드포인트 필드를 §4 표에 추가한다.
2. **월간 리포트 API**(G 트랙): §9는 현재 `/api/impact/summary` + `/api/briefings/weekly` + `/api/goals/{id}/export` 조합이다. 월간 집계 엔드포인트가 추가되면 "예상/실제/잠재" 필드 이름을 §9.4 표에 맞춰 연결한다.
3. **증빙 자동 연결**(B 트랙): `field_evidence`/증빙 후보 API가 추가되면 §8 근거 표에 연결한다.
4. **화면 경로(`href`/`route`)**: 현재 프론트 경로(`/cases/{id}`, `/cases/{id}/refund`, `/loans/{id}`, `/goals/{id}`, `/passes/{id}`)를 기준으로 서버가 돌려준다. Claude UI에서 경로 체계를 바꾸면 `kind`(예: `next_action.kind`, `notifications[].target.type`)로 매핑하고, 서버 문자열을 그대로 링크로 쓰지 않는다.
5. **알림 문구/우선순위**: `priority`는 카탈로그(`N01`~`N50`) 기준이다. 카탈로그에 없는 저장 코드는 `priority:null` — 화면은 `kind`로만 분류한다.

## 부록. 현재 화면 경로(참고)

`/` 홈 · `/passes` 이용권 목록 · `/passes/{id}` 이용권 상세 · `/passes/{id}/edit` 수정 · `/register` 등록 · `/register/pass` 직접 등록 · `/register/upload` OCR 업로드 · `/cases/{id}` 사건 상세 · `/cases/{id}/refund` 환불 예정일·확인 · `/loans/new` 차용 등록 · `/loans/{id}` 차용 상세 · `/goals/{id}` 맡긴 일 상세 · `/notifications` 알림함 · `/records` 처리 기록 · `/refunds` 환불 달력 · `/memory` 기억 · `/settings` 설정 · `/agent` 대화 · `/lab` 판단 실험실 · `/login` 로그인 · `/notices` 받은 소식 · `/notices/new` 소식 전달

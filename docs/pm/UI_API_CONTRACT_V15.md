# 떼돈 v1.5 — Claude UI/UX 개편용 API 계약 (V15)

> 기준 브랜치: **`feat/v15-rc3-unified`** (RC3 최종 통합 후보, 2026-12-22) — RC2 `#105`(`feat/v15-rc2-final`, `dbaf70e0`) 위에 **`#104` `935eec9b`**(B~H 백엔드 통합: 증빙·계약 예방·포트폴리오·답변·피드백·월간 리포트·양수)와 **`#106` `10508c5d`**(영우님 승인 만료·재검증 수정)을 Merge commit으로 통합하고, **`#101`(`/api/award/*`)과 `#104`(`/api/v15/*`)의 중복 판단·저장 로직을 `app/v15/` 단일 규칙으로 합쳤다(§16)**. `main`(`38ff47e`)은 건드리지 않았다.
> 이 문서의 모든 필드·상태·오류 코드는 **RC3 통합 후보의 실제 백엔드 코드**에서 확인했다. 전체 엔드포인트 목록은 [`docs/api.md`](../api.md), JSON Schema는 [`docs/schemas/`](../schemas/)에 있다.
> 이번 통합에서 백엔드는 **기존 응답을 바꾸지 않고 새 엔드포인트와 필드만 추가**했다(§11 `#103` · §13 `#101` · §14 `#100`·`#102` · §15 `#106` 승인 만료·재검증 확정). **#101 호환 라우트(`/api/award/*`)는 그대로 남아 있고** 내부 판단·저장은 canonical(`app/v15/*`, `/api/*`)과 같은 구현을 쓴다(§16).

## 0. 공통 원칙 — UI가 계산하지 않는 것

| 항목 | 서버가 주는 값 (UI는 그대로 표시) |
|---|---|
| 금액·잔액·진행률 | `expected_refund_amount`, `received_amount`, `remaining_amount`, `progress_pct`, `balance`, `repayment_progress.*`, `money.unused_value`, `money.remaining_installment_principal`, `recovery-comparison.routes[].amount` |
| 완료·해결 여부 | `RefundCheck.status`, `Loan.status`, `Goal.status`, `Case.decision`, `Draft.status`, `goal.needs_approval`, `goal.needs_user_confirmation` |
| 다음 행동·이동 경로 | `goal.next_action`, `priorities[].action_label`, `priorities[].href`, `notifications[].action_label`, `notifications[].route`, `notifications[].priority` |
| 횟수·기간·예측 | `usage-pace`의 `total_sessions`, `used_sessions`, `remaining_sessions`, `days_left`, `exhaust_on`, `status`, `projected_*`, `message` · `pass-portfolio`의 `passes[].days_left`, `expiry_urgency`, `recommended_order`, `first_to_watch` |
| 마감일 | `due_on`, `expires_on`, `next_billing_on`, `expected_refund_on`, `next_check_on`, `briefings/weekly.deadlines[].date` · `GET /api/award/passes/{id}/deadlines`의 `deadlines[].date`, `status`, `days_left` (§13.3) |
| 승인 가능 여부 | `Draft.status`, `Draft.verified_at`(만료 시각 = `verified_at`+24시간, `null`이면 `created_at` 기준), 409 `approval_expired`(`expires_at`·`server_time_utc`·`ttl_seconds`·`recover_url`)·409 `stale`(`reverify_issues`), `POST /api/drafts/{id}/reverify` → 201 새 Draft (§15) |
| 리포트 금액 분류 | `confirmed_received.total`, `remaining_unrecovered.total`, `confirmed_repayments.total`, `loan_receivables.total`, `potential_prevention.monetary_value`(항상 `null`), `expected_unconfirmed[]`(합계 제외) — §13.7 |
| 추천·개인화 | `recommendations.items[]`의 `shown`, `suppressed`, `suppressed_reason` · `personalization.setting.enabled` (§13.6) |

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
| `POST /api/cases/{case_id}/refund-check` `{"response":"received"\|"partial"\|"not_received"\|"later","received_amount"?:int,"at"?:ISO8601,"client_request_id"?:str(8–80)}` | `200` (§1.1.2 결과 모양) | 409 `no_refund_plan` / `not_due`(예정일 전의 `not_received`·`later`만) / `superseded` / `already_resolved` · 422 `amount_required` / `invalid_amount`(+금액 3필드) · `partial`에 `received_amount` 없으면 422 검증 오류 |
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
- 들어온 돈(`received`·`partial`)은 예정일 전에도 기록할 수 있다. 예정일(KST)이 지나기 전의 `not_received`·`later`는 409 `not_due` — 화면은 이때 두 답을 보여 주지 않는다. 예정일이 지났으면 `checked_event_id == null`이어도 네 답을 모두 받는다.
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

> **#101로 연결됨(§13.3)**: 계약 조항·법령에서 계산하는 "계약상 행동 마감일 8종"은 이제 `GET /api/award/passes/{pass_id}/deadlines?as_of=`가 돌려준다(`pass_expiry` · `refund_request` · `refund_followup` · `pause_apply` · `transfer_apply` · `extension_apply` · `cancellation` · `auto_debit_cancel`). 계약서에 명시되지 않은 기한은 추측하지 않고 `status:"unconfirmed"`, `date:null`로 온다. 만료일을 바꿨을 때의 영향 미리보기는 `GET /api/award/passes/{pass_id}/deadline-impact`다. 위 6개 서버 날짜와 `briefings/weekly.deadlines`도 그대로 유효하다.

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

- **월간 결과 리포트**: `GET /api/award/result-report?month=YYYY-MM&format=json|pdf` (§13.7, #101). `confirmed_received`(사용자 확인 수령액) · `remaining_unrecovered`(남은 미회수액) · `confirmed_repayments`(증빙 확인 상환) · `loan_receivables`(빌려준 돈 잔액) · `expected_unconfirmed`(확인 전 단순 환산 — 합계 제외) · `potential_prevention`(`monetary_value:null`, `counted_in_money_totals:false`)로 **서버가 이미 나눠** 돌려준다. UI는 이 분류를 섞거나 합산하지 않는다.

---

## 10. 공통 계약 (로딩 · 빈 상태 · 오류 · 권한 만료 · 재시도)

### 10.1 세션

| 요청 | 응답 |
|---|---|
| `POST /api/session` | `201 {created:true, expires_in_s}` 새 세션 / `200 {created:false, expires_in_s}` 기존 유지 / `429`(같은 IP 10분 10개 초과, `Retry-After:60`) / `503`(세션 500개 초과, `Retry-After:60`) |
| `DELETE /api/session` | `204` 데이터 삭제 + 쿠키 삭제(진행 중 처리·SSE도 중단) — 되돌릴 수 없음, 화면 확인 필수 |
| `GET /api/me` | `200 {authenticated, user{email,name,provider}\|null, user_id, email, name}` — **게스트(쿠키 없음·비로그인)도 200 `authenticated:false`** (로그인 버튼을 그리기 위해; 이전 표의 "401"은 정정) |
| `GET /api/auth/providers` | `200 {google: bool, kakao: bool, stub: bool}` — 버튼이 실제 로그인으로 가는지 여부. 키 값은 내보내지 않는다 (§14.2) |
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

1. **계약상 행동 마감일 API**(C 트랙): **#101로 연결됨** — `GET /api/award/passes/{pass_id}/deadlines`(8종)와 `/deadline-impact`(§13.3). §4의 "실제 행동 마감일" 표에 함께 쓴다.
2. **월간 리포트 API**(G 트랙): **#101로 연결됨** — `GET /api/award/result-report?month=&format=json|pdf`(§13.7). §9.4의 예상/실제/잠재 분류를 이 응답의 `confirmed_received`·`remaining_unrecovered`·`expected_unconfirmed`·`potential_prevention`·`confirmed_repayments`·`loan_receivables`에 맞춘다.
3. **증빙 자동 연결**(B 트랙): `field_evidence`/증빙 후보 API가 추가되면 §8 근거 표에 연결한다.
4. **화면 경로(`href`/`route`)**: 현재 프론트 경로(`/cases/{id}`, `/cases/{id}/refund`, `/loans/{id}`, `/goals/{id}`, `/passes/{id}`)를 기준으로 서버가 돌려준다. Claude UI에서 경로 체계를 바꾸면 `kind`(예: `next_action.kind`, `notifications[].target.type`)로 매핑하고, 서버 문자열을 그대로 링크로 쓰지 않는다.
5. **알림 문구/우선순위**: `priority`는 카탈로그(`N01`~`N50`) 기준이다. 카탈로그에 없는 저장 코드는 `priority:null` — 화면은 `kind`로만 분류한다.
6. **승인 만료·재검증(§15)**: `#106`이 RC3에 통합됐다. `Draft.verified_at`·409 `approval_expired`·`POST /api/drafts/{id}/reverify`·409 `stale`의 `reverify_issues`가 **지금 실제 응답**에 있다(§15). 영우님 PR 본문의 5개 결함 중 4(알림 날짜만 변경)·5(PostgreSQL 롤백)도 함께 고쳐졌고, 3(화면의 만료 안내·재검증 버튼)만 UI 범위로 남는다.
7. **카카오 실연동(§14)**: 카카오 로컬은 `KAKAO_REST_API_KEY`가 있어야 `connected`, 카카오 로그인은 `KAKAO_LOGIN_ENABLED=true`+키가 있어야 버튼이 켜진다. 키가 없으면 화면은 데모/준비 중 상태로 둔다.
8. **신규 `/api/award/*` 화면 연결**: `/api/award/*`는 **#101 호환 별칭**이고 판단·저장은 canonical `/api/*`(v15)와 같다(§16). 프론트 `frontend/lib/api.ts`의 `award.*`와 컴포넌트(`contract-review`·`action-deadlines`·`pass-portfolio`·`reply-followups`·`recommendation-feedback`·`result-report-card`·`conditional-scope-card`)가 이 계약을 쓴다. 새 화면은 canonical 경로와 같은 필드인지 §16 비교표로 확인한다.

---

## 13. 수상 전략 신규 API (#101) — `/api/award/*`

라우터 `backend/app/award/api.py` (prefix `/api/award`), 모듈 `backend/app/award/`(← **RC3부터 호환 어댑터**). 판단·저장은 canonical `app/v15/*`가 맡고 `/api/award/*`는 #101 응답 모양만 유지한다(§16). 모두 세션 쿠키가 필요하고 세션 저장소 안에서만 동작한다. **외부 발송·결제·금액 이동·자동 반영은 없다.** 없는 이용권은 `404 {"error":"pass_not_found","detail":"이용권 없음: <id>"}`다. 오류 본문은 §0.1의 업무 오류 모양(`{"error","detail",...}`)을 따른다. 날짜 인자는 `as_of=YYYY-MM-DD`(없으면 오늘 KST)이며, 날짜 형식이 틀리면 FastAPI 422다.

### 13.1 엔드포인트 한눈에 보기

| 요청 | 성공 | 실패 / 규칙 |
|---|---|---|
| `GET /api/award/passes/{pass_id}/contract-review?as_of=YYYY-MM-DD` | `200` (§13.2, 읽기 전용) | 404 `pass_not_found` |
| `GET /api/award/passes/{pass_id}/deadlines?as_of=` | `200` (§13.3, 읽기 전용) | 404 `pass_not_found` |
| `GET /api/award/passes/{pass_id}/deadline-impact?new_expires_on=YYYY-MM-DD&as_of=` | `200` (§13.3 미리보기, `saved:false`) | 404 `pass_not_found` |
| `GET /api/award/pass-portfolio?as_of=&days=30` | `200` (§13.4) — `days` 1~90 | 422 검증(`days` 범위 밖) |
| `POST /api/award/gmail/links` `{"thread_id", "case_id"?/"goal_id"?/"pass_id"?/"draft_id"?}` | `201` 새 연결 · `200` 같은 대상 중복(`duplicate:true`) | 422 `invalid_thread` · `link_target_required`, 404 `goal_not_found` · `case_not_found` · `pass_not_found`, 409 `thread_already_linked`(+`existing_link_id`) |
| `GET /api/award/gmail/links` | `200 {links[], total}` | — |
| `GET /api/award/gmail/threads/{thread_id}` | `200 {thread_id, link_id, status, reply_count, replies[]}` (`status:"no_reply"` 가능) | 404 `thread_not_linked` |
| `POST /api/award/gmail/replies` `{"message_id", "thread_id", "body", "sender"?, "subject"?, "received_at"?}` | `201` 분석 결과 · `200` 같은 `message_id` 중복(`duplicate:true`) | 422 `invalid_message_id` · `invalid_thread` · `empty_body`, 413 `body_too_large`(본문 20,000자 초과), 404 `thread_not_linked`, 409 `link_stale`(+`new_case_id`) · `reauth_required` |
| `GET /api/award/gmail/replies?link_id=&thread_id=` | `200 {replies[], total}` (최신순) | — |
| `POST /api/award/gmail/replies/{reply_id}/prepare-request` | `201 {reply_id, case_id, draft_id, draft_status:"pending_approval", auto_sent:false, note}` | 404 `reply_not_found`, 409 `pending_draft`(+`draft_id`) · `not_needed`(수락 답변) · `no_case` · 기존 `prepare_re_request` 409(`no_sent_draft`·`superseded`·`already_resolved` 등) |
| `POST /api/award/feedback` (본문 §13.6) | `201` 피드백 항목 | 422 `invalid_target` · `invalid_action` · `invalid_key` · `target_required` · `invalid_edited_fields` · `edited_fields_required` · `reason_required`, 404 `case_not_found` · `pass_not_found` · `draft_not_found` |
| `GET /api/award/feedback` | `200 {items[], total, setting, note}` | — |
| `GET /api/award/personalization?pass_id=` | `200` (§13.6) | 404 `pass_not_found` |
| `PUT /api/award/personalization` `{"enabled": boolean}` | `200` 설정(§13.6 `setting`) | 422 `invalid_setting` · 문자열 `true`는 FastAPI 422 |
| `GET /api/award/passes/{pass_id}/recommendations` | `200 {pass_id, items[], shown[], suppressed[], facts_unchanged:true, note}` | 404 `pass_not_found` |
| `GET /api/award/result-report?month=YYYY-MM&format=json\|pdf` | json: `200` 문서(§13.7) · pdf: `200 application/pdf`(`Content-Disposition: attachment; filename="ttedon-result-report-YYYYMM.pdf"`, `Cache-Control: no-store`) | 422 `invalid_month` · `invalid_format`, 500 `pdf_font_missing` · `pdf_generation_failed`(빈 PDF로 대체하지 않음) |
| `GET /api/award/conditional-scope` | `200 {policy:"S16_roadmap_S17_conditional", count:3, items[], statuses{18,19,20}, note}` | — |
| `GET /api/award/passes/{pass_id}/transfer-review?as_of=` | `200` (§13.8) | 404 `pass_not_found` |

### 13.2 P0-02 놓친 권리·불리한 계약 조건 — `GET /api/award/passes/{pass_id}/contract-review`

읽기 전용이며 아무것도 저장하지 않는다.

| 필드 | 의미 |
|---|---|
| `pass_id`, `as_of`, `business{name, branch, product_name}`, `contract_version`, `clause_count` | 기준 정보. 계약서(또는 OCR로 보존한 `pass_clauses`)의 조항 수 |
| `topics[]` | 주제별 비교 6종: `topic` ∈ `refund`(환불) · `transfer`(양도·승계) · `pause`(휴회·연기) · `extension`(연장) · `auto_payment`(자동결제) · `cancellation`(해지·위약금). 각 항목 `{topic, label, contract_found, contract_clauses[{clause_id, title, quote, page, page_known}], basis[], basis_not_in_force[], assessment, uncertainty[]}`. `assessment`는 서버가 쓴 비교 문장, `citations`는 원문 대조(`verified`)된 법령·표준약관 인용 |
| `unfavorable_conditions[]` | 패턴에 걸린 "불리할 수 있는 조건": `{flag_id, pattern_id, topic, clause_id, clause_title, quote, matched_text, reason, level:"check", label:"불리할 수 있는 조건 — 확인 필요", basis[], basis_not_in_force[], uncertainty}`. **위법·무효 단정이 아니다(`level:"check"`, `claimable` 아님)** |
| `missing_topics[]` | 계약서에서 조항을 찾지 못한 주제 키 목록 |
| `installment_defense` | 카드 할부 항변권 **검토 정보**: `{precheck, claimable, title, facts{}, basis[], basis_not_in_force[], uncertainty[], needs_more_info[], assertion}`. `precheck` ∈ `possible_if_service_not_provided` · `below_threshold` · `no_remaining_installment` · `not_card_installment`. `claimable`은 `null`(검토 가능, 인정 여부 미정) 또는 `false`(전제 불충족). `facts`의 키: `payment_method`, (할부면) `installment_months`, `paid_count`, `remaining_count`, `installment_price`, `threshold_card_won:200000`, `threshold_met`, `next_billing_on`(없으면 생략될 수 있음) |
| `dispute_paths` | 기존 `dispute-routes` 재사용 요약: `{available, case_id?, routes[{route, title, available, unavailable_reason, basis}], note}`. 사건이 없으면 `available:false`와 안내 `note` |
| `legal_sources[]` | 이 분석에 쓰는 법령·약관 문서 상태: `{source_id, title, kind, version, effective_from, article_count}` — **기준일 시행 중인 문서만** |
| `needs_more_info[]` | 더 확인해야 할 것 문장 목록 |
| `disclaimer` | 참고 자료 고지(권리 성립·위법 단정 안 함) |

- `basis[]` 항목 모양(법령·표준약관 인용): `{source_id, title, kind, article_id, article, heading, quote, source_version, effective_from, effective_until, repealed, as_of, status, in_force_at_as_of:true, verified:true, why}`. `basis_not_in_force[]`는 같은 모양이지만 시행 전·종료·폐지라 **근거로 쓰지 않는다**(`status`: `not_yet_effective` · `expired` · `repealed` · `invalid_dates`). UI는 `basis`만 "현재 기준"으로 표시하고 `basis_not_in_force`는 ``시행 전·종료`` 참고로 분리 표시한다.
- **표시 규칙**: `claimable:null`을 "받을 수 있음"으로, `contract_found:false`를 "권리 없음"으로 바꿔 쓰지 않는다.

### 13.3 P0-03 실행 가능한 마지막 날짜 — `/deadlines` · `/deadline-impact`

**`GET /api/award/passes/{pass_id}/deadlines?as_of=`** → `{pass_id, as_of, business{name, branch}, product_name, deadlines[], confirmed_count, unconfirmed_count, note}`

`deadlines[]` 항목: `{kind, label, date|null, status, days_left|null, is_explicit, basis{type, clause_id, clause_title, quote, derivation}, action, reason?, case_id?}`

| `kind` | 화면 이름 |
|---|---|
| `pass_expiry` | 이용권 만료일 (`Pass.contract.expires_on`) |
| `refund_request` | 환불 요청 마감일 |
| `refund_followup` | 환불 후속 확인일 (환불 확인 기록의 `expected_refund_on`; 없으면 미확인) |
| `pause_apply` | 휴회 신청 마감일 |
| `transfer_apply` | 양도 신청 마감일 |
| `extension_apply` | 연장 신청 기한 |
| `cancellation` | 계약 해지 신청 기한 |
| `auto_debit_cancel` | 자동결제 해지 가능 기한 |

- `status`: `unconfirmed`(날짜 없음·조항 없음·기한 미명시·기준 날짜(결제일 등) 미확보) · `passed` · `today` · `due_soon`(≤7일) · `upcoming` · `done`(환불 확인 `received`) · `partial`(환불 확인 일부 수령). `days_left`는 `date − as_of`(지났으면 음수), `unconfirmed`면 `null`.
- `basis.type`: `pass_contract` · `contract_clause` · `refund_check` · `none`. `derivation`은 계산 근거 문장. **계약서에 명시된 날짜·기간만 계산**하고, 없으면 `date:null` + `reason`으로 "미확인"을 표시한다.
- 정렬은 서버가 `date` 오름차순(미확인은 뒤)으로 해 준다. `confirmed_count`/`unconfirmed_count`를 그대로 표시한다.

**`GET /api/award/passes/{pass_id}/deadline-impact?new_expires_on=YYYY-MM-DD&as_of=`** → 저장하지 않는 미리보기

- `{pass_id, as_of, change{field:"contract.expires_on", before, after, saved:false}, deadlines[{kind, label, before_date, after_date, changed}], goals[{goal_id, status, next_check_on, affected, note}], drafts[{draft_id, case_id, route, status:"pending_approval", needs_reapproval:true, note}], notifications{stored[{notification_id, code, title, created_at}], payment_reminder_schedule_before[{offset_days, on, code}], payment_reminder_schedule_after[...], note}, events[{event_id, kind, source_ref, occurred_at}], note}`
- 알림 예정일은 기본 7·3·0일 전(`N09`/`N10`), 사용자 알림 설정이 있으면 그 날짜를 쓴다. `drafts`의 `needs_reapproval:true`는 계약 버전이 올라가면 승인 직전 재확인에서 `409 stale`이 될 수 있다는 안내다.
- 실제 변경은 기존 `PATCH /api/passes/{id}`(`expected_version` 필요)로 한다.

### 13.4 P0-04 여러 이용권 통합 최적화 — `GET /api/award/pass-portfolio?as_of=&days=`

- `{as_of, pass_count, priority_engine:"tasks.insights.cross_priorities", reused_priorities[], passes[], conflicts[], calendar{source, real_google_calendar, stub_is_not_real, events_checked, note}, ics_drafts[], calendar_write:false, note}`
- `passes[]`: `{pass_id, business{name, branch}, product_name, price, total_sessions, used_sessions, remaining_sessions, expires_on, days_left, unused_value, remaining_installment_principal, next_billing_on, usage_pace{…§2.2…}, confirmed_goal{goal, confirmed_at}|null, priority{rank, kind, why[]}|null, why[], conflicts[], alternatives[], expiry_urgency, recommended_order, first_to_watch}`
  - `expiry_urgency`: `expired` · `all_used` · `urgent`(≤7일) · `soon`(≤30일) · `later` · `unknown`
  - `recommended_order`: 서버 정렬 순번(1부터) · `first_to_watch`: `true`면 첫 번째로 지켜볼 이용권(1순위이며 `remaining_sessions`가 있을 때)
  - `alternatives[]`: `{kind(pause|extension|refund), label, contract_clause_found, suggested, note, estimated_value?(refund만, 단순 환산), estimate_note?}` — **계약서에 조항이 있을 때만 `suggested:true`**
  - `usage_pace`는 §2.2와 같은 모양(관측 3일 이상일 때만 예측)
- `conflicts[]`: `{type, pass_id?, pass_ids?, ...}` — `pace_shortfall`(이 속도면 남음; `projected_unused_sessions`, `projected_unused_value`), `expired_with_remaining`, `expiry_collision`(두 이용권 만료일 7일 내 겹침; `pass_ids`, `dates`), `expiry_day_event`(만료일 당일 캘린더 일정; **실제 Google Calendar일 때만**; `date`, `event_id`, `title`). 각 항목에 `message`(서버 문장).
- `calendar.source`: `google_calendar`(실제 연결) · `stub_not_real`(시험용 대역 — **충돌 판단에 쓰지 않음**) · `not_connected` · `reauth_required` · `error`. `stub_not_real`이면 `expiry_day_event` 충돌은 만들지 않는다.
- `ics_drafts[]`: `{pass_id, kind(pass_expiry|pace_check), label, date, title, uid, draft_only:true, written_to_calendar:false, ics, ics_sha256}` — **캘린더 쓰기 없음**. 화면은 초안임을 표시하고 파일로만 내려준다.

### 13.5 P0-05 실제 답변 기반 후속 관리 — `/api/award/gmail/*`

- 연결 `link`: `{link_id:"glink-…", thread_id, pass_id, case_id, goal_id, draft_id, status:"active", message_ids[], created_at, updated_at, last_reply_at, last_status}`. `GET /gmail/links` 항목에는 `reply_count`, `reply_status`(답변 없으면 `"no_reply"`), `last_reply{reply_id, message_id, classification, received_at, summary}|null`이 더 붙는다.
- 답변 `reply`(`POST /gmail/replies` 응답 · `GET /gmail/threads/{id}.replies[]`): `{reply_id:"grep-…", message_id, thread_id, link_id, case_id, goal_id, pass_id, sender, subject, body_excerpt(마스킹 1,200자), received_at, recorded_at, baseline{case_id, pass_id, remaining_amount, remaining_source, expected_refund_on, refund_status}, extracted{amounts[{value, raw}], dates[{date, raw}], conditions[{kind, text}]}, comparison{baseline_amount, baseline_amount_source, baseline_expected_refund_on, amount_difference|null, date_changed, amount_match}, classification, signals[], rejected, accepts, suggested_h9_response("received"|"partial"|null), suggested_action, applied_to_refund_check:false, auto_sent:false, prepared_draft_id|null}`
- `classification` 6종: `accepted`(수락) · `partial_accept`(부분 수락) · `rejected`(거절) · `deadline_changed`(기한 변경) · `needs_review`(추가 확인 필요) · `no_reply`(답변 없음 — 링크·스레드 상태에만). `signals[]`: `rejected`, `amount`, `date_changed`, `accepted_without_amount`, `conditions`. `conditions[].kind`: `penalty_or_fee` · `transfer_only` · `pause_only` · `bank_transfer` · `card_cancel` · `extra_docs`.
- **자동 반영 없음**: 답변은 `applied_to_refund_check:false`이고 환불 확인 기록을 바꾸지 않는다. `suggested_h9_response`·`suggested_action`은 제안일 뿐이며, 사용자가 기존 `POST /api/cases/{id}/refund-check`(§1.1)로 응답할 때만 기록된다. `prepare-request`는 기존 `prepare_re_request`를 불러 **승인 대기 초안만**(`draft_status:"pending_approval"`, `auto_sent:false`) 만들고, 보내려면 사용자 승인(§10.4 승인)이 필요하다.
- `POST /gmail/links`의 대상: `goal_id`를 주면 그 목표의 최신 `case_id`·`pass_id`를 채운다. `case_id`를 주면 그 사건의 `pass_id`를 채운다. 셋 다 없으면 422 `link_target_required`. 같은 스레드가 같은 대상에 이미 연결돼 있으면 `200 duplicate:true`, 다른 대상에 연결돼 있으면 409 `thread_already_linked`다.
- `record_reply`는 같은 `message_id`를 다시 보내면 재분석하지 않고 `200 duplicate:true`로 기존 답변을 돌려준다. Google 연결이 `needs_reauth`면 409 `reauth_required`다.

### 13.6 P0-06 결과 기반 개인화 — `/feedback` · `/personalization` · `/recommendations`

**`POST /api/award/feedback`** 본문 `{"target_kind", "target_id"?, "action":"accepted"|"rejected"|"edited", "reason"?, "edited_fields"? (list|dict), "recommendation_key"?, "pass_id"?, "case_id"?, "goal_id"?}`

- `target_kind` ∈ `recommendation` · `route` · `draft` · `step` · `deadline_action` · `reply_action`.
- `recommendation_key`는 `"종류:값"` 형식, 종류 ∈ `recommendation` · `route` · `topic` · `deadline` · `reply` · `step` · `action` (예: `route:card_company`, `topic:refund`, `deadline:refund_request`). 없으면 `target_id`로 `route:…` 등 자동 보정.
- 응답(201): `{feedback_id:"fb-…", target_kind, target_id, recommendation_key, action, reason, edited_fields, pass_id, case_id, goal_id, created_at, applied_for_personalization, source:"user_feedback"}`. 개인화가 꺼져 있으면 `applied_for_personalization:false`(기록은 남음).
- `edited`는 `edited_fields` 필수 · `rejected`는 `reason`·키·대상 중 하나 필요 · `recommendation` 외는 `target_id` 또는 키 필요.

**`GET /api/award/feedback`** → `{items[], total, setting, note}` (최신순).

**`GET /api/award/personalization?pass_id=`** → `{setting{enabled, explicit, updated_at, scope:"recommendations_only", note}, feedback_count, suppressed{enabled, items[{recommendation_key, count, last_at, actions[], source, reasons[], pass_id?}], note}, memories{total, confirmed, note}, facts_unchanged:true, note}`. `pass_id`를 주면 그 이용권의 기억만 센다(전역 기억 포함).

**`PUT /api/award/personalization`** `{"enabled": true|false}` (엄격한 bool) → `200 setting`. 끄면 `suppressed.items`가 비고 새 피드백은 적용되지 않는다(**기록은 유지**).

**`GET /api/award/passes/{pass_id}/recommendations`** → `{pass_id, items[], shown[], suppressed[], facts_unchanged:true, note}`. 각 item: `{key, kind(recommendation|route|deadline_action|reply_action), label, basis, pass_id, suppressed, shown, suppressed_reason|null}`.

- **억제(suppressed)** = 거절·수정 피드백과 거절된 요청서(`Draft.status=rejected`)로 같은 키(`route:card_company` 등)를 다시 권하지 않는 것. `suppressed:true`면 `shown:false`다.
- **사실 판단 불변(`facts_unchanged:true`)**: 피드백은 추천 문구·순서에만 적용된다. 사건 `decision`·`money`·`routes`·`reasons`와 안전 알림은 바뀌지 않는다. 기억 수정·삭제는 기존 `/api/memories`다. 모델 재학습 없음.

### 13.7 P0-07 월간 결과 리포트 — `GET /api/award/result-report?month=YYYY-MM&format=json|pdf`

- `month` 생략 시 이번 달(KST). `format`은 `json`(기본) 또는 `pdf`(다른 값 422 `invalid_format`; 빈 문자열은 json). `month` 형식 오류는 422 `invalid_month`.
- JSON 최상위: `{title, report_kind:"monthly_money_result", month, generated_at, data_as_of, timezone:"Asia/Seoul", disclaimer, summary[{label, value}], managed_contracts[], resolved_contracts[], confirmed_received, remaining_unrecovered, confirmed_repayments, loan_receivables, expected_unconfirmed[], potential_prevention, ai_work, approval_history[], data_sources[], privacy{masked, mask_count}}` — 개인정보는 `mask_deep`로 마스킹된다.

| 섹션 | 모양 | 의미 |
|---|---|---|
| `confirmed_received` | `{total, this_month, items[{case_id, pass_id, where, received_total, received_this_month, expected_refund_amount, last_responded_at, status, source}], unmeasured[{pass_id, note}], definition}` | **사용자가 H9 환불 확인에 응답해 확인된 실제 수령액만** 합계. 금액 기록 없는 '받았어요'는 `unmeasured[]`로 분리 |
| `remaining_unrecovered` | `{total, items[{case_id, pass_id, where, remaining_amount, expected_refund_amount, received_amount, status, expected_refund_on, source}], definition}` | 환불 확인 기록의 남은 미회수액 합계 |
| `expected_unconfirmed[]` | `{case_id, pass_id, unused_value|null, note}` | 환불 확인 응답 전 **단순 환산액** — 합계에 넣지 않음 |
| `confirmed_repayments` | `{total, this_month, items[{loan_id, counterparty_ref, role, role_label, confirmed_total, this_month, last_confirmed_on, source}], definition}` | 증빙 확인(`CONFIRMED`)된 상환만 별도 합계(환불 수령액과 합치지 않음) |
| `loan_receivables` | `{total, items[{loan_id, counterparty_ref, balance, due_on}], definition}` | 빌려준 돈(lender) 진행 중 약속의 확인 기준 잔액 |
| `potential_prevention` | `{title, monetary_value:null, counted_in_money_totals:false, items[{label, count}], note}` | **금액 환산 금지**(항상 `null`, 합계에 안 들어감). N20·N25/N26·N28·N27·준비된 요청서 초안 건수 |
| `ai_work` | `{has_data, tasks_tracked, tasks_completed, steps_done, tool_calls, tool_success, tool_failures, replans, drafts_prepared, mock_outbox_items, source, model_calls, decisions{ACTION, HOLD, SILENT}, notifications_created, records}` | 저장 기록에서 센 실제 작업 카운터 |
| `approval_history[]` | `{at, kind, message}` | 승인·거절·무효·본문 수정·모의 발송·재계획·중단·완료 이력(최근 80건) |
| `managed_contracts[]` / `resolved_contracts[]` | `{pass_id, business, product_name, price, payment_method, total_sessions, used_sessions, remaining_sessions, unused_value, remaining_installment_principal, expires_on, settled}` | 관리 중/해결된 이용권 |
| `summary[]` | `{label, value}` | 화면에 그대로 쓰는 요약 8줄(문자열 `value`, 예: "1,920,000원", "금액으로 환산하지 않음") |

- PDF 실패: `404` 아님(리포트 전용 500) — 500 `{"error":"pdf_font_missing"}` 또는 500 `{"error":"pdf_generation_failed"}`. 빈 PDF로 대체하지 않는다. PDF 파일명 `ttedon-result-report-YYYYMM.pdf`, `Cache-Control: no-store`.
- **금액 분류 규칙(§9.4 계속)**: 서버가 섹션을 나눠 주므로 UI는 `confirmed_received.total`·`remaining_unrecovered.total`·`confirmed_repayments.total`·`loan_receivables.total`을 **서로 합산하지 않고**, `expected_unconfirmed`·`potential_prevention`을 실적으로 표시하지 않는다.

### 13.8 조건부 18~20 — `/conditional-scope` · `/transfer-review`

- `GET /api/award/conditional-scope` → `{policy:"S16_roadmap_S17_conditional", count:3, items[], statuses{"18":"read_only_review_available", "19":"not_implemented_until_real_data", "20":"blocked_until_consent_policy"}, note}`
  - 각 item: `{id, key, title, status, implemented, mode(read_only|disabled|blocked), summary, in_scope[], out_of_scope[], guarantees{read_only, other_user_data_access:false, fake_data:false, writes|synthetic_prices|consent_policy_required}, roadmap_note, required_before_ready[]}`
  - 18 `resale_transfer_review`: **읽기 전용 검토만 제공** · 19 `market_price_comparison`: **미구현(임의 시세 없음)** · 20 `family_sharing`: **정책 전 차단(타인 정보 열람 없음)**.
- `GET /api/award/passes/{pass_id}/transfer-review?as_of=` → `{item_id:"18", pass_id, as_of, mode:"read_only", read_only:true, other_user_data_access:false, write_actions:[], transfer_clause_found, transfer_clauses[], remaining_sessions, expires_on, transfer_apply_deadline(deadlines의 transfer_apply 항목|null), checklist[{id, question, answer_from_record(bool|null), evidence, clause_id?, note}], disclaimer}`
  - `checklist[].id`: `contract_allows` · `remaining` · `deadline` · `business_status` · `writer_consent`. `answer_from_record:null`은 "이 화면이 판단하지 않음(사업자 확인 필요)"이다 — 체크 완료로 표시하지 않는다.
  - 상세는 `docs/award/P0_18_20_SCOPE.md`.

### 13.9 오류·빈 상태·표시 규칙 요약

- 빈 목록: `links:[]` · `replies:[]` · `items:[]` · `deadlines[]`는 8종이 항상 다 오고 날짜만 `null`이다. 빈 배열을 "없는 권리"로 바꿔 말하지 않는다.
- `pass_not_found` 404는 모든 `/passes/{pass_id}/…`와 `/personalization?pass_id=`·`/recommendations`에 공통. 다른 세션의 이용권·사건·목표도 404로만 보인다.
- 409 `thread_already_linked` → `existing_link_id`로 기존 연결을 보여 준다. 409 `link_stale` → `new_case_id`의 새 사건에 다시 연결 안내. 409 `pending_draft` → `draft_id`의 초안 화면으로 안내.
- 읽기 전용 미리보기(`contract-review`·`deadlines`·`deadline-impact`·`pass-portfolio`·`transfer-review`)는 저장하지 않는다. "변경됨"으로 표시하지 않는다.
- 모든 award 응답의 문장은 서버 문장을 그대로 쓴다. `level:"check"`, `claimable:null`, `answer_from_record:null`, `facts_unchanged:true`, `saved:false`, `calendar_write:false`, `auto_sent:false`를 무시하고 단정하지 않는다.

---

## 14. 카카오 로컬 · 카카오 로그인 (#100 · #102)

### 14.1 카카오 로컬 장소 검색 (#100) — `GET /api/public-data/local/search`

| 요청 | 성공 | 실패 |
|---|---|---|
| `GET /api/public-data/local/search?query=&size=&page=&x=&y=&radius=&category_group_code=` | `200 {source:"kakao_local", query, items[{place_id, name, category, category_group_code, phone, address, road_address, place_url, x, y, distance}], total_count, pageable_count, is_end, page, size, provenance}` | 409 `connection_pending`(키 없음) · 422 `invalid_query`(빈 검색어·좌표 짝×·반경 0~20000 밖) · 429 `rate_limited`(세션 호출 한도, `Retry-After`) · 429 `upstream_rate_limited`(카카오 사용량 소진 — 카카오가 400+code -10을 주면 서버가 429로 바꾼다) · 502 `upstream_auth_failed`(카카오맵 사용 설정 꺼짐 등 401/403) · 502 `upstream_unreachable` / `bad_response` |

- **#100 변경점**: 카카오 운영정책상 검색 결과를 캐시·저장하지 않는다 — `KAKAO_CACHE_TTL_S = 0`, `GET /api/public-data/status`의 카카오 항목 `cache_ttl_s: 0`, `provenance.cached:false`. **이용권·기억·판단 근거·브라우저 저장소에 결과를 남기지 않는다.**
- 화면("업체 위치·전화 찾기" 카드, `/passes/{id}` 상세 — #100): 버튼을 누를 때만 검색한다(자동 호출 없음). 검색어는 이용권에 적힌 `business.name` + `business.branch`를 공백으로 이어 50자까지 자른다(`frontend/lib/places.ts placeQuery`). `size=5` 고정.
- 결과 항목의 전화번호는 숫자 7자 이상일 때만 `tel:` 링크, `place_url`은 `place.map.kakao.com`의 http(s) 주소일 때만 "지도 보기" 링크로 쓴다(그 밖의 주소는 링크를 만들지 않는다).
- 오류 문구 매핑(`placeErrorText`): `connection_pending`·`upstream_auth_failed` → "장소 검색이 아직 연결되지 않았어요…", `rate_limited`·`upstream_rate_limited` → "지금은 검색이 많아요…", 그 밖 → "장소를 찾지 못했어요…". **어느 경우든 "카카오맵 열기"(`https://map.kakao.com/link/search/{query}`) 버튼은 남긴다.** 결과가 비면 "검색된 곳이 없어요…". 결과가 있으면 이름이 비슷한 다른 곳일 수 있다는 확인 안내를 띄운다.
- 로딩: 검색 중 버튼 비활성 + "찾고 있어요…", 끝나면 "다시 찾기".

### 14.2 카카오 로그인 (#102) — `/api/auth/*`

| 요청 | 성공 | 실패 |
|---|---|---|
| `GET /api/auth/providers` | `200 {google: bool, kakao: bool, stub: bool}` — `true`면 그 버튼이 실제 회사 로그인으로 간다. 키 값은 응답에 없다 | — |
| `GET /api/auth/kakao/login` | `302` 카카오 동의 화면(`kauth.kakao.com/oauth/authorize`, `state`+PKCE `S256`). HttpOnly `kch_oauth_state` 쿠키(600초) 설정 | 503 `{"error":"oauth_not_configured","detail":"로그인 설정이 아직 없어요"}`(`KAKAO_LOGIN_ENABLED` 꺼짐·키 없음) · 리디렉션 URI 검증 오류 |
| `GET /api/auth/kakao/callback?code=&state=` | `302` → `AUTH_SUCCESS_REDIRECT`(없으면 `{base}/api/me`). `kch_session` 쿠키 설정, `kch_oauth_state` 삭제 | 400 `oauth_denied`(사용자 거부·`error` 파라미터) · `invalid_state`(state 쿠키 없음·불일치·만료) · `missing_code`, 503 `oauth_not_configured` · `capacity_full` · `login_failed`, 502 `oauth_failed`(카카오 토큰·사용자 정보 실패) |
| `GET /api/auth/google/login` · `/api/auth/google/callback` | 같은 흐름(Google) | 같은 오류 모양 |
| `POST /api/auth/logout` | `200 {logged_out:true}` (쿠키만 끊고 계정 데이터는 유지) | — |

- **버튼 상태 읽기**: 화면은 `GET /api/auth/providers`를 먼저 읽고 `google`/`kakao`가 `true`인 버튼만 실제 로그인 URL(`/api/auth/google/login`·`/api/auth/kakao/login`, `API_BASE` 기준)로 보낸다. `false`인 버튼은 "준비 중" 안내를 띄우고, "로그인 없이 둘러보기"(게스트)는 항상 연다. 읽기 실패 시 `{google:false, kakao:false, stub:true}`로 간주(둘 다 데모). `stub:true`는 시험·로컬용 가짜 Google provider다.
- **켜지는 조건**: 카카오는 `KAKAO_LOGIN_ENABLED=true` && `KAKAO_REST_API_KEY`(카카오 로컬 검색과 같은 앱·같은 키)가 있어야 `kakao:true`. Google은 `GOOGLE_OAUTH_CLIENT_ID`·`GOOGLE_OAUTH_CLIENT_SECRET`이 있어야 `google:true`. `AUTH_PROVIDER=stub`이면 둘 다 stub(데모). 프로덕션에서 `KAKAO_LOGIN_ENABLED=true`인데 `KAKAO_REST_API_KEY`가 없으면 서버가 시작하지 않는다.
- **계정**: 카카오는 `(provider:"kakao", 카카오 회원번호 id)`로 계정을 이어 간다. 이메일로 Google 계정과 합치지 않는다. 이메일은 카카오가 `is_email_valid && is_email_verified`로 확인한 값만 쓴다(없어도 로그인 됨). 닉네임·프로필 사진을 받는다. 카카오 액세스 토큰은 저장하지 않는다.
- **콘솔 설정(키 발급 필요·별도 인계)**: 카카오 디벨로퍼스 → 내 애플리케이션 → [앱] > [플랫폼 키] > **REST API 키**에서 `KAKAO_REST_API_KEY`, 같은 화면 안의 **리다이렉트 URI**에 `{APP_BASE_URL}/api/auth/kakao/callback` 등록, **클라이언트 시크릿** 생성·활성화(`KAKAO_CLIENT_SECRET`), 카카오 로그인 활성화 ON, 플랫폼 Web 사이트 도메인 등록. 상세 절차는 [`docs/auth-social-login.md`](../auth-social-login.md).
- 디자인 규칙(바꾸지 말 것): 카카오 `#FEE500` 바탕·검정 말풍선·`#000000` 85% 글자·모서리 12px·문구 "카카오 로그인"(심볼 생략 금지), Google 밝은 테마·`#747775` 테두리·`#1F1F1F` 글자·4색 G. 현재 구현은 `frontend/components/td/social-login.tsx`.

---

## 15. 승인 만료 · 재검증 계약 — `#106` 반영 확정 (2026-12-22)

기준 구현: `#106` `10508c5d`(영우님, `fix/tech-approval-reverify`, `#93` 기반 → RC3에서 `#104`와 함께 통합). 문서 기준 파일 `/workspace/downloads/APPROVAL_EXPIRY_INTEGRATION_CONTRACT.md`의 권장 중 **실제 구현된 계약**은 아래와 같다. `#106` 회귀 테스트 52건(`backend/tests/test_approval_reverify_guards.py`)이 통과하고, RC2까지 `xfail`이던 승인 안전성 스펙 2건(`backend/tests/test_v15_safety_approval_boundary.py`)은 **xfail을 제거해 일반 회귀 테스트로 통과**한다(동결 38개 안전성 평가셋과는 별도 파일).

### 15.1 지금 RC3의 실제 계약

- **유효기간 기준은 `verified_at`**: 만료 시각 = `Draft.verified_at + approval_ttl_s`(기본 24시간·86,400초). `verified_at`은 없을 수 있고(`null` 허용) 그때는 `created_at`이 기준이다. **서버 판정은 UTC, 화면 표시는 KST.**
- **본문 수정·빈칸 채우기는 유효기간을 늘리지 않는다**: 고치거나 빈칸을 채워 새 `Draft`가 생겨도 `verified_at`은 원래 검증 시각 그대로다(만료 뒤에도 고치고 빈칸을 채울 수는 있다). 24시간을 새로 주는 것은 **재검증(`reverify`)만**이다.
- **확인된 목표가 바뀌면** 그 목표로 만든 대기 중 요청서는 즉시 `invalidated`가 된다. 다른 경로로 목표가 바뀌어도 승인·수정·재검증 때 다시 확인해 잡는다. **알림 날짜·말투만 바뀐 것은 목표 변경이 아니다**(같은 목표를 다시 저장해도 그대로 유효).
- `Draft.status` 6종: `pending_approval` · `approved` · `mock_sent` · `rejected` · `invalidated` · `superseded`. **`expired`·`needs_revalidation` 같은 새 상태 값은 없다** — 만료는 승인 시 409로 판정한다.
- `POST /api/drafts/{draft_id}/approve` (보내는 값 없음) → 만료면 **409**
  ```json
  {"error":"approval_expired","detail":"…","draft":{…},"expires_at":"2026-12-23T02:31:41Z","server_time_utc":"2026-12-23T03:31:41Z","ttl_seconds":86400,"recover_url":"/api/drafts/{draft_id}/reverify"}
  ```
  요청서는 `pending_approval` 그대로, 자동 승인·자동 발송 없음. 화면은 409를 받으면 **승인 실패로 닫지 말고** "승인 기간(24시간)이 지났어요" 안내 + 다시 검증(`recover_url`) 버튼을 띄운다. 이미 `mock_sent`면 같은 결과를 돌려준다(두 번 눌러도 발송 1건).
- `POST /api/drafts/{draft_id}/reverify` (**보내는 값 없음**) → **201 새 `Draft`** (새 `draft_id`, `status:"pending_approval"`, `verified_at`·`created_at`이 검증 시각으로 새로 찍혀 24시간이 다시 시작된다). **새 `draft_id`로 다시 승인**받아야 하고 이전 토큰은 다시 승인되지 않는다. 실패 409: `approval_not_expired`(아직 기간 안) · `stale` · `incomplete` · `rejected` · `already_sent` · `busy`.
- **모든 409 `stale`에 `reverify_issues`**(바뀐 것을 화면 문구로 바꾼 목록, 예: `["확인된 목표가 바뀌었어요"]`)가 붙는다. `new_case_id`·`new_draft_id`가 둘 다 `null`이면 이어받은 요청서가 없다는 뜻이다 — 같은 공지를 다시 넣으면 새로 판단해 요청서를 만든다(그 사건의 요청서가 **모두 무효이고 이어받은 사건이 없을 때만**).
- **동시성**: 두 워커가 동시에 수정·승인하거나 목표를 바꿔도 발송은 최대 1건이고, 바뀐 옛 토큰은 모두 `stale`이 된다. **PostgreSQL**: 무효 처리가 롤백되지 않고 저장된다(메모리와 동일, PG16 테스트 확인 — `#106` 결함 5 수정).
- `GET /api/drafts/{draft_id}`·사건 응답의 `Draft`에서 `status`·`created_at`·`verified_at`·`snapshot`을 읽는다. 목록은 `GET /api/cases/{case_id}/drafts`·`Case.draft_ids[]`·`Goal.approval.draft_ids[]`.

### 15.2 화면이 할 일 (UI)

| # | 상황 | 화면 행동 |
|---|---|---|
| 1 | 승인 409 `approval_expired` | "승인 기간(24시간)이 지났어요" 안내 + `recover_url`로 재검증 버튼. `draft`는 그대로 보여 준다. 클라이언트 시계로 버튼을 미리 숨기지 않고 서버 409를 따른다(남은 시간 표시가 필요하면 `expires_at`/`server_time_utc`를 쓰거나 `verified_at`+24h로 계산) |
| 2 | 목표 변경으로 옛 요청서 `invalidated` · 409 `stale` | `reverify_issues` 문구를 보여 주고 새 요청서를 안내한다. 옛 요청서를 승인 버튼으로 다시 보내지 않는다 |
| 3 | **만료 안내·재검증 버튼 (아직 UI 미구현 — 이 항목만 남음)** | 만료 요청서에는 만료 안내와 "다시 검증" CTA를 보여 준다. 재검증 응답의 **새 `draft_id`**로 화면을 바꿔 끼운다 |
| 4 | 알림 날짜·말투만 변경 | 요청서 유효 — 무효화 문구를 띄우지 않는다 (`#106` 반영) |
| 5 | PostgreSQL 무효 처리 | 409 뒤 `GET`으로 다시 읽어도 `invalidated` 유지 (`#106` 반영) |

- `#106`가 추가한 권장 필드(`approval_status`·`can_approve`·`blocked_reason`·`revalidation_required`·`expired_at`)는 **아직 응답에 없다**. 화면은 `Draft.status`·`verified_at`·409 본문(`error` 코드)으로 동작한다. 409 본문 키는 기존처럼 `error`다(권장안의 `code`가 아니다 — `data.error`로 읽는다).
- **동결 기대값과 분리**: 승인 우회 회귀는 `docs/pm/eval/expected_cases_v1_4.json`(SHA256 `968692ca…a9a5`)과 무관한 별도 파일(`tests/test_approval_reverify_guards.py`, `tests/test_v15_safety_approval_boundary.py`)로 관리한다. 동결 평가셋은 바꾸지 않았다.

---

## 16. RC3 단일화 — canonical(`/api/*`, `app/v15/*`) vs 호환 별칭(`/api/award/*`)

`#101`(`/api/award/*`)과 `#104`(B~H, `/api/*` v15)에 겹치던 7개 영역의 **판단·저장 로직을 `app/v15/`의 강화된 정책으로 단일화**하고, `/api/award/*`와 #101 프런트 화면은 **호환 어댑터**로 유지한다. 중복 저장소(`award_feedback`·`award_gmail_link`·`award_gmail_reply`·`award_personalization`)는 더 이상 쓰지 않는다.

| 영역 | canonical (판단·저장) | 호환 별칭 (#101 유지) | 단일화 내용 |
|---|---|---|---|
| 계약 검토 | `app/v15/contract_ops.py` — `analyze_clauses`·`clauses_by_category`·`installment_defense_check` · `POST /api/prepay/contract-review`·`GET /api/passes/{id}/prevention-plan` | `GET /api/award/passes/{id}/contract-review` (`app/award/contract_terms.py` 어댑터) | 조항 카테고리·불리 표시·할부 항변 요건 판단을 v15 한 규칙으로. `expiry_forfeit`·`auto_pay_cancel_fee` 등 #101 패턴도 v15 불리 표시 kind로 판정하고 award는 패턴 id·근거 표시만 변환. award의 `basis`(원문 대조 `verified`)·`dispute_paths`·`legal_sources`는 표시 전용 |
| 행동 기한 | `contract_ops.action_deadlines` (절대 날짜·월일·만료일 기준 N일 전/후) · `POST /api/passes/{id}/prevention-plan/recompute` | `GET /api/award/passes/{id}/deadlines`·`/deadline-impact` (`app/award/deadlines.py` 어댑터) | `analyze_clauses`+`action_deadlines` 결과를 8종 기한 계약으로 변환. #101 계약은 만료일 기준만 확정하고 결제일·청구일 기준은 미확인으로 둔다(정책 차이를 어댑터에서 명시). `refund_followup`은 환불 확인(H9) 기록의 예정일만 |
| 포트폴리오 | `app/v15/portfolio.py` — `analyze` (이용 속도·위험·대안 가능성·환불 단순 환산액·개인화 반영) · `POST/GET /api/portfolio` | `GET /api/award/pass-portfolio` (`app/award/portfolio.py` 어댑터) | 위험·이용 속도·대안(조항 근거·`estimated_amount`)을 v15 `analyze`(저장 없음)에서. award는 N05 `cross_priorities` 순위·만료일 충돌(`expiry_collision`)·ICS 초안·Calendar 실제/대역 구분만 덧붙임 |
| 답변 후속 | `app/v15/replies.py` — `link_thread`·`assess_reply`·`confirm_reply`·`prepare_followup` · `gmail_thread_link`·`counterparty_reply`·`reply_settlement` · `/api/replies*`·`/api/cases/{id}/followup-request` | `/api/award/gmail/*` (`app/award/replies.py` 어댑터) | 스레드·답변·합의를 **같은 저장소**에 한 번만. 답변 추출(금액·날짜·조건)·분류·중복 `message_id` 방어·신뢰 구분은 v15. 추출기에 월일 날짜·조건 종류를 보강해 두 화면 모두 같은 결과. award의 `baseline`·`comparison`·`suggested_h9_response`는 같은 문서에서 변환, 후속 요청서는 v15 `prepare_followup`→`prepare_re_request` 한 경로 |
| 피드백·개인화 | `app/v15/feedback.py` — `record_feedback`·거절 쿨다운 사다리(7일→30일→유지)·`set_personalization` · `recommendation_feedback`·`personalization_setting` · `/api/recommendations/feedback`·`/api/personalization` | `/api/award/feedback`·`/api/award/personalization`·`/api/award/passes/{id}/recommendations` (`app/award/feedback.py` 어댑터) | 기록·설정 문서·기억 연결이 같은 저장소. 개인화 끄기는 두 API 어느 쪽으로 해도 같은 설정을 끈다. #101의 키별 `suppressed` 목록·`recommended` 후보는 같은 기록에서 변환(별도 테이블 없음) |
| 월간 리포트 | `app/v15/monthly_report.py` — `collect_actual`·`collect_expected`·`collect_prevented`·`build_report` · `monthly_report` 문서 · `POST /api/reports/monthly/generate`·`GET /api/reports/monthly/*` | `GET /api/award/result-report` (`app/award/result_report.py` 어댑터) | 입금·상환·예상 잔액 집계(중복 입금 키 방지 포함)를 v15 수집기로 한 번만. award 결과 리포트는 같은 `monthly_report` 스냅샷과 같은 숫자를 쓰고, 섹션(`confirmed_received`·`remaining_unrecovered`·`confirmed_repayments`·`loan_receivables`·`ai_work`·`approval_history`)과 결과 PDF 레이아웃만 #101 계약으로 유지. `potential_prevention`은 #101 계약대로 금액 환산 없음(`monetary_value:null`) |
| 양수 검토 | `app/v15/transfer_review.py` — `review` · `transfer_review` 문서 · `POST/GET /api/transfer-reviews*` | `GET /api/award/passes/{id}/transfer-review` (`app/award/scope.py` 어댑터) | 양도 가능성·잔여 횟수·수수료·사업자 상태 판단은 v15. award는 읽기 전용 체크리스트(`checklist[]`) 모양으로 변환하며 저장하지 않는다. `conditional-scope`(18~20 상태표)는 #101 고유 |

**중복 방지 확인(단일화 회귀 테스트 `backend/tests/test_v15_unification_rc3.py` 4건)**
- **저장**: 피드백 → `recommendation_feedback` 1건, 답변 → `counterparty_reply` 1건(같은 `message_id`를 반대 경로로 보내도 `duplicate:true`로 새 저장 없음), 월간 → `monthly_report` 스냅샷 1개를 두 API가 공유.
- **집계**: 같은 환불 확인 응답을 두 번 보내도 `actual`·`confirmed_received` 모두 300,000원 1회만 집계된다.
- **초안**: 후속 요청서는 award `prepare-request`·v15 `followup-request` 어느 쪽으로 눌러도 승인 대기 초안 1건(`created:false`로 같은 `draft_id`).
- **알림**: `deadline-impact` 미리보기는 저장·알림 생성 없음. v15 계획 재계산 알림은 `notification_id`로 중복 차단(`#104` 그대로).

**정책 차이를 그대로 보존한 곳(어댑터에서 명시)**
- 만료일 기준을 넘어 결제일·청구일 기준 조항도 계산하는 v15 예방 계획과 달리, #101 `deadlines`는 만료일 기준 조항만 확정하고(§13.3) 결제일 기준은 미확인으로 둔다.
- 피드백은 v15에서 `edited`가 "수정 문구 제안"으로 다시 보이지만, #101 `suppressed`는 거절·수정을 같은 키 반복 억제로 표시한다(같은 기록의 두 뷰).
- 잠재 예방은 v15 월간 리포트에서 `prevented`(확정 아님·합계 제외 추정액)로, #101 결과 리포트에서는 `potential_prevention`(금액 환산 없음)으로 보여 준다. 두 보고서 모두 실제·예상 합계에 더하지 않는다.

## 부록. 현재 화면 경로(참고)

`/` 홈 · `/passes` 이용권 목록 · `/passes/{id}` 이용권 상세 · `/passes/{id}/edit` 수정 · `/register` 등록 · `/register/pass` 직접 등록 · `/register/upload` OCR 업로드 · `/cases/{id}` 사건 상세 · `/cases/{id}/refund` 환불 예정일·확인 · `/loans/new` 차용 등록 · `/loans/{id}` 차용 상세 · `/goals/{id}` 맡긴 일 상세 · `/notifications` 알림함 · `/records` 처리 기록 · `/refunds` 환불 달력 · `/memory` 기억 · `/settings` 설정 · `/agent` 대화 · `/lab` 판단 실험실 · `/login` 로그인 · `/notices` 받은 소식 · `/notices/new` 소식 전달

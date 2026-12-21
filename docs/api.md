# 백엔드 API (화면 연결용)

담당: 테크 리드. 데이터 모양은 [`docs/schemas/`](schemas/) (필드 snake_case, 돈은 원, 날짜 `YYYY-MM-DD`).
지금 판단은 **LangGraph 공지 그래프**(`app/graph/notice_graph.py`)입니다. `OPENAI_API_KEY`가 있으면 공지 종류를 AI가 읽고(구조화 출력, 근거 문장이 원문에 없으면 버림), 없거나 실패하면 단어 규칙으로 읽습니다(처리 기록에 어느 쪽인지 남김). 판정·금액·경로는 코드 규칙입니다. 근거 조항은 경로마다 검색기(`app/rag`)로 찾고 인용 검증(`app/verify/citations.py`)을 통과한 것만 요청서에 붙입니다(`app/graph/evidence.py`). 어느 경로에도 근거가 없으면 HOLD(`citation_not_verified`). 요청서는 키가 있으면 요청서 작성 AI, 없으면 같은 검사를 거치는 규칙 문장(`app/graph/drafting.py`)입니다. 저장은 **메모리**라 서버를 다시 켜면 사라집니다. 주소와 응답 모양은 근거 검색·DB를 붙여도 그대로입니다.

## 로컬 실행

```bash
cd backend
FIXTURES_DIR=$PWD/tests/fixtures ALLOW_INCOMPLETE_APPROVAL=true uv run uvicorn app.main:app --reload
```

- `FIXTURES_DIR`: 이용권 JSON 폴더 (안 주면 `data/fixtures/`). 위 예는 사용자 A 예제
- `ALLOW_INCOMPLETE_APPROVAL=true`: 근거 인용이 없는 요청서도 승인 허용. **가짜 파이프라인으로 화면 만들 때만** 켭니다 (기본 false → 409 `incomplete`)
- API 문서: http://localhost:8000/docs

## 세션 (먼저 한 번)

모든 `/api/*`는 **게스트 세션 쿠키**가 있어야 합니다. 없거나 만료면 **401**. (`/health`, `POST /api/session`만 예외)

```
POST   /api/session  → 201 {"created": true,  "expires_in_s": 86400}  새 세션 (예제 이용권으로 시작)
                     → 200 {"created": false, ...}                    쿠키가 살아 있으면 이어 씀
DELETE /api/session  → 204  내 세션 데이터 삭제 + 쿠키 삭제
```

- 쿠키 `kch_session`은 HttpOnly라 화면 코드에서 읽을 수 없습니다. **모든 fetch에 `credentials: "include"`**, SSE는 `new EventSource(url, { withCredentials: true })`
- 세션마다 데이터가 따로입니다. 다른 세션의 사건·요청서는 **404**로만 보입니다 (존재 자체를 숨김)
- 마지막 사용 후 24시간(`SESSION_TTL_S`)이 지나면 삭제. 만들고 한 번도 안 쓴 세션은 10분(`SESSION_FRESH_TTL_S`)
- 쿠키는 브라우저를 닫을 때까지 유지(Max-Age 없음). 서버에서 만료되면 401 → 화면이 POST를 다시 부른다
- 500개(`MAX_SESSIONS`)가 차면 **새 세션을 거절**(503, `Retry-After`). 쓰고 있는 세션은 밀어내지 않는다
- 같은 IP에서 10분에 10개(`SESSION_CREATE_LIMIT`/`_WINDOW_S`)를 넘게 만들면 429. 쿠키가 살아 있는 재호출은 세지 않음
- 프록시 뒤 배포면 `TRUSTED_PROXY_HOPS`(앞단 프록시 수, 보통 1)와 `TRUSTED_PROXY_CIDRS`(믿는 프록시 대역)를 **함께** 설정
  (홉만 넣으면 시작 실패). 접속한 쪽이 그 대역일 때만 X-Forwarded-For를 보고, 오른쪽부터 믿는 대역 주소를 건너뛴
  첫 주소를 IP로 씀 → 홉을 크게 잡거나 앱에 직접 접속해도 위조 헤더로 429를 피할 수 없음. 직접 노출이면 0 유지
- 배포 체크: 앱 포트를 외부에 직접 열지 않기, 플랫폼 프록시 대역 확인 — 배포 PR에서 실측
- 용량 정책: 한 IP의 생성 제한은 여러 IP를 쓰는 공격까지 막지 못한다. 그 경우에도 **기존 사용자는 밀려나지 않고**
  새 사용자만 503. 데모 규모(동시 수십 명)에 맞춘 선택이며, 실서비스는 로그인·CAPTCHA·Postgres 저장이 필요
- 세션을 지우거나 만료되면 진행 중인 처리와 SSE도 멈춘다
- 서버를 다시 켜면 세션도 사라집니다 (재시작 복원은 Postgres 단계)
- 배포(https): `SESSION_COOKIE_SECURE=true`. 화면과 API 도메인이 다른 사이트면 `SESSION_COOKIE_SAMESITE=none`도 함께, `CORS_ORIGINS`에 화면 주소

## 흐름

```
POST /api/session            → 201 (쿠키)
POST /api/notices            → 202 { notice_id, case_id, case_url, stream_url }
GET  /api/cases/{id}/stream  → SSE 진행 단계 … case.done
GET  /api/cases/{id}         → 200 Case   (처리 중이면 202 {"status":"running"})
GET  /api/cases/{id}/drafts  → Draft[]
POST /api/drafts/{id}/approve | reject     PUT /api/drafts/{id} {"body"}
POST /api/drafts/{id}/info {"items": [{"label", "value"}]}   ← 필수 빈칸 채우기
GET  /api/outbox · /api/records?case_id= · /api/passes
```

## 공지 보내기

`POST /api/notices`

```json
{ "pass_id": "pass-a", "body": "12월 15일부로 운영을 종료합니다.", "channel": "group_chat" }
```

정정 공지는 `"corrects_notice_id": "<원래 notice_id>"`를 붙입니다. 지점은 `branch_text`로, 없으면 본문 속 "OO점"으로 비교해 내 지점이 아니면 SILENT(`other_branch`)입니다.

**소식 출처 신뢰도**: `"source_trust": "official" | "sms" | "community"` (기본 `official` — 기존 요청과 호환). 공식 근거 없이 `community`(커뮤니티 글)만 있으면 요청서를 만들지 않고 HOLD(`missing_notice_source`)로 보류합니다. 같은 내용의 공식 공지가 나중에 오면 그때 정상 판단합니다.

**관련 공지**(종료·승계 공지, 또는 정정 공지)가 처리되면 그 이용권의 대기 중 요청서는 무효(`invalidated`)가 되고, 새 사건의 `supersedes_case_id`에 옛 사건이 들어갑니다 (S03). 가격 안내·휴업·소문은 기존 요청서를 건드리지 않습니다.
공지가 거의 동시에 여러 건 와도 **나중에 접수된 관련 공지가 기준**입니다. 먼저 접수됐는데 늦게 끝난 공지는 요청서를 만들지 않고 SILENT(`newer_notice_exists`)로 끝납니다.

## 진행 단계 (SSE)

`GET /api/cases/{case_id}/stream` — `event:` 이름과 `data:` [`ProgressEvent`](schemas/ProgressEvent.schema.json)

`event.received → precheck.done → contract.read → rules.search → verify.done → draft.ready → case.done`

- 사전 확인에서 멈추면 `precheck.done` 다음 바로 `case.done`, 분류에서 멈추면 중간 단계가 빠집니다
- 요청서 작성기가 검사·재작성 한도까지 통과하지 못하면 요청서 없이 `HOLD` `execution_failed` (승인·발송 불가, S01-V06)
- `case.done`의 `detail` = 판정(`ACTION`/`SILENT`/`HOLD`). 받으면 `GET /api/cases/{id}`로 사건을 불러옵니다
- `case.error`: 실패. `detail`에 안내 문구. 다시 시도 버튼
- 늦게 연결해도 지나간 단계부터 다시 보냅니다. **끊기면** `GET /api/cases/{id}`를 2초마다 → 200이면 멈춤 (202 처리 중, 500 실패)
- 120초 안에 끝나지 않으면 `case.error`(같은 `ProgressEvent` 모양, `detail` = 시간 초과)를 보내고 닫습니다

## 승인 · 거절 · 본문 수정

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/drafts/{id}/approve` (보내는 값 없음) | 200 Draft `status: "mock_sent"`. 다시 눌러도 200 같은 결과, 모의 발송함 1건 | 409 `stale`, `rejected`, `busy`, `incomplete` |
| `POST /api/drafts/{id}/reject` | 200 Draft `status: "rejected"` | 409 `already_sent`, 409 `stale` |
| `PUT /api/drafts/{id}` `{"body": "…"}` | 201 **새** Draft (`origin: "user_edit"`, `supersedes_draft_id`). 옛 것은 `superseded`. 빈칸(`missing_info`)은 그대로 남음 | 422 `banned_words`(`words`), 422 `invalid_body`, 409 `not_editable`, `stale`, `busy` |
| `POST /api/drafts/{id}/info` `{"items": [{"label": "카드 승인번호", "value": "12345678"}]}` | 201 **새** Draft. 채운 빈칸은 `missing_info`에서 빠지고 `provided_info`에 들어감. 옛 것은 `superseded` | 422 `invalid_info`(`errors: [{label, reason}]`, 하나라도 틀리면 아무것도 안 바뀜), 409 `not_editable`, `stale`, `busy` |

실패 본문: `{ "error": "<코드>", "draft": {…지금 상태}, "new_case_id": …, "new_draft_id": … }`

- **`stale`**: 승인 직전에 다시 확인해 보니 공지·계약·결제·이용 기록이 바뀌어 무효. `new_case_id`(정정 사건)나 `new_draft_id`(고친 요청서)를 다시 불러옵니다. 둘 다 `null`이면(예: 결제·이용 기록만 바뀜) 사건 목록을 새로 고치고 안내만 보여 줍니다
- **`busy`**: 같은 이용권의 새 공지를 처리하는 중. 그 사건의 SSE가 `case.done`이 되거나 `retry_after_s`(2초) 뒤 다시 시도합니다. 처리 결과에 따라 이 요청서가 `stale`이 될 수 있습니다
- **`incomplete`**: 근거 인용이 없거나, 승인 직전 원문 대조를 통과하지 못했거나(`citation_issues`), 승인을 막는 빈칸(`missing_info`)이 남았거나, 채운 값이 다시 검사에서 틀림(`info_issues`). `missing_info`를 화면에 보여 줍니다
- **빈칸 세 가지** (나누기는 서버 `app/approval/info.py`, AI가 아님):
  - `missing_info` 필수 정보: 승인을 막음. 입력칸을 보여 주고 `POST /info`로 채움 (본문 수정으로는 안 풀림)
  - `missing_info` 중 근거 부족("근거 조항 …"): 승인을 막음. 입력으로 못 채움, 입력칸 없이 안내만
  - `optional_info` 선택: 승인을 막지 않음. "없어도 보낼 수 있어요"로 표시만
  - `provided_info` 채운 값 `[{label, value}]`: 요청서와 함께 보여 줌. 승인 때 다시 검사
- 401(세션 없음·만료), 404(없는 ID 또는 다른 세션), 입력 모양 오류 422는 위 `{error, draft}` 모양이 아니라 FastAPI 기본 `{"detail": ...}` 모양입니다
- 버튼은 누른 직후 비활성화해 주세요 (서버도 중복을 막지만 화면이 깔끔해집니다)
- 본문 검사는 `backend/app/verify/wording.py` (= `frontend/lib/copy.ts`의 금지어). 인용·증빙은 고칠 수 없고 그대로 옮겨집니다

## 경로 규칙 (가짜 파이프라인에도 적용)

- 카드사: 카드 할부이고 남은 할부가 있을 때만. 아니면 `excluded_routes`에 이유
- 센터: 항상
- 보증기관: `prepayment_guarantee`가 `verified`/`stated`면 포함, `not_stated`면 제외 + `checklist`에 "센터에 가입 여부 묻기", `unknown`이면 `checklist`에 "계약서에서 확인"
- 승계 공지면 승계 업체 경로 추가. 이미 해결·신청한 경로는 제외

## 사업자 상태 조회 (국세청 · 가짜 명부)

- 공지 그래프: 종료 공지에 사업자번호(`business.biz_reg_no`)가 있으면 상태를 조회합니다. 종료일이 지났는데 아직 정상 영업이거나, 휴업이거나, 조회 실패·없는 번호면 HOLD(`status_conflict` · `execution_failed` · `impact_unknown`). 종료일 전 정상 영업·폐업 일치는 공지 판단 그대로 요청서를 만듭니다. 사업자번호가 없으면 기존 흐름 그대로입니다
- `POST /api/bizstatus/scan` `{"as_of": "YYYY-MM-DD", "pass_id": "…"}` (둘 다 선택)
  - 공지 없이 조회만으로 **잠수 폐업 → ACTION**(`status_closed_no_notice`, 알림 N20) · **휴업 → HOLD**(`impact_unknown`) · 조회 실패 → HOLD(`execution_failed`) · 정상 영업 → SILENT(사건 없음)
  - 응답 `{"as_of", "checked", "created", "results": [{pass_id, biz_reg_no, status, decision, reason, message, case_id, created}]}`
  - 같은 이용권·같은 조회 결과는 다시 사건을 만들지 않습니다(`created: false`, 같은 `case_id`)

## 선결제 기한 점검

- `POST /api/passes/prepay-deadlines` `{"as_of": "2026-12-22T09:00:00+09:00", "replay_id": null}`
  - ① 카드 할부 다음 청구일: D-3 · D-0 (`prepay_deadline` 이벤트). 기본 D-3·D-0, 이용권 선호가 있으면 그 설정
  - ② 요청서 발송 후 7일 미답변 재확인: 모의 발송함 또는 `POST /api/drafts/{id}/sent`(‘보냈어요’) 뒤 7일 (`prepay_followup` 이벤트). 해결 기록·정정·거절은 제외
  - 응답 `{"as_of", "count", "events": [EventEnvelope…]}`. 같은 키는 다시 만들지 않음
- `GET /api/passes/prepay-deadlines` → `{"seen": [키…]}`
- `POST /api/drafts/{id}/sent` `{"sent_at": "…"}` (선택) → `{"draft_id", "sent_at", "recorded": true}`. 거절·무효 요청서는 409

## 알림 발송 정책 (조용한 시간 · 하루 1번)

- `GET /api/notifications/settings` · `PUT /api/notifications/settings` `{"quiet_hours": {"enabled": true, "start": "21:00", "end": "09:00"}, "daily_notification_limit": 1}`
  - 기본 조용한 시간 21:00~09:00(KST), 일반 알림 하루 1회. `PersonalProfile.quiet_hours` · `Preference.quiet_hours` · `PersonalProfile.daily_notification_limit` 스키마도 있음
- `POST /api/notifications/dispatch` `{"at": "…", "commit": true}` (둘 다 선택)
  - 위험 알림(운영 종료·잠수 폐업, 코드 `N20`)은 조용한 시간과 일일 한도를 건너뛰고 바로 발송(`risk_exempt`)
  - 일반 알림은 조용한 시간이면 다음 09:00으로(`quiet_hours`), 오늘 한도를 채웠으면 다음 날로(`daily_limit`) 미룸. `commit: true`면 오늘 보낸 일반 알림 수를 기록
  - 응답 `{"at", "quiet_hours", "daily_notification_limit", "sent_general_today", "delivered": […], "held": [{…, "defer_until"}]}`

## H9 환불 예정일 경과 확인 (`H9` · S17 · 알림 N28)

"약속한 날이 지났어요. 계좌를 보지 않아요 · 미확인 ≠ 받지 못함 · 앱 안에서 여쭤봐요: 받으셨나요?"

- `PUT /api/cases/{case_id}/refund-plan` `{"expected_refund_on": "2026-12-25", "route": "business"}` (route 선택)
  - 발송·진행 중인(요청서 경로가 있는) 선결제 사건에 환불 예정일을 기록합니다. `GET`으로 조회, 기록 전이면 404
  - 요청서 경로가 없는 사건(SILENT) → 409 `not_refund_case`, 이미 해결된 이용권 → 409 `already_resolved`, 이미 응답한 사건 → 409 `already_answered`
  - 예정일을 바꾸면 지난 확인은 지우고 새 예정일로 다시 점검합니다(새 키)
- `POST /api/passes/refund-checks` `{"as_of": "2026-12-26T09:00:00+09:00", "replay_id": null}` (둘 다 선택)
  - `as_of`(KST 날짜)가 예정일을 **지났는데**(예정일 당일은 아님) 입금 확인 기록(`ResolutionKind.REFUND_RECEIVED`)이 없으면 `prepay_refund_check` 이벤트(EventEnvelope) 1건을 만듭니다. 같은 이용권·사건·예정일·계약 버전 키는 다시 만들지 않음
  - 응답 `{"as_of", "count", "events": [EventEnvelope…]}` · `GET /api/passes/refund-checks` → `{"seen": [키…]}`
  - 알림함(`GET /api/notifications`)에 코드 `N28` "환불 예정일이 지났어요" (`kind: "confirm"`, `target.type: "refund"`)로 보입니다. 응답하면 알림함에서 빠집니다
- `POST /api/cases/{case_id}/refund-check` `{"response": "received" | "not_received", "at": "…"(선택)}`
  - 예정일 경과 확인 전이면 409 `not_due`, 예정일 기록이 없으면 409 `no_refund_plan`
  - `received`(받았어요) → 이용권에 `refund_received` 해결 기록(`settles_all: true`) · `status: "received"` → **해결 완료, 이후 SILENT** (이후 공지는 `already_resolved`, 확인 요청·알림 없음). 두 번 눌러도 같은 결과
  - `not_received`(아직 못 받았어요) → `status: "not_received"` + `next_steps`(A12: 가게에 다시 요청 → 카드사 할부 항변 → 1372 소비자상담센터). 나중에 실제로 받으면 `received`로 바꿀 수 있음
  - 응답 `{"case_id", "pass_id", "expected_refund_on", "response", "status": "resolved"|"follow_up", "silent_after", "next_steps", "responded_at"}`

## 거절한 추천 7일 쿨다운 (`S.memory`)

"거절한 추천 · 같은 조건이면 다시 권하지 않기 · 7일"

- 요청서 거절 `POST /api/drafts/{draft_id}/reject` `{"at": "…"(선택)}` → 거절한 사건의 **공지 종류**(`closure` · `transfer` · `suspension`)를 조건으로 쿨다운을 기록합니다(`source: "draft_reject"`). `at`을 비우면 지금
- 추천 거절 `POST /api/passes/{pass_id}/declines` `{"condition": "closure" | "transfer" | "suspension" | "*", "route": "business"(선택), "at": "…"(선택)}` · `GET /api/passes/{pass_id}/declines`
  - 응답 `RecommendationDecline` `{"pass_id", "condition", "route", "source", "declined_at", "declined_until"}`. `declined_until = declined_at + 7일`
  - `condition: "*"`는 모든 조건을 막음. 같은 이용권의 다른 조건(새로운 위험)은 막지 않음
- 쿨다운 중 같은 이용권·같은 조건의 공지가 오면 요청서·알림을 만들지 않고 SILENT(`recommend_declined`, "거절한 추천이라 같은 조건은 OO까지 다시 권하지 않아요"). `declined_until`이 지나면 다시 `ACTION`으로 요청서를 만듭니다
- 판단 기준 시각은 `app.state.status_as_of`(시험·재생용 날짜)가 있으면 그 날 끝, 없으면 지금(KST)

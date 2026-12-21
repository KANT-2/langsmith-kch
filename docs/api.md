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

## Wave 1 — 계정·이용권 등록·Personal (기반)

### 계정·로그인 (06)

| 요청 | 성공 | 설명 |
|---|---|---|
| `GET /api/auth/google/login` | 302 | OAuth 동의 화면(Google 키가 없으면 로컬 stub)으로 보낸다. `state`는 HttpOnly `kch_oauth_state` 쿠키(10분) |
| `GET /api/auth/google/callback` | 302 + `kch_session` 쿠키 | `state` 확인 → 코드 교환 → 계정 연결. 게스트 데이터를 계정 기준 세션으로 승계하고 `/api/me`(또는 `AUTH_SUCCESS_REDIRECT`)로 보낸다. `state` 불일치 400 `invalid_state`, provider 오류 502 `oauth_failed` |
| `POST /api/auth/logout` | 200 `{"logged_out": true}` | 쿠키를 끊는다. 로그인 사용자의 데이터는 계정에 남아 다음 로그인에서 이어진다. 게스트 세션은 삭제 |
| `GET /api/me` | 200 | `{"authenticated", "user": {user_id,email,name,provider,created_at}|null, "user_id", "email", "name"}`. 게스트도 세션 쿠키가 있으면 200(authenticated=false), 쿠키가 없으면 401 |

- 미로그인 게스트 쿠키(`kch_session`) 흐름은 기존과 100% 같다
- `users`·`oauth_accounts`·`sessions.user_id`는 `DATABASE_URL`이 있으면 Postgres에 남는다. 같은 OAuth 신원은 같은 `user_id`·같은 기준 세션으로 이어진다
- 다른 사용자의 세션으로 로그인해도 데이터를 섞지 않는다(새 세션 배정)

### 이용권 등록·수정·사용량 (05)

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/passes` | 201 `Pass` | 409 `pass_exists`, 422(입력 검증) |
| `GET /api/passes/{pass_id}` | 200 `Pass` | 404 `not_found` |
| `PATCH /api/passes/{pass_id}` `{"expected_version": 1, "contract": {…}, "payment": {…}, "business": {…}, "usage": {…}}` | 200 `Pass` (`contract.version` +1) | 409 `stale`(`current_version`, `latest`), 422 `invalid_pass`, 404 |
| `POST /api/passes/{pass_id}/usage` `{"delta": 1}` · `{"sessions": 1}` · `{"used_sessions": 9}` (빈 본문 = 1회) | 200 `Pass` | 422 `invalid_usage`(0 미만·총 횟수 초과·모르는 사용 횟수에 증가 기록), 409 `stale`(`expected_version`을 보냈을 때) |

- `POST /api/passes` 본문은 중첩(`member`·`business`·`contract`·`payment`·`usage`) 또는 납작한 폼 필드(`business_name`, `product_name`, `total_sessions`, `payment_method` …)를 받는다. `pass_id`·`member`·`usage`를 비우면 서버가 만든다(사용 횟수 기본 0)
- `PATCH`는 보낸 키만 깊게 합친다. `expected_version`은 필수이며 지금 `contract.version`과 다르면 409 `stale`(데이터는 바뀌지 않음). 성공하면 `contract.version`이 +1
- 사용량 기록은 `contract.version`을 올리지 않는다(PR #49 선결제 기한 중복 키 `c{contract.version}` 보호)

#### 문서 인식 intake

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/passes/intake/uploads` (multipart `file`) | 201 `{intake_id, status:"draft", filename, content_type, size_bytes, parser, draft, extracted, missing_fields, warnings, text_preview, created_at}` | 400 `empty_file`, 413 `file_too_large`, 415 `unsupported_file_type` |
| `POST /api/passes/intake/{intake_id}/confirm` (본문 선택) | 201 `Pass` (이미 확정한 초안은 200 같은 `Pass`) | 404, 422 `missing_fields`(`errors`) |

- 업로드: JPG/JPEG/PNG/WEBP/PDF, 기본 10MB(`MAX_UPLOAD_BYTES`). 확장자·MIME·크기를 모두 검증하고 원본 파일은 저장하지 않는다
- `passes/ocr.py`의 `DocumentParser`를 갈아 끼울 수 있다. `OPENAI_API_KEY`가 있으면 Vision 모델(`OPENAI_VISION_MODEL`), 없으면 규칙 기반 stub(`parser:"rule"`)이 업체명·상품명·횟수·금액·날짜·결제방식·할부·사용 횟수를 뽑는다. 모르는 값은 비워 두고 `missing_fields`에 표시
- confirm 본문으로 추출 초안을 고쳐 보낼 수 있다: `{"contract": {"price": 1200000}, "payment": {…}, "draft": {…}}`

### Personal 프로필·기억·선호 (02a)

- `GET /api/personal/profile` → `PersonalProfile` 모양(`owner_id`, `profile_version`, `display_name`, `default_tone`, `quiet_hours`, `daily_notification_limit`, `preferences`, `updated_at`). 아직 저장 전이면 `profile_version: 0`과 기본값(조용한 시간 21:00~09:00, 일일 한도 1)
- `PATCH /api/personal/profile` `{"display_name"|"name", "default_tone", "quiet_hours": {"enabled", "start", "end"}, "daily_notification_limit", "expected_version"}` → 200. `expected_version`이 다르면 409 `stale`(`current_version`, `latest`), 이름 422 `invalid_name`, 조용한 시간 422 `invalid_quiet_hours`, 한도 422 `invalid_daily_limit`
- 이름은 기존 `/api/profile`의 `display_name`과 같은 값으로 맞춰진다. 조용한 시간은 자정을 넘는 구간(예: 21:00~09:00)을 지원하고 `start == end`는 422
- `GET /api/memories?scope=&pass_id=&confirmed=&usable=&tier=&kind=` → 목록. 각 항목에 `active_for_judgment`(확인 완료 여부)가 붙는다
- `POST /api/memories` `{"scope": "global"|"pass", "pass_id"(scope=pass), "tier"?("M1"|"M2"), "kind", "content", "confirmed"? / "confirmed_at"?}` → 201 `Memory`. `confirmed_at`이 없으면 목록에는 보이지만 판단(`active_memories`)에는 넘기지 않는다. scope=pass는 그 이용권이 있어야 한다(없으면 404)
- `PATCH /api/memories/{id}` 부분 수정. `{"confirmed": true}`면 지금 시각으로 `confirmed_at`을 남기고, `{"confirmed": false}`/`{"confirmed_at": null}`이면 미확인으로 되돌린다
- `DELETE /api/memories/{id}` → 204. 지우는 즉시 목록·판단 경로에서 빠진다
- `GET /api/passes/{pass_id}/preference` → 저장된 `Preference` 모양. 없으면 `version: 0` 기본값
- `PUT /api/passes/{pass_id}/preference` `{"reminder_enabled", "reminder_days": 0|3, "quiet_hours", "tone", "goal", "expected_version"?}` (또는 `{"reminder": "d3"|"d0"|"off"}` 단축값) → 200 `Preference`
  - 저장 위치는 `docs`의 `kind="pass_pref"`, `doc_id=pass_id` (PR #49 선결제 기한 점검이 읽는 경로). `PersonalProfile.preferences`도 함께 맞춘다
  - `reminder_enabled: true`에는 `reminder_days`(0|3)가 필요하고, 껐을 때는 넣지 않는다(422 `invalid_preference`). `expected_version` 불일치 409 `stale`

### 스키마
- `cd backend && uv run python -m app.schemas.export`로 `docs/schemas/`를 갱신한다 (`PersonalProfile`에 `QuietHours`·`display_name` 추가, `Memory`·`PassCreate`·`PassPatch`·`UsageRecordIn` 추가)

## Wave 2 — 능동 실행 스케줄러 · Deep Agents (02b · 03)

### 내부 tick (스케줄러)

`POST /api/internal/tick` — Render Cron Job·외부 워커가 호출한다. 모든 활성 세션(사용자)에 대해
① 차용 기한 점검(`check_deadlines`) ② 이용권 만료(`PASS_EXPIRY`)·공지(`NOTICE`) 능동 스캔 →
EventEnvelope를 `docs(kind="events")`에 영속 저장 ③ EventKind → Case/Notification 라우터
(`app/notifications/store.py`, `docs(kind="notification")`)를 차례로 돌린다.

| 항목 | 내용 |
|---|---|
| 헤더 | `X-Internal-Tick-Token`(또는 `INTERNAL_TICK_TOKEN`). 서버 `INTERNAL_TICK_TOKEN`이 비어 있으면 헤더 없이 허용, 설정돼 있고 다르면 401 |
| 본문(선택) | `{"as_of": "2026-12-21T09:00:00+09:00", "replay_id": null, "session_ids": null}` (`as_of`는 시간대 포함, 비우면 지금 KST) |
| 성공 응답 | 200 `{"executed": true, "as_of", "replay_id", "sessions", "deadlines_new", "pass_expiry_events", "notice_events", "refund_check_events", "prepay_followup_events", "intake_nudges_new", "events_new", "notifications_new", "details": [{session_id, ...}]}` (Wave 3에서 환불 확인·7일 재확인·등록 초안·주간 브리핑 단계 추가) |
| 중복 실행 방지 | 이미 도는 tick이 있으면 `{"executed": false, "reason": "busy"}`, Postgres advisory lock을 다른 인스턴스가 쥐고 있으면 `{"executed": false, "reason": "locked_elsewhere"}` (200) |
| 멱등성 | 같은 `as_of`를 두 번 돌려도 중복 이벤트·알림 0건. `replay_id`를 주면 재생 이벤트는 실제 점검과 키가 분리된다 |

- 이벤트는 `EventEnvelope` 모양 그대로 `docs(kind="events", doc_id=event_id)`에 남는다.
  새 `EventKind.PASS_EXPIRY`(이용권 유효기간 도래, `AgreementKind.PASS`) 추가 → `docs/schemas/EventEnvelope.schema.json` 갱신
- `PASS_EXPIRY` 알림: 카탈로그 코드 `N09`(D-n, 제목 "우리 사이에 유효기간이 있대." · 본문 "{업체} 이용 기한까지 N일 남았어요.") / 기한 당일 `N10`("오늘이 마지막 날이에요" · "{업체} 이용 기한이 오늘까지예요."). `target: {"type": "pass", "pass_id"}`. 발송 시점은 pass_pref가 확인돼 있으면 그 설정(`reminder_days`·0), 없으면 D-7·D-3·D-0

### 알림함 연동

- `GET /api/notifications`는 기존 사건·차용 파생 항목과 스케줄러·라우터가 저장한 알림(`docs(kind="notification")`)을 합쳐 돌려준다. 같은 `notification_id`(`ntf-{case_id}`)는 파생 항목을 우선해 이중 표시가 없다
- `POST /api/notifications/{notification_id}/read`는 저장된 알림에도 같은 `notif_read` 문서로 읽음을 남긴다

### Deep Agents 메인 · Personal 통합

- `app/agents/main_agent.py`: `create_deep_agent` 메인 + 하위 3역할(`contract_checker` 계약·결제 확인, `rules_researcher` 규정·근거 조사, `request_writer` 요청서 미리보기·증빙). 모든 모델·도구 호출은 `personal_budget` 미들웨어(`ExecutionBudget`)로 상한을 걸고, 도구 허용목록 밖이거나 외부 발송·결제·쓰기 도구(`is_forbidden_tool`)는 도구 목록에서 빼고 호출도 거부한다. 실패·예산 초과는 `HOLD(execution_failed)`로 닫는다
- `app/agents/tools.py`: 읽기 전용 도구 `get_contract`, `get_payments`, `get_usage`, `get_preference`, `get_memories`, `get_profile`, `search_rules`, `read_source`, `draft_request`, `build_evidence_list`. 서버가 확인해 결속한 세션·이용권 값만 읽고, 기억은 확인된 것(`confirmed_at != None`, `active_memories`)만 돌려준다
- Personal 통합(`graph/personal_step.py`, `graph/notice_graph.py`, `loans/service.py`): Wave 1 `PersonalProfile`·확인된 `pass_pref`/차용 선호·확인된 기억만 구조화된 사실로 판단 노드에 전달한다(미확인 기억·미확인 선호 goal은 제외). 모델 키가 없으면 결정형 정책(`personal_policy.py`/`personal_notice.py`)으로 폴백하고, 실행 실패·예산 초과는 `HOLD(execution_failed)`로 승격하며 판단 이유를 기록(`[차용 판단 이유]`, Personal note)에 남긴다
- `OPENAI_API_KEY`·`LANGSMITH_API_KEY`가 있으면 `trace_config` 메타데이터(run_name·tags·pass_id·agreement_id·profile_version·preference_version·memory_count·model)가 붙는다

## Wave 3 — 알림 50종·유예 큐·주간 브리핑·Web Push (09) · S17 환불 후속 완성 (10)

### 알림 50종 카탈로그 (`app/notifications/catalog.py`)

PM `떼돈_v1.5_PM반영.html`의 PUSH 표 N01–N50을 그대로 옮겼다. 각 항목은 코드·영역(선결제/차용)·상황·시점·우선순위 P0–P4·채널(인앱/인앱 우선/푸시/조건부/선택적)·제목/본문 템플릿·조건부 규칙·최소 간격(일)·분류(`risk`/`general`)를 갖는다. `risk`는 운영 종료(N20)·환불 신청 기한(N19)·환불 예정일 확인(N28)으로 조용한 시간·일일 한도 예외다.

- 기존 코드 매핑: `HOLD → N24`, `PASS_EXPIRY → N09`(D-n) / `N10`(D0). N20·N28·N36·N37은 같은 코드
- **지금 데이터로 발행하는 코드(16종)**: N01·N02·N03·N09·N10·N20·N23·N24·N25·N26·N27·N28·N29·N30·N36·N37
  - N01/N02: `POST /api/passes`·문서 인식 confirm 직후 (빠진 정보가 있으면 N02)
  - N03: 24시간 넘게 남은 문서 인식 초안 (스케줄러 tick)
  - N09/N10: 이용권 유효기간 (스케줄러 tick의 PASS_EXPIRY 이벤트 → 카탈로그 코드)
  - N20: 운영 종료 공지 ACTION · N23: 정정 공지 사건 · N24: 확인 필요(HOLD) · N25: 요청서 초안 준비(다른 ACTION·다시 요청서) · N26: 정정으로 초안 무효화
  - N27: `PREPAY_FOLLOWUP`(요청서 발송 7일 미답변)
  - N28: H9 환불 예정일 경과 · N29: 일부 환불 · N30: 환불·이용 완료
  - N36/N37: 차용 상환 D-3/D0
- `GET /api/notifications` 항목 모양(`notification_id`, `code`, `kind`, `title`, `body`, `target`, `created_at`, `read`)과 `{items, unread}` 계약은 그대로다. `?at=<ISO8601>`을 주면 그 시각 기준으로 `user_snooze` 중인 항목을 숨긴다
- 정정·대체된 사건의 옛 N20·N28은 자동으로 빠진다. H9 '받았어요'(전체 해결)나 해결 기록이 생기면 그 이용권의 옛 공지·기한 알림(N20·N09·N10)도 알림함에서 빠진다

### 유예/스누즈 영속 큐 · 알림 설정 · dispatch

| 요청 | 성공 | 설명 |
|---|---|---|
| `POST /api/notifications/{id}/snooze` `{"reason": "user_snooze"\|"quiet_hours"\|"daily_limit", "days"?: 1–30, "until"?: ISO8601, "at"?: ISO8601}` | 200 `{notification_id, reason, defer_until, code, title, queued, duplicate}` | `user_snooze` 기본 7일(7일 안 재요청은 더 짧게 당기지 않음·중복 한 줄), `quiet_hours`는 조용한 시간 끝(아침) 또는 다음 조용한 시간 시작, `daily_limit`은 다음 브리핑(아침). 끝난 시각보다 이른 `until`은 422 `invalid_until` |
| `DELETE /api/notifications/{id}/snooze` | 200 `{notification_id, cleared}` | 유예 취소 |
| `GET /api/notifications/queue?at=` | 200 `{at, items, active, due}` | 영속 큐(docs kind `notif_defer`) 조회 |
| `GET /api/notifications/settings` | 200 `{quiet_hours, daily_notification_limit, effective, profile_version}` | 기존 설정 문서 + 실제 적용값 요약 |
| `PUT /api/notifications/settings` | 200 | 기존 알림 설정 문서 저장. Wave 1 `PersonalProfile`·`pass_pref`가 있으면 그쪽이 우선 |
| `POST /api/notifications/dispatch` `{"at"?: ISO8601, "commit"?: true, "push"?: true}` | 200 `{at, quiet_hours, daily_notification_limit, overrides, sent_general_today, delivered[], held[], queue[], push[]}` | 아래 규칙으로 발송 판단 |

dispatch 규칙 (`app/notifications/policy.py`):
- 설정 우선순위: `pass_pref.quiet_hours`(그 이용권 알림) → `PersonalProfile.quiet_hours`·`daily_notification_limit` → 기존 `notif_settings` → 기본값(21–09, 하루 1회)
- `risk` 알림은 조용한 시간·일일 한도를 건너뛰고 바로(`reason: risk_exempt`)
- 일반 알림은 조용한 시간이면 `quiet_hours`(아침 9시로), 하루 한도를 채웠으면 `daily_limit`(다음 아침)로 미루고 `notif_defer` 큐에 남긴다
- 같은 알림을 같은 날 또 보내지 않고(`already_sent`), 같은 코드·같은 대상은 카탈로그 `min_interval_days`(예: N09 7일) 안에 다시 보내지 않는다(`min_interval`, `defer_until`=마지막 발송+간격). 발송 기록은 docs kind `notif_delivery`
- `commit=true`면 발송 기록·큐 저장, false면 계획만 돌려준다
- 보낸 알림 중 카탈로그 채널이 인앱 전용이 아니면 Web Push를 시도한다. 키 미설정·구독 없음·발송 실패는 `push[].fallback: "in_app"`으로 표시하고 알림함 항목은 그대로 둔다

### 주간 브리핑 (`GET /api/briefings/weekly?as_of=`)

`as_of`가 속한 주(월요일~일요일, KST) 요약을 돌려준다. 응답: `{week_start, week_end, as_of, generated_at, summary, counts{deadlines,refunds_in_progress,refunds_waiting,refunds_received,refunds_partial,refunds_not_received,refunds_later,resolved,notifications_delivered}, deadlines[](pass_expiry·installment·refund_expected·loan_due), refunds{counts, items[]}, resolved{count, items[]}, notifications{delivered, risk, general}}`.
- 스케줄러 tick은 같은 주 브리핑을 docs kind `weekly_briefing`(doc_id=월요일 날짜)에 주당 한 번 저장한다(`weekly_briefing_saved`)

### Web Push (`app/api/push.py` · `app/notifications/push.py`)

| 요청 | 성공 | 설명 |
|---|---|---|
| `GET /api/push/vapid-public-key` | 200 `{public_key, configured, subject}` | 키가 없으면 `configured:false` |
| `POST /api/push/subscriptions` (브라우저 `PushSubscription.toJSON()`: `{endpoint, keys:{p256dh, auth}, expiration_time?, user_agent?}`) | 201 새 구독 / 200 같은 endpoint 갱신 | `subscription_id`는 endpoint 해시(`sub-…`). endpoint는 https만, 422 검증 |
| `GET /api/push/subscriptions` | 200 `{items: [{subscription_id, endpoint, created_at, updated_at}]}` | 내 세션 구독 목록 |
| `DELETE /api/push/subscriptions/{subscription_id}` | 200 `{subscription_id, deleted: true}` | 없으면 404 |

- env: `VAPID_PUBLIC_KEY`(Application Server Key base64url) · `VAPID_PRIVATE_KEY`(PEM) · `VAPID_SUBJECT`(mailto:…). `uv run vapid --gen` / `uv run vapid --applicationServerKey`로 만든다
- 발송은 pluggable transport(`PyWebPushTransport`는 `pywebpush` 사용). 404/410 구독은 지우고, 그 밖의 실패·키 미설정은 인앱 폴백. 발송 로그는 docs kind `push_log`

### S17 환불 후속 완성 (`app/api/refunds.py` · `app/schemas/refund.py`)

| 요청 | 성공 | 실패 / 규칙 |
|---|---|---|
| `PUT /api/cases/{case_id}/refund-plan` `{"expected_refund_on": "YYYY-MM-DD", "route"?: Route}` | 200 `RefundCheck` | 경로가 없는 사건 409 `not_refund_case`, 해결된 이용권·`received` 사건 409 `already_resolved`, 정정·대체 사건 409 `superseded`, 사건 경로가 아닌 `route` 422 `invalid_route`. `not_received`·`partial`·`later` 뒤에는 새 예정일 재등록 허용(이전 응답은 `history`에 보존) |
| `GET /api/cases/{case_id}/refund-plan` | 200 `RefundCheck` | 기록 전 404 |
| `POST /api/passes/refund-checks` `{"as_of"?: ISO8601, "replay_id"?: str}` | 200 `{as_of, count, events[], checks[{case_id, round, event_id}]}` | 예정일이 지나고 입금 확인이 없는 건(WAITING, 또는 `later` 유예 종료)에 `prepay_refund_check` 이벤트 생성. 정정·대체된 사건은 자동 제외하고 대기 중 확인을 새 사건으로 옮기거나 `superseded`로 접는다. 같은 키는 한 번만 |
| `GET /api/passes/refund-checks` | 200 `{seen[], checks[]}` | 점검 키와 확인 문서 목록 |
| `POST /api/cases/{case_id}/refund-check` `{"response": "received"\|"partial"\|"not_received"\|"later", "received_amount"?: int, "at"?: ISO8601}` | 200 `{case_id, pass_id, expected_refund_on, route, response, status, settles_all, silent_after, next_steps[], next_steps_detail[], installment_dispute, expected_refund_amount, received_amount, remaining_amount, snooze_until, responded_at, notifications[], catalog_codes[]}` | 아래 4분기 |
| `POST /api/cases/{case_id}/re-request` | 201 새 `Draft` (`pending_approval`, `supersedes_draft_id`=보낸 초안) | 보낸 요청서가 없으면 409 `no_sent_draft`, 이미 다시 준비한 초안이 있으면 409 `pending_draft`(`draft_id`), 해결·대체 409 |

H9 4분기:
- **`received`** (네, 다 받았어요): `REFUND_RECEIVED`·`settles_all=true` 해결 기록, `status: "resolved"`·`silent_after: true`, `N30` 알림. 같은 이용권의 옛 N20·N28은 알림함에서 빠지고 이후 공지는 SILENT(`already_resolved`). 다시 눌러도 같은 결과
- **`partial`** (일부만 받았어요, `received_amount` 필수): `settles_all=false`, `remaining_amount`=계약 기준 금액−받은 금액, `N29` 알림. 이용권은 해결되지 않고 N20은 남는다. 남은 금액에 새 예정일을 등록해 계속 챙길 수 있고, 이후 다 받으면 `received_amount`는 누적 합계·N30
- **`not_received`** (아직 못 받았어요): `status: "follow_up"`, A12 후속 조치 `next_steps`(문자열 3단계) + `next_steps_detail`(구조화: `re_request` A12 · `card_installment` A13 · `consumer_agency` A12) + `installment_dispute`(남은 할부 회차·금액·다음 청구일) 저장. 새 예정일 재등록 허용. 같은 응답을 다시 보내면 `responded_at`을 덮어쓰지 않는다
- **`later`** (잘 모르겠어요 · 나중에): `status: "snoozed"`, `snooze_until`=응답일+3일. N28은 숨고 그날(당일 포함) tick이 새 라운드 키(`…|r1`)로 다시 묻는다
- 계약 기준 금액보다 큰 `partial` 금액은 422 `invalid_amount`
- 정정·대체된 사건의 옛 N28·N20은 알림함에서 즉시 빠진다. 정정 사건에 환불 경로가 있으면 확인 문서를 새 사건으로 옮기고, 없으면 `superseded`로 접는다
- `PREPAY_FOLLOWUP`: 모의 발송함에 저장된 요청서의 발송일(KST)+7일이 지나도록 답이 없으면(해결 기록·H9 응답·정정·해결 이용권 제외) tick이 이벤트를 만들고 알림함에 `N27`(\"가게 답변이 아직 없어요\")으로 보인다
- `POST /api/cases/{case_id}/re-request`: 보낸 요청서(모의 발송함) 본문의 날짜(ISO·점·슬래시·한글 날짜)만 오늘(KST)로 바꿔 새 초안을 만든다. 본문에 날짜가 없으면 `요청일: YYYY-MM-DD`를 덧붙인다. N25 알림을 남기고 원래 보낸 초안은 모의 발송 기록으로 남는다

### 스키마
- `cd backend && uv run python -m app.schemas.export` 실행 (`RefundCheck`·`RefundFollowUp`·`RefundResponseRecord`·`PushSubscription` 추가, `EventEnvelope`에 `prepay_followup`·`prepay_refund_check` 이벤트 종류 추가). 프론트·API 클라이언트용 `docs/schemas/` 갱신

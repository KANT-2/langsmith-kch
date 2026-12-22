# 배포 (12/17 공개 최소 배포)

| 무엇 | 어디 | 상태 |
|---|---|---|
| 백엔드 API | Render 웹 서비스 `1c-2g` (1 CPU · 2GB, 월 $25, Docker, 싱가포르) · `render.yaml` | 이 문서 |
| 프론트 | Vercel (`frontend/`) | #22 머지 후 |
| DB | `DATABASE_URL`이 있으면 Postgres, 없으면 메모리 | Render 대시보드에서 `DATABASE_URL`을 넣는다. 표·인덱스는 시작 시 자동 생성(`init_db`) |
| 계정 | 게스트 쿠키 + Google OAuth(로컬은 stub) | Wave 1. 키가 없으면 stub 로그인으로 흐름 확인 가능 |

## 백엔드 올리기 (처음 한 번, 테크 리드)

1. render.com 가입 → GitHub 연동 (KANT-2/langsmith-kch 읽기 권한)
2. **New → Blueprint** → 이 레포 선택 → `render.yaml`을 읽어 `yaksokssi-api`를 만든다
3. 키 입력 화면이 나오면 **비워 둔다** (키 없이 규칙 분류로 S01 전체가 돈다). 키는 나중에 Environment 탭에서
4. 배포가 끝나면 주소(`https://yaksokssi-api-xxxx.onrender.com`)를 확인하고 점검 스크립트를 돌린다

```bash
cd backend && uv run python scripts/smoke.py https://<배포 주소>
```

`모두 통과`가 나오면 공유. main에 머지돼도 자동으로 재배포되지 않아요(`autoDeploy: false`). 최종 검증 뒤 Render 대시보드에서 직접 배포하고, Blueprint를 연결할 때 대시보드의 Auto-Deploy도 꺼져 있는지 확인해요.

## 무엇이 되고 무엇이 안 되나

| 동작 | 지금 | 비고 |
|---|---|---|
| 게스트 세션 격리 (쿠키, 401) | ✅ | 세션마다 따로, 다른 세션의 사건·발송함 안 보임 |
| S01 폐업 공지 → ACTION · 요청서 | ✅ 규칙 | 실제 AI 분류는 #25 머지 + OPENAI_API_KEY 후 |
| 요청서 수정·거절 | ✅ | 수정은 새 버전, 옛 버전 승인 차단 |
| 승인 → 모의 발송함 | ✅ 근거가 원문 대조를 통과한 요청서만 | 근거 없는 경로(예: 보증기관)의 요청서는 409 incomplete. `ALLOW_INCOMPLETE_APPROVAL`은 배포 금지. 이미지 빌드 컨텍스트는 레포 루트(`data/sources` 포함) |
| 실행 방식 표시 | `/health`의 `openai_configured` | false = 규칙 실행. 사건 처리 기록에 "규칙 (AI 키 없음)"은 #25 머지 후 |
| LangSmith Run ID | ❌ | 키 넣고 `LANGSMITH_TRACING=true` |

## 알아 둘 것
- **플랜은 `1c-2g`(2GB).** 무료·`starter`는 512MB라 첫 공지 때 근거 검색 색인(Kiwi 형태소 분석기 포함, 약 620MiB)을 만들다 메모리 부족으로 재시작된다. 유료 플랜은 잠들지 않지만, 저장소가 메모리면 재배포·재시작 때 세션·사건이 사라진다. 첫 공지는 색인을 만드느라 몇 초 더 걸리니 데모 전에 한 번 돌려 둔다
- 플랜 변경은 Render 대시보드에 결제 수단이 있어야 적용된다. Blueprint 동기화(머지 후) 때 `plan` 값이 반영된다
- 예제 이용권은 `data/fixtures`(#35 가상 사용자 A·B·C·D). 이미지의 `/app/data/fixtures`에 들어가고 `FIXTURES_DIR`이 그 경로를 가리킨다
- **IP 제한 임시값**: Render 앞단 프록시 IP를 모두 공유해 보이므로 `SESSION_CREATE_LIMIT=60`. 로그에서 프록시 주소 대역을 확인하면 `TRUSTED_PROXY_HOPS`·`TRUSTED_PROXY_CIDRS`를 넣고 10으로 되돌린다
- 프론트(Vercel)는 `/api`를 Render로 **rewrites**해서 같은 사이트로 부르는 쪽이 쿠키에 안전 (`SESSION_COOKIE_SAMESITE=lax` 유지). 이때 Vercel이 프록시 한 칸 더 → IP 설정 다시 확인
- 키는 Render 대시보드에만. 레포·PR·Slack에 쓰지 않는다

## 운영 모드 시작 조건 (12/22 확인)

`render.yaml`은 `PRODUCTION_MODE=true`로 둔다. 이때 서버는 **시작할 때** `Settings.validate_deployment()`로 아래를
모두 확인하고, 하나라도 없으면 시작하지 않는다(`RuntimeError`). "비우면 stub"은 로컬·`PRODUCTION_MODE=false`에서만이다.

| 조건 | 없을 때 오류 |
|---|---|
| `SESSION_COOKIE_SECURE=true` | `SESSION_COOKIE_SECURE required` |
| `AUTH_PROVIDER=google` + `GOOGLE_OAUTH_CLIENT_ID` | `Google OAuth client required for secure deployment` |
| `GOOGLE_OAUTH_CLIENT_SECRET` | `GOOGLE_OAUTH_CLIENT_SECRET required` |
| `CONNECTOR_TOKEN_KEY` 32바이트 이상, OAuth 비밀과 다른 값 | `Independent CONNECTOR_TOKEN_KEY required (32+ bytes)` |
| `APP_BASE_URL` = 공개 https origin(경로·쿼리 없이) | `APP_BASE_URL must be the public HTTPS origin` |
| `CORS_ORIGINS` = 정확한 origin만(`*`·와일드카드 금지) | `CORS_ORIGINS must list exact origins` |
| `ALLOW_INCOMPLETE_APPROVAL=false` | `ALLOW_INCOMPLETE_APPROVAL must be false in production` |

- 12/22 #92(`80b0f38`)에서 직접 확인: OpenAI 키만 넣으면 시작 실패, Google OAuth 없이 토큰 키·주소만 넣어도 실패,
  토큰 키가 없어도 실패, 위 조건을 모두 넣으면 시작한다
- 즉 **실제 배포 전에 Google OAuth 클라이언트와 `CONNECTOR_TOKEN_KEY`가 먼저 준비돼야 한다.** 준비 전에 키 없이
  화면만 보여 줄 거라면 `PRODUCTION_MODE`를 끄는 것은 보안 완화라서 PM 결정이 필요하다
- `render.yaml`에 아직 없는 키(대시보드에서 직접 넣는다, 값은 레포에 쓰지 않는다):
  `NTS_SERVICE_KEY`(국세청 사업자 상태, 없으면 가짜 명부), `LAW_API_OC`(법령 조회, 없으면 `/api/law/*` 미설정 응답).
  Blueprint 변경은 운영 승인 전 보류라(나경 12/22) 파일에는 넣지 않았다. 예외로 자동 배포만 승인을 받아 껐다

## Wave 1 배포 환경변수 (계정·이용권 등록·Personal)

| env | 필수? | 설명 |
|---|---|---|
| `DATABASE_URL` | 운영 필수 | Postgres 연결 문자열. 비우면 예전처럼 메모리 세션(재시작 시 사라짐). `users`·`oauth_accounts`·`sessions.user_id`까지 시작 시 자동 생성된다 |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | 운영 필수 (없으면 운영 모드 시작 실패) | Google Cloud Console의 OAuth 2.0 웹 클라이언트. 승인된 redirect URI: `${APP_BASE_URL}/api/auth/google/callback` |
| `APP_BASE_URL` | 운영 필수 (https origin이 아니면 운영 모드 시작 실패) | 공개 API 주소(끝 `/` 없이). OAuth callback·로그인 뒤 이동 주소를 만든다. 로컬에서 비우면 요청의 base URL을 쓴다 |
| `AUTH_SUCCESS_REDIRECT` | 선택 | 로그인 뒤 보낼 화면 주소. 비우면 `/api/me`(JSON)로 보낸다. 프론트가 있으면 `https://<front>/`로 설정 |
| `AUTH_PROVIDER` | 운영 필수(`google`) | `auto`(기본: Google 키가 모두 있으면 Google, 없으면 stub) · `google` · `stub`. 운영 모드는 `google`이어야 시작한다(render.yaml 값) |
| `MAX_UPLOAD_BYTES` | 선택 | 이용권 문서 업로드 최대 크기(기본 10MB). 확장자는 JPG/PNG/WEBP/PDF만 받는다 |
| `OPENAI_VISION_MODEL` | 선택 | 문서 인식 Vision 모델(기본 `gpt-6-luna`, 이미지 입력 지원 여부 미확인). `OPENAI_API_KEY`가 없으면 규칙 기반 추출 stub으로 돌아간다 |

- 로그인 데이터 승계: 게스트 쿠키(`kch_session`)로 쓰던 사본·기억·프로필은 로그인할 때 계정의 기준 세션으로 합쳐진다. 로그아웃은 쿠키만 끊고 계정 데이터는 남긴다(다음 로그인에서 이어 쓰기). 미로그인 게스트 흐름은 예전과 100% 같다
- 로컬 확인: `GOOGLE_*`를 비우면 `/api/auth/google/login`이 stub 콜백으로 302 → `/api/me`까지 돈다. 실제 Google은 `APP_BASE_URL`과 위 redirect URI를 콘솔에 등록해야 한다
- 업로드 원본 파일은 저장하지 않는다. 추출 초안(`pass_intake`)과 메모리·프로필·선호는 `docs` 테이블(jsonb)에 남는다
- 문서 업로드 엔드포인트는 `python-multipart`가 필요하다(의존성 추가됨). 이미지/PDF 검증은 서버에서 확장자·MIME·크기를 모두 본다

## Wave 2 배포 환경변수 (능동 실행 스케줄러 · Deep Agents)

| env | 필수? | 설명 |
|---|---|---|
| `SCHEDULER_ENABLED` | 선택 | `true`면 웹 프로세스 안에서 asyncio 백그라운드 tick 루프가 돈다 (기본 `false`). Render Cron Job과 **둘 중 하나만** |
| `SCHEDULER_INTERVAL_S` | 선택 | 백그라운드 루프 간격(초, 기본 300) |
| `INTERNAL_TICK_TOKEN` | 운영 필수 | `POST /api/internal/tick`의 `X-Internal-Tick-Token`(또는 `INTERNAL_TICK_TOKEN`) 헤더와 비교한다. 비우면 로컬·테스트로 보고 헤더 없이도 허용 |
| `SCHEDULER_PG_LOCK_KEY` | 선택 | Postgres advisory lock 이름(기본 `kch-scheduler-tick`). 여러 인스턴스·Cron이 동시에 불러도 한 번만 실행되게 한다 |

- **켜는 방법은 둘 중 하나.** (A) 웹 서비스에서 `SCHEDULER_ENABLED=true` — 추가 서비스 없이 바로 돈다. (B) `render.yaml` 아래쪽에 주석으로 둔 Cron Job(`yaksokssi-tick`, 10분마다)을 풀고 `APP_BASE_URL`·`INTERNAL_TICK_TOKEN`을 넣는다. 둘 다 켜도 advisory lock·프로세스 lock·이벤트/알림 멱등성 때문에 중복 이벤트·알림은 0건이다
- 수동 확인 (토큰이 있으면 헤더에 넣는다):

```bash
curl -sS -X POST "https://<배포 주소>/api/internal/tick" \
  -H "Content-Type: application/json" -H "X-Internal-Tick-Token: <INTERNAL_TICK_TOKEN>" \
  -d '{"as_of": "2026-12-21T09:00:00+09:00", "replay_id": null}'
# → {"executed": true, "sessions": 2, "events_new": 1, "notifications_new": 1, "details": [...]}
```

- `as_of`(시간대 포함 ISO 8601)를 고정해 두 번 부르면 두 번째는 `events_new: 0, notifications_new: 0`이다. 시연 재생은 `replay_id`를 주면 실제 점검과 키가 분리된다
- 저장 위치: 이벤트 장부 `docs(kind="events")`, 알림 `docs(kind="notification")`, 읽음 `docs(kind="notif_read")` — 모두 세션(사용자)별로 격리되고 `DATABASE_URL`이 있으면 재시작해도 남는다
- `OPENAI_API_KEY`·`LANGSMITH_API_KEY`가 있으면 공지 그래프·Personal 판단·메인 에이전트 실행에 LangSmith 메타데이터(run_name·tags·pass_id·profile_version·memory_count 등)가 붙는다. 키가 없어도 Personal은 결정형 정책으로 폴백하고, 실행 실패·예산 초과는 HOLD로 승격한다

## Wave 4 배포 환경변수 (음성 에이전트 · 외부 데이터 연결 · MCP)

| env | 필수? | 설명 |
|---|---|---|
| `OPENAI_API_KEY` | 선택 | 있으면 음성 STT/TTS(TTS는 `OPENAI_API_KEY` 필요)를 OpenAI로. 호출 실패는 502 `stt_failed`/`tts_failed`로 알리고 가짜 전사·무음으로 대체하지 않는다. 운영에서 키가 없으면 503 `voice_not_configured` |
| `VOICE_MAX_UPLOAD_BYTES` | 선택 | 음성 업로드 최대 크기(기본 10MB). wav/mp3/m4a/webm/ogg만, 매직 바이트까지 검증 |
| `VOICE_MAX_REQUESTS_PER_HOUR` | 선택 | 세션마다 한 시간 창에 음성 인식·브리핑(TTS) 호출 수 제한(기본 60). 넘으면 429 `voice_budget_exceeded` |
| `SERVICE_DAILY_LLM_CALLS` · `SERVICE_DAILY_LLM_TOKENS` · `SERVICE_DAILY_VOICE_CALLS` | 선택 | 서비스 전체 하루(KST) 한도(기본 2,000회 · 200만 토큰 · 음성 500회, 0=끔). 모델 호출 **전에** 막고 429 `service_budget_exceeded`(Retry-After 3600). 키 없는 stub은 세지 않음. 인스턴스 1대 기준 메모리 카운터 — 여러 대로 늘리면 Postgres로 옮겨야 함 |
| `VOICE_STT_MODEL` / `VOICE_TTS_MODEL` / `VOICE_TTS_VOICE` | 선택 | 기본 `gpt-4o-mini-transcribe` / `gpt-4o-mini-tts` / `alloy` |
| `AGENT_CHAT_MAX_REQUESTS_PER_HOUR` / `AGENT_CHAT_MAX_TOKENS_PER_HOUR` | 선택 | `/api/agent/chat` 한 세션·한 시간 창 예산(기본 120회 / 60,000토큰 추정) |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | 운영 필수 | Wave 1 로그인과 같은 OAuth 클라이언트 공유. 로컬에서 비우면 Google 연결은 stub으로 돈다(운영 모드는 시작 실패) |
| `CONNECTOR_TOKEN_KEY` | 운영 필수 (32바이트 미만이거나 OAuth 비밀과 같으면 운영 모드 시작 실패) | 사용자별 연결 토큰 암호화 키. 로컬에서 비우면 `GOOGLE_OAUTH_CLIENT_SECRET`에서 파생, 둘 다 없으면 로컬 고정 키 |
| `CONNECTOR_SUCCESS_REDIRECT` | 선택 | Google 연결 뒤 보낼 주소. 비우면 `${APP_BASE_URL}/api/connectors/status` |
| `GMAIL_SYNC_MAX_MESSAGES` | 선택 | Gmail 동기화 1회 최대 메일 수(기본 20) |
| `MCP_MAX_SERVERS` / `MCP_TIMEOUT_S` / `MCP_MAX_RESPONSE_BYTES` | 선택 | 세션당 MCP 서버 수(기본 10), 호출 시간제한(10초), 응답 상한(256KB) |

- **Google Cloud Console**에서 Wave 1의 OAuth 클라이언트에 승인된 redirect URI `${APP_BASE_URL}/api/connectors/google/callback`을 추가한다. 요청 스코프는 `gmail.readonly`·`calendar.readonly`·`drive.readonly` 3개의 읽기 전용뿐이다(동의 화면에 민감 스코프로 표시될 수 있다)
- 연결 토큰은 세션(사용자)의 `docs(kind="connector_token")`에 암호화(HMAC-SHA256 스트림 + HMAC 태그)해서만 저장한다. 응답·로그에는 마스킹 값(`ya29…9f2c`)만 나간다. 키 없이 만든 토큰은 다른 키로 복호화되지 않고 재연결을 안내한다(409 `reauth_required`)
- 음성 업로드 원본과 Drive에서 받은 원본 파일은 저장하지 않는다. `/api/agent/chat`은 읽기 도구만 호출하고, 변경 요청은 확인 카드(`pending_confirmation`)만 만들며 외부 발송·결제 요청은 차단한다(발송함 기록 0건)
- MCP 서버 주소는 `https://`만 허용한다(localhost·사설 IP·http 차단). 위험 도구(발송·쓰기·삭제·결제 등)는 등록 화면에서도 `allowed:false`로 보이고 호출은 403이다. 실제 MCP 호출은 서버가 공개 인터넷에서 닿는 HTTPS JSON-RPC 엔드포인트일 때만 동작하고, 로컬 확인은 `stub://<name>`으로 한다
- 수동 확인:

```bash
# 세션 쿠키를 받은 뒤 (stub 연결)
curl -sS -c jar.txt -X POST "https://<배포 주소>/api/session"
curl -sS -b jar.txt -c jar.txt -L "https://<배포 주소>/api/connectors/google/connect"
curl -sS -b jar.txt "https://<배포 주소>/api/connectors/status"
curl -sS -b jar.txt -X POST "https://<배포 주소>/api/connectors/gmail/sync" \
  -H "Content-Type: application/json" -d '{}'
```

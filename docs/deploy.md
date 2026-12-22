# 배포 (12/17 공개 최소 배포)

> **12/22 배포 안내:** 운영 배포는 **AWS 기준**입니다. Render는 사용하지 않으며, `render.yaml`은 이력 보존용으로만 남겨 둡니다. 아래 Render 절차는 12/17 공개 최소 배포 때의 기록이니 참고용으로만 봐 주세요(실제 운영 배포는 영우님 담당).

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
- 프론트(Vercel)는 `BACKEND_ORIGIN`을 넣으면 `/api`를 Render로 **rewrites**해서 같은 사이트로 부른다. 쿠키에 안전 (`SESSION_COOKIE_SAMESITE=lax` 유지). 이때 Vercel이 프록시 한 칸 더 → IP 설정 다시 확인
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
  Blueprint 변경은 운영 승인 전 보류라(나경 12/22) 파일에는 넣지 않았다

## Wave 1 배포 환경변수 (계정·이용권 등록·Personal)

| env | 필수? | 설명 |
|---|---|---|
| `DATABASE_URL` | 운영 필수 | Postgres 연결 문자열. `PRODUCTION_MODE=true`에서 비우면 서버가 켜지지 않는다(메모리로 조용히 넘어가지 않음). 개발에서만 비우면 메모리 세션(재시작 시 사라짐). `users`·`oauth_accounts`·`sessions.user_id`까지 시작 시 자동 생성된다 |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | 운영 필수 (없으면 운영 모드 시작 실패) | Google Cloud Console의 OAuth 2.0 웹 클라이언트. 승인된 redirect URI: `${APP_BASE_URL}/api/auth/google/callback` |
| `APP_BASE_URL` | 운영 필수 (https origin이 아니면 운영 모드 시작 실패) | 공개 API 주소(끝 `/` 없이). Vercel에서 `/api`를 넘기면 화면 주소. OAuth callback·로그인 뒤 이동 주소를 만든다. 로컬에서 비우면 요청의 base URL을 쓴다 |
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
| `VOICE_PROVIDER` | 선택 | `auto`(기본: 로컬 오픈소스 faster-whisper+MeloTTS가 둘 다 설치됨 → `OPENAI_API_KEY` → stub) · `local` · `openai` · `stub`. **학교 키는 음성 모델이 404여서**, 로컬 패키지가 있으면 `auto`가 무료 로컬을 먼저 쓴다. `local`인데 패키지가 없으면 503 `voice_local_unavailable`, 운영에서 stub이면 503 `voice_not_configured` |
| `OPENAI_API_KEY` | 선택 | `VOICE_PROVIDER=auto`에서 로컬 패키지가 없을 때만 OpenAI 음성 STT/TTS를 쓴다. 호출 실패(404 포함)는 502 `stt_failed`/`tts_failed`로 알리고 가짜 전사·무음으로 대체하지 않는다 → 화면이 브라우저 Web Speech로 내려간다(아래) |
| `VOICE_LOCAL_STT_MODEL` / `VOICE_LOCAL_DEVICE` | 선택 | 로컬 STT 모델(기본 `small`, tiny·base·small·medium) / 장치(`cpu`=int8 기본, `cuda`=float16). 로컬 패키지는 `backend/requirements-voice-local.txt` 선택 설치(uv.lock·Render 이미지 미포함) |
| `VOICE_MODEL_CACHE` · `VOICE_VAD_BACKEND` · `VOICE_OPENVOICE_REFERENCE` · `VOICE_OPENVOICE_CHECKPOINTS` | 선택 | 로컬 음성 캐시 루트(비우면 OS 캐시 폴더) · VAD 백엔드(`auto`·`energy`·`silero`) · OpenVoice V2 후보(동의 음성·체크포인트가 있을 때만, 현재 제품 경로 미연결). `os.environ` 직접 읽기 — `app/__init__.py`가 `.env`를 환경변수로 올린다 |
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

- **음성 무료 기본/폴백 체인**(코드): 서버 Provider `auto` → 로컬(설치 시) → OpenAI → stub → 화면 ① TTS `playSpeech`: 서버 실패(404·502·503)면 브라우저 `speechSynthesis` → 글, ② STT 연속 대화: `stt_failed`(502) 2회 재시도 후·`voice_local_unavailable`/`voice_not_configured`(503)는 바로 브라우저 `SpeechRecognition` → 없으면 글. 음성 대화 응답은 규칙 기반(`voice/assistant.py`)이라 GPT-6 Luna를 부르지 않는다.
- 음성 6종 연결 상태·모델 경로·설치 명령: [docs/voice/VOICE_6_SETUP.md](voice/VOICE_6_SETUP.md) · 전체 환경변수 분류표: [.env.example](../.env.example)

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

## G01~G05 외부 연동·운영 구조 보완 (v1.5 최종, 12/22)

실제 운영 배포(Render·Vercel)·실제 계정 인증·외부 발송·유료 호출은 **영우님 담당**이다. 이 절은 배포 가능한 코드·설정·검증 명령만 정리한다.

### G01 Google 연동
- 스코프는 `gmail.readonly`·`calendar.readonly`·`drive.readonly` 3개 읽기 전용만 요청한다. 기능별 동의(`?capability=gmail|calendar|drive`)로 하나씩만 요청할 수 있다.
- 토큰은 세션(사용자) 저장소 `docs(kind="connector_token")`에 HMAC-SHA256 스트림 + 태그로 암호화 저장하고 응답·로그에는 마스킹 값만 나간다. 운영(`PRODUCTION_MODE=true`)에서는 `CONNECTOR_TOKEN_KEY`(32바이트 이상, OAuth 비밀과 다름)가 없으면 저장·복호화를 503으로 거절한다.
- **redirect URI 검증**: `APP_BASE_URL`로 고정한 `https://<API>/api/auth/google/callback`·`/api/connectors/google/callback`만 쓴다(Host 헤더·쿼리의 주소를 따라가지 않는다). 운영에서는 https·같은 origin이 아니면 503 `invalid_redirect_uri`. Google Cloud Console 승인된 redirect URI에 두 주소를 모두 등록한다.
- **연결 해제 = 권한 철회**: `DELETE /api/connectors/google`은 저장된 리프레시 토큰(없으면 액세스 토큰)으로 Google revoke endpoint(`https://oauth2.googleapis.com/revoke`)를 먼저 호출하고, 성공/실패와 무관하게 로컬 토큰을 삭제한다. 결과는 `GET /api/connectors/audit`에 남는다(토큰 원문 없음).
- **재인증 흐름**: 액세스 토큰 만료 후 갱신(refresh)이 실패하거나 리프레시 토큰이 없으면 409 `reauth_required`(`reason`·`reconnect_url=/api/connectors/google/connect`)를 돌려주고 토큰 문서에 `reauth_required` 표시를 남긴다. `GET /api/connectors/status`의 `needs_reauth`·`reauth_reason`이 true이면 설정 화면이 "다시 로그인이 필요해요"로 안내한다. 다시 연결하면 표시가 지워진다.

### G02 공개 데이터 (연결 대기 명시 · 가짜 완료 금지)
| env | 소스 | 설명 |
|---|---|---|
| `NTS_SERVICE_KEY` | 국세청 사업자등록 상태조회 | 공공데이터포털 odcloud `POST /api/nts-businessman/v1/status`. 없으면 **연결 대기** |
| `CONSUMER_AGENCY_API_URL` | 한국소비자원 소비자 피해구제 정보 | 공공데이터포털 활용신청 후 받은 odcloud URL 전체(`https://api.odcloud.kr/api/<데이터셋>/v1/uddi:<id>`) |
| `CONSUMER_AGENCY_KEY` |  | 공공데이터포털 서비스 키. 비우면 `NTS_SERVICE_KEY`를 쓴다 |
| `KAKAO_REST_API_KEY` | 카카오 로컬 키워드 장소 검색 | `Authorization: KakaoAK <REST_API_KEY>`. 카카오 앱 관리 페이지 [카카오맵] > [사용 설정]을 ON으로 켜야 한다(안 켜면 403) |
| `PUBLIC_DATA_CACHE_TTL_S`·`PUBLIC_DATA_CONSUMER_CACHE_TTL_S` |  | 공용 TTL 캐시(기본 300초 · 소비자원 6시간). 실패는 캐시하지 않는다. 카카오 로컬은 운영정책상 항상 실시간 호출(캐시 없음) |
| `PUBLIC_DATA_RATE_LIMIT_PER_MIN` |  | 소스별 분당 호출 수(기본 30). 넘으면 429 `rate_limited` + `Retry-After` |
| `PUBLIC_DATA_TIMEOUT_S` |  | 기본 8초 |

- `GET /api/public-data/status` → 소스별 `connected` | `connection_pending`(+ `missing_env`·`note`·`attribution`·`license`), `external_pending`(바디코디·스튜디오메이트·네이버 예약·오픈뱅킹·마이데이터는 권한 확보 전 외부 대기).
- `GET /api/public-data/consumer-disputes?query=&page=&per_page=`, `GET /api/public-data/local/search?query=&size=&x=&y=&radius=&category_group_code=`, `POST /api/public-data/bizstatus/lookup {biz_reg_no}` → 키가 없으면 **409 `connection_pending`**(가짜 응답 금지). 실제 호출은 요청·응답 계약을 검증하고 `provenance`(source_name·provider·endpoint(키 제외)·retrieved_at·cached·attribution·license·docs_url)를 함께 돌려준다. 호출·오류·캐시 여부는 `GET /api/public-data/audit`에 남는다(검색어 원문 대신 해시).
- 오류 매핑: 401/403 → 502 `upstream_auth_failed`(키 값 비노출), 400 → 422 `upstream_rejected`, 429 → 429 `upstream_rate_limited`, 5xx → 502 `upstream_error`, 형식 불일치 → 502 `bad_response`, 연결 실패 → 502 `upstream_unreachable`.
- 기존 `POST /api/bizstatus/scan`(로컬 데모)은 키가 없으면 가짜 명부를 쓰며 응답에 `provider_source:"fake"`, `live_lookup:false`를 표시한다. 실제 연동으로 표시하지 않는다.

### G03 MCP
- `POST /api/connectors/mcp/discover`(initialize→tools/list, 저장 없음), `POST/GET/PATCH/DELETE /api/connectors/mcp/servers[/{id}]`, `POST /api/connectors/mcp/{id}/call`, `GET /api/connectors/mcp/audit`.
- 프로토콜 협상: 클라이언트는 `2025-06-18`으로 제안하고 서버가 고른 `protocolVersion`이 `2024-11-05`·`2025-03-26`·`2025-06-18` 중 하나가 아니면 502 `unsupported_protocol_version`. `Mcp-Session-Id`와 `MCP-Protocol-Version` 헤더를 이어 보낸다(Streamable HTTP의 단일 SSE 응답도 처리).
- 도구 스키마 검증: 이름(`[A-Za-z0-9_.-]{1,64}`)·설명 500자·`input_schema`(JSON 객체, 최상위 `object`, 8KB 이하)를 등록/수정 때 검사(422 `invalid_tool_schema`). 호출 인자는 저장된 스키마로 검증(`required`·`type`·`enum`·`min/maxLength`·`minimum/maximum`·`additionalProperties:false`·`items`·`maxItems`)하고 어긋나면 422 `invalid_arguments`. 인자 16KB, 응답 256KB, 도구 100개, 서버 10개 상한.
- 읽기 전용(`risk:"read"` 또는 `annotations.readOnlyHint=true`) + 허용목록 + 위험 이름 차단. 위험 도구는 403 `dangerous_tool_blocked`.
- SSRF·DNS rebinding: `https`(로컬은 `stub://`)만, 사설 IP·localhost·축약/매핑 IPv6 차단, 호출 직전 DNS 재확인, 리디렉트 미추적, **연결된 소켓의 상대 IP 재확인**(`_verify_peer`). 인증 토큰은 암호화 저장·마스킹 응답.
- 외부 도구 실패: 일시적 네트워크 오류는 한 번 재시도하고 실패는 502로 매핑. 인증 복호화 실패는 409 `reauth_required`.
- 감사 기록: 성공·차단·인자 오류 모든 `tools/call` 시도를 `mcp_audit`에 남긴다(인자 원문 없이 크기·SHA-256, 도구·서버·오류코드·소요시간). 최근 200건 유지, `GET /api/connectors/mcp/audit?limit=`.

### G04 웹 푸시·스케줄러
- VAPID: `VAPID_PUBLIC_KEY`·`VAPID_PRIVATE_KEY`·`VAPID_SUBJECT`. 운영에서는 **둘 다 있거나 둘 다 없거나**여야 하고(한쪽만이면 시작 실패), `VAPID_SUBJECT`는 `mailto:` 또는 `https://`. 없으면 발송하지 않고 인앱 알림함으로 폴백한다.
- 프런트 서비스 워커 `frontend/public/sw.js`(`/sw.js`)가 `push`·`notificationclick`·`pushsubscriptionchange`를 처리하고, 설정 화면의 **기기 알림 (웹 푸시)** 카드(`components/push-settings.tsx`)가 권한 상태·구독/해제·오류를 보여 준다. PWA manifest `/manifest.webmanifest`.
- `GET /api/push/status`(configured·subscription_count·expired_pruned·service_worker), `GET/POST/DELETE /api/push/subscriptions[/{id}]`. 구독은 세션(사용자) 저장소 `push_subscription`으로 격리되고 엔드포인트는 허용 푸시 서비스 도메인만 받는다(SSRF 방지).
- **만료 구독 정리**: `expiration_time`이 지난 구독은 status·목록·발송·tick 때 지운다. 발송 실패는 5xx/네트워크 1회 재시도, 404/410은 구독 삭제, 결과는 `push_log`에 `attempts`와 함께 남긴다.
- **재시작 복구**: tick은 멱등이라 이벤트 장부(`events`)가 남아 있으면 빠진 알림을 다시 만든다. 각 세션에 `scheduler_state/last_tick`(as_of·ran_at·카운트)을 남긴다. `SCHEDULER_ENABLED=true` 운영에서는 `INTERNAL_TICK_TOKEN`(16자 이상)이 없으면 시작이 실패한다.

### G05 운영 보안·복구
- 헬스체크: `/health`(liveness, 기존 4필드 그대로) + **`/health/ready`**(database kind/ping·scheduler enabled·connectors mode·public_data connected/connection_pending·config의 production_mode·session_cookie_secure·cors_origin_count·approval_ttl_s — 비밀값 없음, DB ping 실패 시 `status:"degraded"`).
- 환경변수 검증(`Settings.validate_deployment`, `PRODUCTION_MODE=true`): https `APP_BASE_URL`·`GOOGLE_OAUTH_*`·독립 `CONNECTOR_TOKEN_KEY`·`SESSION_COOKIE_SECURE`·정확한 CORS origin·`ALLOW_INCOMPLETE_APPROVAL=false`에 더해 `AUTH_SUCCESS_REDIRECT`/`CONNECTOR_SUCCESS_REDIRECT`는 https 절대 주소, VAPID 짝·주체, `CONSUMER_AGENCY_API_URL`·`KAKAO_LOCAL_SEARCH_URL`은 https, scheduler를 켜면 `INTERNAL_TICK_TOKEN` 필수.
- PostgreSQL: `DATABASE_URL`이 있으면 시작 시 `init_db`가 표·인덱스를 만들고(추가 마이그레이션 없음 — 컬럼은 jsonb `docs`·필요 컬럼만), `/health/ready`의 `database.ping`으로 연결을 확인한다. 표 정의는 `backend/app/approval/pg_store.py`·`backend/app/session.py`.
- **장애 복구·롤백 절차** (영우님 실행):
  1. 배포 전: `main`의 이전 성공 SHA를 기록하고 Render Deploy History에서 그 버전의 "Redeploy"로 되돌릴 수 있게 준비한다.
  2. 백엔드 롤백: Render Deploy History → 직전 성공 배포 **Redeploy**(코드 롤백). DB는 jsonb 문서 저장이라 스키마 파괴적 변경이 없어 이전 버전으로 바로 돌아간다. 스케줄러는 `SCHEDULER_ENABLED`·Cron 중 한쪽만 켠 상태를 유지한다.
  3. 프런트 롤백: Vercel Deployments → 직전 성공 배포 **Promote to Production**.
  4. 확인: `GET /health` → 200, `GET /health/ready` → `status:"ok"`(memory면 `database.durable:false` 확인), `POST /api/internal/tick`을 `X-Internal-Tick-Token`과 함께 두 번 호출해 두 번째 `events_new:0, notifications_new:0` 확인.
  5. 로그·키: 키 값은 Render/Vercel 대시보드에만 둔다. 장애 원인이 키 노출이면 OAuth 클라이언트·`CONNECTOR_TOKEN_KEY`·`INTERNAL_TICK_TOKEN`·VAPID 키를 교체한다(토큰 키를 바꾸면 기존 연결은 409 `reauth_required`로 재연결 안내).
- 운영 배포·계정 변경은 **영우님 담당**이다. 이 저장소에는 배포 가능한 코드·`render.yaml`·`vercel.json`·검증 명령만 둔다.

## 환경변수 예시 정합성 (RC5 최종, 2026-12-22 · main `e4c99a3`)

- **`.env.example`** (레포 루트): 로컬·테스트용 전체 템플릿. `backend/app/config.py`의 `Settings` 필드 **89개**를 모두 덮고,
  `os.environ`을 직접 읽거나 SDK가 읽는 이름(별칭·경로·음성·LIVE 단가·LangSmith 별칭·테스트 DB·QA 스크립트 전용)까지
  같은 형식으로 적었다. **모든 변수에 4가지 분류 주석**: `[필수|선택|개발용|운영용]` · `[외부발급|자체생성|자체설정]` ·
  `[로컬|Render|로컬·Render]` · 해당 시 `[실측대기|미연결|미구현|미신청]`.
- 활성 대입 89개는 코드 기본값과 같은 안전값(빈칸·`localhost`·`false` 등)뿐이다. 경로·stub 기본값처럼 비워 두면 운영에서 위험한 값
  (`RAG_SOURCES_DIR`·`FIXTURES_DIR`·`STUB_OAUTH_*`·`STUB_STEP_DELAY_S`)은 RC3처럼 주석 예시로 둔다.
- **`.env` → `os.environ` 연결(RC5 최소 수정)**: `Settings`는 `.env`를 자기 필드로만 읽으므로, `os.environ`을 직접 읽는 값
  (`VOICE_MODEL_CACHE`·`VOICE_VAD_BACKEND`·`VOICE_OPENVOICE_*`·`TTEDON_PDF_FONT`·`PERSONAL_SKILL_ROOT`·`MELO_CACHE_DIR`·
  `LIVE_PRICE_PER_MTOK`·`LANGSMITH_ENDPOINT`·`LANGCHAIN_*` 별칭·`LAW_API_OC` CLI)은 `.env`에 적어도 보이지 않았다.
  `app/__init__.py`가 import 시 `app.config.load_env_file()`(python-dotenv, `override=False`, `utf-8-sig` BOM 허용)을 불러 올린다.
  이미 프로세스에 있는 값(빈 문자열 포함)은 덮지 않는다. 회귀: `backend/tests/test_env_example_contract.py`.
- **`VOICE_PROVIDER=auto` 정책(RC5 최소 수정)**: 로컬 STT·TTS(faster-whisper + MeloTTS)가 둘 다 설치돼 있으면 키 유무와 무관하게
  로컬을 먼저 고르고, 없을 때만 OpenAI 키 → stub. 학교 키의 음성 모델 404로 기본 경로가 막히지 않게 한다.
  회귀: `backend/tests/test_voice_provider_policy.py`.
- **`#104`·`#106`·RC3 단일화 코드는 새 환경변수를 추가하지 않았다**. RC5에서는 새 Settings 필드 없이 위 연결·정책만 고쳤다.
- **`render.yaml`**: `autoDeploy: false` 유지(PM 결정 12/22 — `main`에 머지돼도 자동 배포 안 함). Blueprint가 정의한 30개 키는 모두
  `.env.example`·이 문서에 있다(`FIXTURES_DIR=/app/data/fixtures`, `PRODUCTION_MODE=true`, `SESSION_COOKIE_SECURE=true`,
  `SESSION_COOKIE_SAMESITE=lax`, `CORS_ORIGINS`, `ALLOW_INCOMPLETE_APPROVAL=false`, `SESSION_CREATE_LIMIT=60`,
  `LANGSMITH_TRACING=false`, `LANGSMITH_PROJECT=langsmith-kch`, `AUTH_PROVIDER=google`, `SCHEDULER_ENABLED=false`,
  `SCHEDULER_INTERVAL_S=300`, `VOICE_MAX_UPLOAD_BYTES`·`VOICE_MAX_REQUESTS_PER_HOUR`·`AGENT_CHAT_*`, `MCP_MAX_SERVERS=10`,
  `VAPID_SUBJECT`). 비밀값은 `sync: false`(대시보드 입력): `OPENAI_API_KEY`, `LANGSMITH_API_KEY`, `DATABASE_URL`,
  `GOOGLE_OAUTH_*`, `APP_BASE_URL`, `AUTH_SUCCESS_REDIRECT`, `INTERNAL_TICK_TOKEN`, `CONNECTOR_TOKEN_KEY`,
  `CONNECTOR_SUCCESS_REDIRECT`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`.
- **`render.yaml`에 아직 없는 키**(운영 승인 전 Blueprint 변경 보류 — 대시보드에서 직접 입력):
  `NTS_SERVICE_KEY`, `LAW_API_OC`(eflaw 시행일 법령 본문은 미신청), `KAKAO_REST_API_KEY`(+`KAKAO_LOGIN_ENABLED=true`·`KAKAO_CLIENT_SECRET`),
  `CONSUMER_AGENCY_API_URL`·`CONSUMER_AGENCY_KEY`, `OCR_*`, `VOICE_PROVIDER`·`VOICE_STT_MODEL`·`VOICE_TTS_MODEL`·`VOICE_TTS_VOICE`·
  `VOICE_LOCAL_STT_MODEL`·`VOICE_LOCAL_DEVICE`, `SERVICE_DAILY_LLM_*`·`SERVICE_DAILY_VOICE_CALLS`, `DEEP_AGENT_NOTICE_REVIEW`,
  `APPROVAL_TTL_S`, `SESSION_TTL_S`·`SESSION_FRESH_TTL_S`·`SESSION_CREATE_WINDOW_S`·`MAX_SESSIONS`, `TRUSTED_PROXY_HOPS`·
  `TRUSTED_PROXY_CIDRS`, `OPENAI_MODEL`·`OPENAI_VISION_MODEL`·`OPENAI_EMBEDDING_MODEL`. 값은 코드 기본값 또는 위 운영 모드 시작 조건 표를 따른다.
- **`frontend/.env.example`**: `NEXT_PUBLIC_API_URL=http://localhost:8000` — 브라우저 코드가 읽는 `process.env`는 이 하나뿐이다
  (`frontend/lib/api.ts`; 비우면 `http://localhost:8000`). Vercel에는 `/`를 넣고 `BACKEND_ORIGIN`에 백엔드 주소(https)를
  넣는다(`frontend/next.config.ts`). Render `CORS_ORIGINS`·`APP_BASE_URL`은 화면 주소로 맞춘다. 순서와 주의점: `docs/submission/DEPLOY_CHECKLIST.md` 2절.
- 실제 API 키·기존 `.env`는 커밋하지 않는다. `.env.example`은 빈 값/예시만 둔다(정적 검사: `tests/test_env_example_contract.py`).
- 전체 분류표·음성 6종 상태표·기존 `.env`에 빠진 키만 추가하는 Windows PowerShell 스크립트·체크리스트:
  [docs/ENV_AND_VOICE_SETUP.md](ENV_AND_VOICE_SETUP.md) · [docs/voice/VOICE_6_SETUP.md](voice/VOICE_6_SETUP.md)

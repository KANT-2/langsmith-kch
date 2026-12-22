# Render 배포 체크리스트 (통합 RC `integ/v15-rc`)

변수 이름은 `backend/app/config.py`의 Settings와 `render.yaml`에서 그대로 옮겼어요. 값은 적지 않아요.
**유료 플랜 변경, 운영 환경변수 등록, OAuth 앱 설정은 PM 승인 후 진행해요.** 이 문서를 쓰는 동안 배포는 하지 않았어요.

## 1. 백엔드 환경변수

### 필수

| 변수 | 비고 |
|---|---|
| `DATABASE_URL` | Render Postgres 연결 문자열. 비우면 메모리 저장소라 재시작하면 데이터가 사라져요 |
| `SESSION_COOKIE_SECURE` | `true` (https). render.yaml에 있어요 |
| `SESSION_COOKIE_SAMESITE` | `lax`. 프론트가 다른 도메인에서 직접 부르면 `none` + https 필요 |
| `CORS_ORIGINS` | 프론트 주소 JSON 배열. 지금 render.yaml 값은 `["http://localhost:3000"]`이라 배포 주소로 바꿔야 해요 |
| `ALLOW_INCOMPLETE_APPROVAL` | `false` 그대로. 근거 없는 승인 허용은 배포 금지 |
| `INTERNAL_TICK_TOKEN` | 스케줄러·Cron을 쓰면 필수. https 배포에서 비어 있으면 `/api/internal/tick`이 503으로 거부해요 |

### 실모델·추적 (LIVE 시연할 때만)

`OPENAI_API_KEY`, `OPENAI_MODEL`(기본 `gpt-6-luna`), `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT`, `DEEP_AGENT_NOTICE_REVIEW`(기본 `true`), 선택 `OPENAI_EMBEDDING_MODEL`

### 로그인·외부 연결 (운영 모드에서는 필수)

`render.yaml`의 `PRODUCTION_MODE=true`에서는 아래 Google OAuth 두 값, `CONNECTOR_TOKEN_KEY`(32바이트 이상, OAuth 비밀과 다른 값), https `APP_BASE_URL`이 없으면 **서버가 시작하지 않아요**(12/22 확인, `docs/deploy.md` "운영 모드 시작 조건"). stub 로그인은 로컬·`PRODUCTION_MODE=false`에서만이에요.

| 변수 | 비고 |
|---|---|
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | 운영 필수. 로컬에서만 비우면 stub 로그인 |
| `APP_BASE_URL` | 로그인 redirect URI 계산에 써요. Vercel에서 `/api`를 넘기면 화면 주소예요(2절) |
| `AUTH_SUCCESS_REDIRECT`, `CONNECTOR_SUCCESS_REDIRECT` | 로그인·연결 뒤 돌아갈 프론트 주소 |
| `CONNECTOR_TOKEN_KEY` | 운영 필수. 32바이트 이상 무작위 값, OAuth 비밀과 달라야 해요. 로컬에서만 비우면 `GOOGLE_OAUTH_CLIENT_SECRET`에서 만들어요 |

Google Cloud Console redirect URI 두 개: `${APP_BASE_URL}/api/auth/google/callback`, `${APP_BASE_URL}/api/connectors/google/callback`

### 선택

`SCHEDULER_ENABLED`(웹 프로세스 안 루프) 또는 Render Cron으로 `POST /api/internal/tick`(헤더 `X-Internal-Tick-Token`) 중 하나만, `SCHEDULER_INTERVAL_S`, `VAPID_PUBLIC_KEY`·`VAPID_PRIVATE_KEY`·`VAPID_SUBJECT`(비우면 Web Push 대신 앱 안 알림함), `NTS_SERVICE_KEY`(비우면 가짜 사업자 명부, render.yaml에 아직 없어 대시보드에서 직접 추가), `LAW_API_OC`(법령 조회, 비우면 미설정 응답, render.yaml에 아직 없음), `TRUSTED_PROXY_HOPS`·`TRUSTED_PROXY_CIDRS`(확인 후 `SESSION_CREATE_LIMIT`를 기본 10으로), 음성·대화 한도 `VOICE_*`·`AGENT_CHAT_*`, `MCP_*`

## 2. 프론트엔드

| 변수 | 비고 |
|---|---|
| `BACKEND_ORIGIN` | 백엔드 주소(https, 경로 없이). 넣으면 화면 주소의 `/api`가 이쪽으로 넘어가요 |
| `NEXT_PUBLIC_API_URL` | 배포에서는 `/`. 비우면 `http://localhost:8000`을 불러요 |

두 값은 **빌드할 때** 읽어요. 바꾸면 Vercel에서 다시 배포해야 해요. 화면과 API가 같은 주소라 쿠키는 `lax`를 그대로 써요.

이 방식에서는 백엔드 쪽 주소도 화면 주소로 맞춰야 로그인 뒤 세션이 이어져요.

- `APP_BASE_URL`: Render 주소가 아니라 **화면 주소**
- Google Cloud Console redirect URI 두 개도 화면 주소 기준: `${화면 주소}/api/auth/google/callback`, `${화면 주소}/api/connectors/google/callback`
- `CORS_ORIGINS`: `["화면 주소"]`

로컬에서 확인한 것(12/22, 규칙 모드): 세션 쿠키, 공지 보내기, 진행 상황 실시간 표시, 홈 화면. Vercel과 Render 사이에서는 아직 확인하지 않았어요.

### 배포 주소에서 달라지는 것

`PRODUCTION_MODE=true`에서는 화면에 붙여 넣은 공지의 출처를 믿지 않아요. '센터 공식 안내'를 골라도 **"확인 필요"로 끝나고 요청서가 만들어지지 않아요**(12/22 로컬 운영 설정으로 확인). 의도한 안전 규칙이에요. 요청서까지 보여 주는 시연은 로컬에서 하거나 Gmail 연결로 받은 공지를 써야 해요.

## 3. 배포 전 확인

- [ ] 통합 RC CI 통과 (#58: backend·frontend, Postgres 포함)
- [ ] `GET /health`가 200이고 `openai_configured`·`langsmith_tracing` 값이 의도와 같음
- [ ] DB migration: PgStore가 시작할 때 테이블을 만들어요. 새 DB에 한 번 띄운 뒤 재시작해서 데이터가 남는지 확인
- [ ] 계정 격리: 두 브라우저(게스트 둘, 또는 로그인 둘)에서 서로의 이용권·사건이 안 보이는지 확인
- [ ] 비밀값 노출: 저장소에 `.env`가 없음, 응답·로그에 키가 없음, 연결 토큰은 화면에 마스킹
- [ ] 내부 API: `INTERNAL_TICK_TOKEN` 설정, 토큰 없이 `/api/internal/tick` 호출하면 401 또는 503
- [ ] 외부 발송 없음: 승인하면 모의 발송함에만 쌓이는지 확인
- [ ] 스케줄러는 웹 루프와 Cron 중 하나만 켜기 (Postgres advisory lock으로 중복 실행은 막혀 있어요)

## 4. 아직 확인하지 못한 것

- 실제 Render 배포·https 쿠키·OAuth 왕복 (이 작업 환경에서는 배포하지 않았어요)
- 실제 Google·국세청·Web Push 키로 동작
- 서버 프로세스 재시작 뒤 데이터 복원 (CI에는 Postgres 시험이 있지만 배포 환경 재시작은 따로 해야 해요)

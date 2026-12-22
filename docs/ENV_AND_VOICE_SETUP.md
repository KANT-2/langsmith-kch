# 떼돈 v1.5 최종 환경변수(.env.example) · 음성 6종 연결 점검 보고서

- 작성일: 2026-12-22 (Asia/Seoul)
- 기준: `KANT-2/langsmith-kch` **`main` `e4c99a3`** (RC5, PR #115 병합) — 작업 브랜치 `docs/final-env-and-voice-setup` → **Draft PR만** (main 병합·운영 배포 없음)
- 작업 클론: `/workspace/projects/langsmith-kch-env-voice`
- 같은 내용의 저장소 문서: `docs/ENV_AND_VOICE_SETUP.md` · 음성 전용: `docs/voice/VOICE_6_SETUP.md`
- 이 문서의 파일 사본: `/workspace/downloads/FINAL_ENV_AND_VOICE_SETUP.md`
- 지킨 경계: `main` 병합·배포 없음 · `#117`·`#110`·`#113`·`#114`·`#115`·`#116` 미변경 · 실제 API 키·`.env` 커밋 0 · `render.yaml` 무변경(`autoDeploy: false` 유지) · 프런트 디자인 변경 없음 · 실제 API 키 호출·유료 호출 0

---

## 0. 결과 요약

| 항목 | 결과 |
|---|---|
| ① `.env.example` 전수 정합성 | **Settings 89개 전부 + 비Settings 키(주석 포함) 52개 = 141개 키**를 9개 절로 정리. 모든 변수에 `[필수/선택/개발용/운영용]`·`[외부발급/자체생성/자체설정]`·`[로컬/Render]`·`[실측대기/미연결/미구현/미신청]` 분류 주석. 활성 89줄(코드 기본값과 같은 안전값), 주석 예시 52줄(경로·stub·OpenVoice·QA 등) |
| ① `frontend/.env.example` · `docs/deploy.md` · `docs/api.md` · `docs/voice/VOICE_COMPARISON.md` | 같은 기준으로 갱신(프런트가 읽는 env는 `NEXT_PUBLIC_API_URL` 하나뿐 — 코드 확인) |
| ② 음성 6종 실제 연결 점검 | **연결됨 4**(faster-whisper·Web Speech API·Silero VAD 게이트·GPT-6 Luna 음성 대화) · **부분 1**(MeloTTS KR — 합성만 실측대기) · **선택적 후보·제품 미연결 1**(OpenVoice V2). 12-22 후속(`feat/v15-voice-luna-vad`)으로 Luna 응답·VAD 게이트 배선. 상세 ②절 |
| ② 불일치 최소 수정 | ① `.env`의 `os.environ` 직접 읽기 값이 앱에 적용되지 않던 것 → `app/__init__.py` + `config.load_env_file()`(python-dotenv, `override=False`, `utf-8-sig`) ② `VOICE_PROVIDER=auto`가 학교 키(음성 404)에서 OpenAI만 골라 로컬이 영영 안 쓰이던 것 → 로컬 STT·TTS 패키지가 둘 다 있으면 **로컬 먼저** ③ 화면 연속 대화가 서버 STT **502/503에서 브라우저 Web Speech로 넘어가지 않고** 재시도 후 끝나던 것 → `sttFailureAction()`로 502는 2회 재시도 뒤·503은 즉시 브라우저 인식 전환 ④ `LocalVoiceProvider`가 `cuda`에서도 int8이던 것 → `cuda`면 float16(문서와 일치) |
| 단위 테스트 | 신규: `backend/tests/test_env_example_contract.py`(9) · `backend/tests/test_voice_provider_policy.py`(8) · `frontend/lib/voice-agent.test.ts`(+1). 음성·env `pytest` **138 passed** · 프런트 `npm test` **127 passed** · `eslint` 0 · `npm run build` 성공 · `ruff check/format` 405파일 통과 |
| 산출물 | ③ 기존 `.env`를 덮어쓰지 않고 빠진 키만 추가하는 **Windows PowerShell 복붙 스크립트** · ④ 로컬/Render 점검 체크리스트 + 미연결·실측대기 목록 |

---

## ① 전체 환경변수 분류표

### 분류 기준 (`.env.example` 머리말과 같은 규칙)

- `[필수·운영 | 선택·로컬]` — `PRODUCTION_MODE=true` 운영 배포에 필요한가 / 로컬에서 비워도 되는가
- `[외부발급 | 자체생성 | 자체설정]` — 사이트·콘솔에서 받은 키·클라이언트·OC / 무작위로 직접 만드는 비밀(토큰·암호화 키·VAPID) / 비밀이 아닌 설정값·경로·한도
- `[로컬 | Render]` — Windows PC 레포 루트 `.env` / Render 대시보드(`sync: false`) 또는 `render.yaml`
- 상태: `[실측대기]` 코드는 있으나 실제 확인 전 · `[미연결]` 코드 경로·요청 경로에 배선 안 됨 · `[미신청]` 외부 사이트 신청 전

**전수 추출 방법**: `backend/app/config.py`의 `Settings` 필드 89개(ast 추출) · `backend/`·`docs/pm/` `os.getenv`/`os.environ` 전수 grep · `frontend/` `process.env` 전수 grep · `render.yaml` `key:` 30개 · `backend/requirements-voice-local.txt`·`Dockerfile`·`docker-compose.yml`. 전부 위 표에 있다(자동 검사: `tests/test_env_example_contract.py`).

### Render `render.yaml` Blueprint 30키 ↔ 분류표 대조

- **값 고정(21)**: `FIXTURES_DIR=/app/data/fixtures` · `PRODUCTION_MODE=true` · `SESSION_COOKIE_SECURE=true` · `SESSION_COOKIE_SAMESITE=lax` · `CORS_ORIGINS=["http://localhost:3000"]`(※ 배포 전 실제 프런트 origin으로 교체 필요) · `ALLOW_INCOMPLETE_APPROVAL=false` · `SESSION_CREATE_LIMIT=60` · `LANGSMITH_TRACING=false` · `LANGSMITH_PROJECT=langsmith-kch` · `AUTH_PROVIDER=google` · `SCHEDULER_ENABLED=false` · `SCHEDULER_INTERVAL_S=300` · `VOICE_MAX_UPLOAD_BYTES=10485760` · `VOICE_MAX_REQUESTS_PER_HOUR=60` · `AGENT_CHAT_MAX_REQUESTS_PER_HOUR=120` · `AGENT_CHAT_MAX_TOKENS_PER_HOUR=60000` · `MCP_MAX_SERVERS=10` · `VAPID_SUBJECT=mailto:admin@example.com` 등
- **대시보드 입력(`sync: false`)**: `OPENAI_API_KEY` · `LANGSMITH_API_KEY` · `DATABASE_URL` · `GOOGLE_OAUTH_CLIENT_ID` · `GOOGLE_OAUTH_CLIENT_SECRET` · `APP_BASE_URL` · `AUTH_SUCCESS_REDIRECT` · `INTERNAL_TICK_TOKEN` · `CONNECTOR_TOKEN_KEY` · `CONNECTOR_SUCCESS_REDIRECT` · `VAPID_PUBLIC_KEY` · `VAPID_PRIVATE_KEY`
- `autoDeploy: false` 유지(무변경). render.yaml에 아직 없는 키는 문서대로 대시보드에서 직접 입력(Blueprint 변경은 운영 승인 전 보류).

### 전체 환경변수 분류표

| 변수 | 필수/선택 | 출처 | 넣는 곳 | 상태 | 설명 (기본값·용도) |
|---|---|---|---|---|---|
| `OPENAI_API_KEY` | 필수·운영 / 선택·로컬 | 외부발급 | 로컬·Render | 실측대기: 음성 모델 404 | 기본 ``. 없으면 규칙 기반. 학교 키 허용: gpt-6-luna·임베딩. 음성 모델 4종은 같은 키로 404 |
| `OPENAI_MODEL` | 선택 | 자체설정 | 로컬·Render | — | 기본 `gpt-6-luna`. 텍스트 LIVE 12-22 실측(안전성 14/14). temperature=0은 400 |
| `OPENAI_EMBEDDING_MODEL` | 선택 | 자체설정 | 로컬·Render | — | 기본 `text-embedding-3-small`. Dense small Hit@3 0.733 실측 |
| `OPENAI_VISION_MODEL` | 선택 | 자체설정 | 로컬·Render | 실측대기 | 기본 `gpt-6-luna`. 이미지 입력 지원 미확인(probe dry-run만) |
| `DEEP_AGENT_NOTICE_REVIEW` | 선택 | 자체설정 | 로컬·Render | — | 기본 `true`. 폐업 공지 Deep Agents 교차 검토(키 있을 때만) |
| `LANGSMITH_TRACING` | 선택 | 자체설정 | 로컬·Render | — | 템플릿 `true`(로컬) / render.yaml `false`. 키 없으면 실행 안 됨 |
| `LANGSMITH_API_KEY` | 선택 | 외부발급 | 로컬·Render | — | 기본 ``. smith.langchain.com에서 발급 |
| `LANGSMITH_PROJECT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `langsmith-kch` (12-22 통일) |
| `LANGSMITH_ENDPOINT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `https://api.smith.langchain.com`. SDK가 os.environ에서 읽음 |
| `LANGCHAIN_PROJECT / LANGCHAIN_API_KEY / LANGCHAIN_TRACING_V2 / LANGCHAIN_ENDPOINT` | 선택 | 자체설정·외부발급 | 로컬 | 미연결: SDK 별칭 | 코드는 `LANGSMITH_*`만 읽음. SDK가 읽는 옛 이름 — 쓰려면 같은 값으로(주석 예시) |
| `ANTHROPIC_API_KEY` | 선택 | 외부발급 | 로컬 | 미연결: 제품 미사용 | 일부 스크립트 정리 목록·허용목록에만 등장 |
| `MAX_UPLOAD_BYTES` | 선택 | 자체설정 | 로컬·Render | — | 기본 `10485760`(10MB). JPG/PNG/WEBP/PDF |
| `OCR_ENGINE` | 선택 | 자체설정 | 로컬·Render | 실측대기 | 기본 `auto`(키→Vision→PaddleOCR→rule). Vision 실측 전 |
| `OCR_PADDLE_LANG` | 선택 | 자체설정 | 로컬·Render | 실측대기: 선택 설치 | 기본 `korean`. PaddleOCR는 기본 이미지에 없음 |
| `OCR_MAX_IMAGE_DIM` | 선택 | 자체설정 | 로컬·Render | — | 기본 `2000` |
| `OCR_BLUR_THRESHOLD` | 선택 | 자체설정 | 로컬·Render | — | 기본 `80.0` |
| `OCR_MAX_PDF_PAGES` | 선택 | 자체설정 | 로컬·Render | — | 기본 `20` |
| `OCR_EXTERNAL_CONSENT_REQUIRED` | 선택(운영 유지) | 자체설정 | 로컬·Render | — | 기본 `true`. 외부 Vision 전송 전 동의 — 끄면 안 됨 |
| `OCR_DAILY_CALL_LIMIT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `20`(세션=사용자별 하루) |
| `OCR_MONTHLY_CALL_LIMIT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `100` |
| `OCR_COST_PER_CALL_USD` | 선택 | 자체설정 | 로컬·Render | — | 기본 `0.01`(추정치, 실제 청구 단가 아님) |
| `EVIDENCE_REVALIDATION_INTERVAL_DAYS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `7`(N08 근거 재검증 주기) |
| `RAG_SOURCES_DIR` | 선택 | 자체설정 | 로컬·Render(도커 `/app/data/sources`) | — | 주석 예시 `../data/sources`. Dockerfile이 `/app/data/sources`로 설정 |
| `FIXTURES_DIR` | 선택 | 자체설정 | 로컬·Render(`/app/data/fixtures`) | — | 주석 예시 `../data/fixtures`. render.yaml 값 `/app/data/fixtures` |
| `PERSONAL_SKILL_ROOT` | 선택 | 자체설정 | 로컬 | — | 주석 예시 `../skills`. os.environ 직접 읽기 |
| `TTEDON_PDF_FONT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `` → 번들 NanumGothic. os.environ 직접 읽기 |
| `DATABASE_URL` | 필수·운영 / 선택·로컬 | 외부발급(DB 연결 문자열) | 로컬·Render | — | 기본 `postgresql://kch:kch@localhost:5432/kch`(로컬 예시). 없으면 메모리 |
| `GOOGLE_OAUTH_CLIENT_ID` | 필수·운영 / 선택·로컬 | 외부발급 | 로컬·Render | — | 기본 ``. Google Cloud OAuth 웹 클라이언트. redirect URI 2개(로그인·connectors) |
| `GOOGLE_OAUTH_CLIENT_SECRET` | 필수·운영 / 선택·로컬 | 외부발급 | 로컬·Render | — | 기본 `` |
| `APP_BASE_URL` | 필수·운영 / 선택·로컬 | 자체설정 | 로컬·Render | — | 기본 `http://localhost:8000`(템플릿). 운영은 공개 https origin |
| `AUTH_SUCCESS_REDIRECT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `` → /api/me. 운영은 https 절대 주소 |
| `AUTH_PROVIDER` | 운영용(google) / 선택·로컬(auto) | 자체설정 | 로컬·Render | — | 기본 `auto` · `google` · `stub`. 운영은 google이어야 시작 |
| `STUB_OAUTH_SUBJECT / STUB_OAUTH_EMAIL / STUB_OAUTH_NAME` | 개발용 | 자체설정 | 로컬 | — | 로컬 stub 로그인 기본값(주석 예시) |
| `KAKAO_LOGIN_ENABLED` | 선택 | 자체설정 | 로컬·Render | — | 기본 `false`. 카카오 콘솔 Redirect URI 등록 후 true |
| `KAKAO_CLIENT_SECRET` | 선택 | 외부발급 | 로컬·Render | — | 기본 `` |
| `CONNECTOR_TOKEN_KEY` | 운영용(필수) / 선택·로컬 | 자체생성 | 로컬·Render | — | 기본 ``. 32바이트 이상·OAuth 비밀과 다른 값. 운영 없으면 시작 실패 |
| `CONNECTOR_SUCCESS_REDIRECT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `` → ${APP_BASE_URL}/api/connectors/status |
| `GMAIL_SYNC_MAX_MESSAGES` | 선택 | 자체설정 | 로컬·Render | — | 기본 `20`. Gmail·Calendar·Drive 읽기 전용(같은 Google OAuth 클라이언트) |
| `MCP_MAX_SERVERS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `10` (render.yaml 값 10) |
| `MCP_MAX_RESPONSE_BYTES` | 선택 | 자체설정 | 로컬·Render | — | 기본 `262144`(256KB) |
| `MCP_TIMEOUT_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `10`초 |
| `PENDING_CONFIRMATION_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `600`초(확인 카드) |
| `VAPID_PUBLIC_KEY` | 운영 푸시 켤 때 필수 / 선택·로컬 | 자체생성 | 로컬·Render | — | 기본 ``. `uv run vapid --applicationServerKey` |
| `VAPID_PRIVATE_KEY` | 운영 푸시 켤 때 필수 / 선택·로컬 | 자체생성 | 로컬·Render | — | 기본 ``. `uv run vapid --gen` → private_key.pem. 공개키와 짝 |
| `VAPID_SUBJECT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `mailto:admin@example.com`. 키 있으면 mailto:/https://만 |
| `NTS_SERVICE_KEY` | 선택 | 외부발급 | 로컬·Render | 실측: 실제 응답 확인(12-22) | 기본 ``. 공공데이터포털 국세청 사업자 상태. 없으면 로컬 데모 가짜 명부 |
| `CONSUMER_AGENCY_API_URL` | 선택 | 외부발급 | 로컬·Render | 미신청/실측대기 | 기본 ``. 공공데이터포털 활용신청 후 odcloud URL 전체. 없으면 409 connection_pending |
| `CONSUMER_AGENCY_KEY` | 선택 | 외부발급 | 로컬·Render | — | 기본 ``. 비우면 NTS_SERVICE_KEY 사용 |
| `PUBLIC_DATA_CACHE_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `300`초 |
| `PUBLIC_DATA_CONSUMER_CACHE_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `21600`초(6시간) |
| `PUBLIC_DATA_RATE_LIMIT_PER_MIN` | 선택 | 자체설정 | 로컬·Render | — | 기본 `30` |
| `PUBLIC_DATA_TIMEOUT_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `8`초 |
| `KAKAO_REST_API_KEY` | 선택 | 외부발급 | 로컬·Render | 실측: 장소검색 연결 확인 | 기본 ``. 카카오 로그인 client_id로도 사용. [카카오맵] 사용 설정 ON 필요 |
| `KAKAO_LOCAL_SEARCH_URL` | 선택 | 자체설정 | 로컬·Render | — | 기본 `https://dapi.kakao.com/v2/local/search/keyword.json` |
| `LAW_API_OC` | 선택 | 외부발급 | 로컬·Render | 미신청: eflaw 시행일 법령 본문 | 기본 ``. law.go.kr OC. 12-22 검색은 OK, eflaw는 '공동활용 미신청' → 사본 대체 |
| `SCHEDULER_ENABLED` | 선택 | 자체설정 | 로컬·Render | — | 기본 `false`. Render Cron과 둘 중 하나만 |
| `SCHEDULER_INTERVAL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `300`초 |
| `INTERNAL_TICK_TOKEN` | 운영용(스케줄러 켤 때 필수) / 선택·로컬 | 자체생성 | 로컬·Render | — | 기본 ``. 16자 이상. 없으면 로컬·테스트 허용 |
| `SCHEDULER_PG_LOCK_KEY` | 선택 | 자체설정 | 로컬·Render | — | 기본 `kch-scheduler-tick`(Postgres advisory lock 이름) |
| `PRODUCTION_MODE` | 운영용(true) / 개발용(false) | 자체설정 | 로컬·Render | — | 기본 `false`. true면 시작 시 validate_deployment() |
| `SESSION_COOKIE_SECURE` | 운영용(true) / 개발용(false) | 자체설정 | 로컬·Render | — | 기본 `false`. render.yaml `true` |
| `SESSION_COOKIE_SAMESITE` | 선택 | 자체설정 | 로컬·Render | — | 기본 `lax`. 다른 사이트면 none + Secure + https CORS |
| `CORS_ORIGINS` | 운영용: 정확한 origin / 개발용: localhost | 자체설정 | 로컬·Render | — | 기본 `["http://localhost:3000"]`. 운영에서 `*`·와일드카드 거절. render.yaml 값도 localhost:3000(배포 전 수정) |
| `ALLOW_INCOMPLETE_APPROVAL` | 운영용: false 유지 | 자체설정 | 로컬·Render | — | 기본 `false`. 운영에서 true면 시작 실패 |
| `APPROVAL_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `86400`초(24시간, 정책값). 시험에서만 줄임 |
| `SESSION_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `86400`초 |
| `SESSION_FRESH_TTL_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `600`초 |
| `MAX_SESSIONS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `500` |
| `SESSION_CREATE_LIMIT` | 선택 | 자체설정 | 로컬·Render | — | 기본 `10`. render.yaml `60`(Render 프록시 공유 임시값) |
| `SESSION_CREATE_WINDOW_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `600`초 |
| `TRUSTED_PROXY_HOPS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `0`. HOPS 쓰려면 CIDRS 필요 |
| `TRUSTED_PROXY_CIDRS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `[]`(예: `["10.0.0.0/8"]`) |
| `MAX_REQUESTS_PER_SESSION` | 선택 | 자체설정 | 로컬·Render | — | 기본 `30` |
| `MAX_TOKENS_PER_SESSION` | 선택 | 자체설정 | 로컬·Render | — | 기본 `200000` |
| `STUB_STEP_DELAY_S` | 개발용 | 자체설정 | 로컬 | — | 주석 예시 `0.4`. 테스트·브라우저 검증에서만 조정 |
| `LIVE_PRICE_PER_MTOK` | LIVE 평가 실행 시 필수 | 자체설정 | 로컬 | — | 기본 ``. "입력,출력" USD/1M tokens — gpt-6-luna 학원 안내 단가 `0.10,0.50` |
| `VOICE_PROVIDER` | 선택 | 자체설정 | 로컬·Render | — | 기본 `auto`: 로컬(faster-whisper+MeloTTS 둘 다 설치) → OpenAI 키 → stub. `local`·`openai`·`stub` |
| `VOICE_STT_MODEL` | 선택 | 자체설정 | 로컬·Render | 실측대기: OpenAI 음성 404 | 기본 `gpt-4o-mini-transcribe` |
| `VOICE_TTS_MODEL` | 선택 | 자체설정 | 로컬·Render | 실측대기: OpenAI 음성 404 | 기본 `gpt-4o-mini-tts` |
| `VOICE_TTS_VOICE` | 선택 | 자체설정 | 로컬·Render | 실측대기 | 기본 `alloy`(목소리 4종 기본값) |
| `VOICE_MAX_UPLOAD_BYTES` | 선택 | 자체설정 | 로컬·Render | — | 기본 `10485760`(10MB). wav·mp3·m4a·webm·ogg |
| `VOICE_MAX_REQUESTS_PER_HOUR` | 선택 | 자체설정 | 로컬·Render | — | 기본 `60`. 넘으면 429 voice_budget_exceeded |
| `VOICE_LOCAL_STT_MODEL` | 선택 | 자체설정 | 로컬·Render | 실측: small CPU 성공 | 기본 `small`(tiny·base·small·medium). 실측 CER 0.1195·1.17~1.33초/발화·RSS 782.5MB |
| `VOICE_LOCAL_DEVICE` | 선택 | 자체설정 | 로컬 | 실측대기: GPU(cuda) | 기본 `cpu`(int8). cuda는 float16·NVIDIA CUDA+torch 필요 |
| `VOICE_TIMEOUT_S` | 선택 | 자체설정 | 로컬·Render | — | 기본 `60`초 |
| `VOICE_MODEL_CACHE` | 선택 | 자체설정 | 로컬 | — | 기본 `` → OS 캐시(Windows `%LOCALAPPDATA%\ttedon-voice`). os.environ 직접 읽기. `whisper/`·`melo/`·`silero/`·`openvoice/` |
| `VOICE_VAD_BACKEND` | 선택 | 자체설정 | 로컬 | 실측: Silero 성공 · 게이트 배선 | 기본 `auto` · `energy` · `silero`. os.environ 직접 읽기. `analyze_auto`가 transcribe VAD 게이트(`vad.gate`)와 실측 경로에 쓰임 |
| `VOICE_VAD_GATE` | 선택 | 자체설정 | 로컬·Render | 실측: 게이트 성공 | 기본 `auto`(Silero 실제 판정 때만) · `true`(음량 VAD 폴백까지) · `false`(끔). WAV(PCM16)만 판정, 무음은 stt 호출·한도 차감 없이 `transcript=""`+`vad` |
| `VOICE_LLM_ENABLED` | 선택 | 자체설정 | 로컬·Render | 가짜 모델 전수 검증 · 실제 호출 BLOCKED(키) | 기본 `auto`(`OPENAI_API_KEY` 있고 `VOICE_PROVIDER != stub`이면 Luna) · `true` · `false`. `voice/luna.py` — 읽기 전용 컨텍스트·history·반복 방지·V5-13·실패 시 규칙 폴백·temperature 없음 |
| `VOICE_OPENVOICE_REFERENCE` | 선택 | 자체설정 | 로컬 | 미연결: 제품 경로 호출 없음 | 주석 예시. 기준 음성 wav + `<파일>.consent.json` 필요 |
| `VOICE_OPENVOICE_CHECKPOINTS` | 선택 | 자체설정 | 로컬 | 미연결: 제품 경로 호출 없음 | 주석 예시. `checkpoints_v2/converter`(`config.json`·`checkpoint.pth`·`ses/ko.pth`) |
| `MELO_CACHE_DIR` | 개발용 | 자체설정 | 로컬 | 미연결 | `voice_local_setup.py`가 모델 로드 중에만 잠시 넣는 내부 값. MeloTTS는 HF 캐시(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`)를 씀 — 캐시 위치를 옮기지 못함 |
| `AGENT_CHAT_MAX_REQUESTS_PER_HOUR` | 선택 | 자체설정 | 로컬·Render | — | 기본 `120` |
| `AGENT_CHAT_MAX_TOKENS_PER_HOUR` | 선택 | 자체설정 | 로컬·Render | — | 기본 `60000` |
| `AGENT_CHAT_MAX_MESSAGE_CHARS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `2000` |
| `SERVICE_DAILY_LLM_CALLS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `2000`(0=끔, 늘리는 건 PM 승인) |
| `SERVICE_DAILY_LLM_TOKENS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `2000000` |
| `SERVICE_DAILY_VOICE_CALLS` | 선택 | 자체설정 | 로컬·Render | — | 기본 `500` |
| `TEST_DATABASE_URL` | 개발용 | 자체생성 | 로컬·CI | — | 주석 예시. 테스트 전용 Postgres(운영 DB 금지). 비우면 PG 테스트 skip |
| `RUNNER_DATABASE_URL` | 개발용 | 자체생성 | 로컬·CI | — | 주석 예시. stub_pack_runner 재시작 픽스처용(RUNNER 우선, 없으면 TEST) |
| `CLOCK_FILE / CHROMIUM / CHROMIUM_PATH / CHROME / NODE_PATH / AXE / API_URL / UI_URL / OUT / U05_SHOTS / WIDTHS / SCALE / SMALL / TEXT / ONLY / API / WEB / QA_API / QA_WEB / QA_BUNDLED_CHROMIUM` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | frontend/e2e·docs/pm/qa/pr22·ui_safety_browser — 앱은 읽지 않음. 주석 예시 |
| `EVAL_BROWSER_LIBS / LD_LIBRARY_PATH / PLAYWRIGHT_BROWSERS_PATH` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | 브라우저 라이브러리 경로 — 주석 예시 |
| `EVAL_DATABASE_URL / EVAL_STEP_DELAY_S / PM_EVAL_OUTBOUND_LOG` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | docs/pm 평가 도구 — 주석 예시 |
| `PM_EVIDENCE_TOKEN / PM_EVIDENCE_URL` | 개발용 | 자체생성 | 로컬 | QA 스크립트 전용 | docs/pm/evidence_verifier.py — 주석 예시 |
| `REPLAY_ROOT / REPLAY_FORCE_WRITER_FAILURE` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | docs/pm/qa/regression-62 — 주석 예시 |
| `KCH_POSTGRES_ACCEPTANCE_ADAPTER / KCH_REQUIRE_POSTGRES_ACCEPTANCE / KCH_TEST_POSTGRES_DSN` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | docs/pm/qa/postgres — 주석 예시 |
| `CODE_SHA / FONT_DIR / IMG_DIR` | 개발용 | 자체설정 | 로컬 | QA 스크립트 전용 | docs/submission/manual/build_manual.py — 주석 예시 |
| `LOCALAPPDATA / XDG_CACHE_HOME / PYTHONUTF8 / HOME / PATH / SYSTEMROOT` | 개발용(OS 제공) | 자체설정 | 로컬 | — | 사용자 설정 아님 — OS 환경변수. `VOICE_MODEL_CACHE` 기본 경로·pytest 한글 출력에 쓰임 |
rows: 106

### `.env.example` 활성/주석 규칙

- **활성 89줄** = `Settings` 89필드 중 6개(`RAG_SOURCES_DIR`·`FIXTURES_DIR`·`STUB_OAUTH_SUBJECT`·`STUB_OAUTH_EMAIL`·`STUB_OAUTH_NAME`·`STUB_STEP_DELAY_S`)를 뺀 83개 + `Settings`가 아닌 활성 6개(`ANTHROPIC_API_KEY`·`LANGSMITH_ENDPOINT`·`LIVE_PRICE_PER_MTOK`·`TTEDON_PDF_FONT`·`VOICE_MODEL_CACHE`·`VOICE_VAD_BACKEND`).
- **주석 예시** = 위 6개(운영에서 비워 두면 위험한 경로·stub 값) + SDK 별칭(`LANGCHAIN_*`) + OpenVoice·MELO_CACHE_DIR·테스트 DB·QA 스크립트·OS 환경변수.
- 비밀스러운 이름의 키(`_KEY`·`_SECRET`·`_TOKEN`·`_OC`)는 템플릿에서 **전부 빈칸**이다(테스트로 강제). 실제 키처럼 생긴 문자열(`sk-…`, `lsv2_…`, `AIza…` 등) 0건 검사.
- `.env`·`.env.local`은 `.gitignore`가 무시(`.env.*` 중 `!.env.example`) — 커밋 0 검사 완료.

### RC5에서 고친 코드 ↔ 환경변수 불일치

| # | 불일치(수정 전) | 최소 수정 | 회귀 테스트 |
|---|---|---|---|
| 1 | `.env`에 적은 `VOICE_MODEL_CACHE`·`VOICE_VAD_BACKEND`·`VOICE_OPENVOICE_REFERENCE/CHECKPOINTS`·`TTEDON_PDF_FONT`·`PERSONAL_SKILL_ROOT`·`MELO_CACHE_DIR`·`LIVE_PRICE_PER_MTOK`·`LANGSMITH_ENDPOINT`·`LANGCHAIN_*` 별칭·`LAW_API_OC`(CLI)는 `os.environ`을 직접 읽어 **`.env`에 적어도 앱에 보이지 않았다**. (`Settings`는 `.env`를 자기 필드로만 읽고 프로세스 환경에 쓰지 않음 — `main.py` 주석에도 "`.env` 값은 설정 객체에만 들어온다") | `app/config.py` `load_env_file()` + `app/__init__.py`가 import 시 호출. python-dotenv `override=False`·`utf-8-sig`(Windows 메모장 BOM 허용). 이미 있는 환경변수(빈 문자열 포함)는 덮지 않음 → QA가 키를 비워 두는 기존 동작 보존 | `test_env_example_contract.py::test_load_env_file_bridges_dotenv_into_environ_without_override` · `test_load_env_file_is_noop_when_missing` · `test_app_package_import_bridges_env_file` |
| 2 | `VOICE_PROVIDER=auto`(기본)가 `OPENAI_API_KEY`가 있으면 무조건 OpenAI를 골라, **학교 키(음성 모델 404)** 환경에서 무료 로컬(faster-whisper+MeloTTS)이 설치돼 있어도 쓰이지 않았다 | `voice/provider.py` `make_voice_provider()`: `auto`는 로컬 STT·TTS가 **둘 다** 설치돼 있으면 로컬 → OpenAI 키 → stub. `local`·`openai`·`stub` 명시 선택은 그대로 | `test_voice_provider_policy.py`(8건): auto 로컬 우선(키 있어도) · 로컬 없을 때 OpenAI→stub · 명시 선택 불변 · 한쪽만 설치면 auto는 로컬 안 고름 |
| 3 | 화면 연속 대화가 서버 STT **502/503에서 브라우저 Web Speech로 넘어가지 않았다**. stub(키 없는 시험 모드) 전사만 브라우저로 전환하고, 실제 학교 키 404(502 `stt_failed`)·로컬 미설치(503 `voice_local_unavailable`)는 재시도 후 안내하고 대화를 끝냈다 — 서버 오류 계약(`voice/errors.py`: 502 "2회 재시도 후 브라우저 음성/글", 503 "바로 브라우저 음성/글", `recover: browser_voice`)과 불일치 | `frontend/lib/voice-agent.ts` `sttFailureAction(status, errors, canBrowser)` 추가 + `voice-conversation.tsx` `turn()` catch에서 `"browser"`면 `cleanupServerAudio()` 후 `startBrowser()`(기존 stub 경로와 같은 안내·전환). 502는 `MAX_CONSECUTIVE_ERRORS`(2)회 초과 시·503은 즉시·브라우저 인식 없는 브라우저는 기존 종료 안내·429/401은 전환 안 함 | `frontend/lib/voice-agent.test.ts` "STT 502 retries twice then falls back to browser speech; 503 falls back at once" |
| 4 | `LocalVoiceProvider`가 `VOICE_LOCAL_DEVICE=cuda`여도 `compute_type="int8"` 고정 — `adapters.py` 문서("GPU는 device=cuda·compute_type=float16")와 불일치 | `voice/local_provider.py`: `compute_type` 기본 `None` → `cuda`면 `float16`, 그 외 `int8` | `test_voice_provider_policy.py::test_local_provider_compute_type_follows_device` |

---

## ② 음성 6종 실제 연결 상태표 · 모델 경로 · 설치/실행 · 무료 기본/폴백 정책

> 실제 소리 품질·실기기 청취는 실측대기 항목이 있다. "실측"은 2026-12-22 `voice-35-final-verification-report.md`(PR #109)에서 실제로 실행해 확인한 값만 적었다. 상세 저장소 문서: `docs/voice/VOICE_6_SETUP.md`.

### ②-1. 상태표

| # | 기술 | 역할 | 연결 상태 | 코드 경로 | 환경변수 | 모델 · 캐시 경로 | 12-22 실측 |
|---|---|---|---|---|---|---|---|
| 1 | **faster-whisper** | STT (한국어 음성 → 글) | **연결됨**(선택 설치 시) | `voice/adapters.py` `FasterWhisperAdapter` · `voice/local_provider.py` `LocalVoiceProvider.transcribe` · `api/voice.py` `POST /api/voice/transcribe` · `POST /api/voice/transcribe/partial`(로컬일 때만) | `VOICE_PROVIDER=local` 또는 `auto`(로컬 패키지 있으면 자동) · `VOICE_LOCAL_STT_MODEL=small` · `VOICE_LOCAL_DEVICE=cpu` · `VOICE_TIMEOUT_S=60` · `VOICE_MODEL_CACHE` | `<VOICE_MODEL_CACHE>/whisper` (HF `Systran/faster-whisper-*` 계열, 처음 ≈0.5GB). 비우면 Windows `%LOCALAPPDATA%\ttedon-voice\whisper` · macOS `~/Library/Caches/ttedon-voice/whisper` · Linux `~/.cache/ttedon-voice/whisper` | **성공**: `faster-whisper 1.2.1` small·CPU int8·ko·vad_filter=True·beam 1 → 평균 CER **0.1195**, 워밍 전사 **1.17–1.33초/발화**, 피크 RSS **782.5MB**. `av>=11,<19` 고정(av 19는 TypeError로 전 음성 502). API 경유 CER 0.0(1.54s) · 부분 인식 1,275ms |
| 2 | **MeloTTS KR** | TTS (한국어 글 → 음성) | **부분** — 설치·모델 로드 성공, 합성은 실측대기(2GB 컨테이너 OOM) | `voice/adapters.py` `MeloTTSAdapter` · `LocalVoiceProvider.synthesize` · 말하기 방식 → `LOCAL_SPEEDS`(careful 0.9·calm 0.97·bright 1.05·relief 0.97) | `VOICE_PROVIDER=local`/`auto` · `VOICE_LOCAL_DEVICE=cpu`(GPU `cuda`, RAM 4GB+) | 모델: HF **`myshell-ai/MeloTTS-Korean`**(+ 한국어 BERT `kykim/bert-kor-base`)을 `hf_hub_download`로 받아 **HF 캐시**(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`, 기본 `~/.cache/huggingface/hub`). `VOICE_MODEL_CACHE/melo`는 설정 스크립트가 `MELO_CACHE_DIR`로 잠시 지정하지만 **MeloTTS가 읽지 않아** 캐시 위치를 옮기지 못함(`미연결`) | 모델 로드 **3.19초**(RSS 1,290MB) 성공. 합성 시 BERT 할당 실패(exit 134, `RLIMIT_DATA` 2GB) → **TTFA·한국어 TTS CER 실측대기(RAM 4GB+ PC)**. 말하기 방식 무시 버그는 #109 수정 |
| 3 | **Silero VAD** | 발화/비발화 구간 판단 (STT 아님) | **연결됨(선택 설치 시)** — `/api/voice/transcribe` stt 앞 VAD 게이트(`VOICE_VAD_GATE`)로 배선 | `voice/adapters.py` `SileroVadAdapter` · `voice/vad.py` `analyze_auto`·`gate` · `api/voice.py` `transcribe`(무음 `no_speech` → `transcript=""`+`vad` 기록, stt·한도 차감 없음) · `capabilities` `vad.gate` | `VOICE_VAD_BACKEND=auto`(기본)·`energy`·`silero` · **`VOICE_VAD_GATE=auto`**·`true`·`false` · 선택 설치 `silero-vad` | `silero-vad` 패키지 `load_silero_vad()` 기본 로더. 별도 경로 설정 없음(설정 스크립트는 `<cache>/silero` 폴더만 생성) | **실측(게이트 경유)**: 실제 한국어 발화 **0.9999** → 전사 통과(5,939ms) / 무음 600ms **0.039** → `no_speech`·`skipped_stt=true` 85ms(워밍 82ms) · 피크 RSS 280.7MB. ※ WAV만 판정(webm·ogg·mp4는 통과). 대화 화면 VAD는 `frontend/lib/voice-agent.ts` 음량 상태 기계 |
| 4 | **Web Speech API** | 브라우저 fallback (STT `SpeechRecognition` · TTS `speechSynthesis`) | **연결됨**(무료 브라우저 대체 경로) | `frontend/lib/browser-voice.ts`(`listenOnce`·`speakBrowser`·`pickEngines`·`koreanVoices`) · `lib/voice-play.ts` `playSpeech` · `components/voice-conversation.tsx`(`startBrowser`·`browserLoop`, STT 502/503 → 전환) · `lib/voice-agent.ts` `sttFailureAction` · `components/browser-voice-settings.tsx`(엔진 자동/브라우저/서버·한국어 목소리 미리 듣기) | env 없음(브라우저 기능). 기기별 설정 `localStorage` `td.voice.browser`(`{name, pref: auto｜browser｜server}`) | OS·브라우저에 설치된 한국어 목소리만(`ko-*` 필터, 기기 안 우선). 없는 목소리를 강제하지 않음 | API 존재·화면 로직·목 OS 음성 주입으로 전이·중복 방지·되읽기 실측. 헤드리스 컨테이너는 OS 한국어 목소리 0개(`getVoices().length=0`, `speak()` 즉시 `synthesis-failed`) → **실제 소리 청취는 실기기 대기**. ※ `SpeechRecognition`은 브라우저 제조사 서버(예: Chrome→Google)를 거칠 수 있어 화면에 안내 표시 |
| 5 | **OpenVoice V2** | 선택적 목소리(톤) 변환 후보 | **선택적 후보 · 제품 경로 미연결** — 어댑터·동의 게이트 구현(Mock 테스트만), API·Provider·Streaming 어디서도 호출 안 함 | `voice/adapters.py` `OpenVoiceAdapter`(`VoiceConversionAdapter.convert`) · `adapter_catalog()`에 `voice_conversion`·`candidate: true` 상태 노출. `convert()` 호출부는 테스트뿐 | `VOICE_OPENVOICE_REFERENCE`(기준 음성 wav) · `VOICE_OPENVOICE_CHECKPOINTS`(체크포인트 폴더). 기준 음성 옆 `<파일>.consent.json`에 `{"consent": true, "source": "self_recorded"｜"licensed"}` | 예: `checkpoints_v2/converter`(`config.json`·`checkpoint.pth`·`ses/ko.pth`). `requirements-voice-local.txt`의 OpenVoice 설치는 **주석**(선택). torch 필요 | 미설치·체크포인트 없음·동의 없음 → `available=false`, `voice_consent_required`/`tts_adapter_unavailable`. 가짜 `openvoice` 모듈 단위 테스트만 통과(**실제 모델 변환 미검증**) |
| 6 | **GPT-6 Luna** | 음성 대화의 AI 응답 | **연결됨(키 있을 때)** — `VOICE_LLM_ENABLED=auto`이면 `OPENAI_API_KEY` 있고 `VOICE_PROVIDER != stub`일 때 Luna, 실패 시 규칙 폴백 | `voice/luna.py`(`decision·complete·make_chat_model`, LangSmith `voice_luna_chat` Run, temperature 없음) · `assistant.py` `_llm_reply`(읽기 전용 컨텍스트: 이용권·환불·차용·알림·공지 사건·맡긴 일 · 이전 대화 3턴 · 반복 방지 · `unsafe_claim` 차단) · `streaming.py` `done.llm` · 응답 `llm{used,fallback,reason,model,tokens,latency_ms,traced}`. 그 밖의 Luna 사용처는 그대로(분류·Personal 판단·요청서·goals·OCR·임베딩) | `OPENAI_API_KEY` · `OPENAI_MODEL=gpt-6-luna` · **`VOICE_LLM_ENABLED=auto`**·`true`·`false` · `OPENAI_EMBEDDING_MODEL` · `OPENAI_VISION_MODEL` · `DEEP_AGENT_NOTICE_REVIEW` | OpenAI API. 학원 키 허용 `gpt-6-luna`(temperature=0은 400 → 보내지 않음). 음성 모델 4종은 같은 키로 404 | **가짜 모델 전수 검증**(정책·컨텍스트·history·반복 방지·V5-13·실행 주장 차단·실패 폴백·temperature 없음·LangSmith config). **실제 Luna 호출·Run ID는 `BLOCKED (실제 OPENAI_API_KEY 필요)`** |

**상태 요약(12-22 후속)**: 연결됨 4(faster-whisper, Web Speech API, Silero VAD 게이트, GPT-6 Luna 음성 대화 — Luna 실제 호출은 키 없어 BLOCKED) · 부분 1(MeloTTS KR 합성 실측대기) · 선택적 후보·제품 미연결 1(OpenVoice V2).

### ②-2. 무료 기본 / 폴백 정책 (코드 그대로)

**서버 Provider 선택 — `app/voice/provider.py` `make_voice_provider()`**

| `VOICE_PROVIDER` | 선택 순서 | 비고 |
|---|---|---|
| `auto` (기본, `.env.example` 값) | **로컬 오픈소스(faster-whisper + MeloTTS 둘 다 설치됨) → OpenAI(`OPENAI_API_KEY`) → stub** | 학교 키처럼 음성 모델이 404인 키여도 로컬 패키지가 있으면 **무료 로컬을 먼저** 쓴다(RC5 수정) |
| `local` | `LocalVoiceProvider`만 | 패키지가 없으면 어디서든 503 `voice_local_unavailable` → 화면이 브라우저 음성으로 |
| `openai` | `OpenAIVoiceProvider` | 키 없으면 stub(운영은 503 `voice_not_configured`). 실패는 502 `stt_failed`/`tts_failed` — 가짜 전사·무음으로 대체하지 않는다 |
| `stub` | `StubVoiceProvider` | 로컬·테스트용. 운영(https 쿠키 또는 `PRODUCTION_MODE=true`)에서는 503 `voice_not_configured` |

**화면 폴백 — 서버 → 브라우저 Web Speech → 글**

| 경로 | 1순위 | 2순위(자동) | 3순위 | 코드 |
|---|---|---|---|---|
| 말하기(TTS): 첫 만남·브리핑·미리 듣기·답변 듣기 | 서버 `/api/voice/briefing` 실제 오디오 | 서버 실패(키 없음·404·**502**·**503**) → 브라우저 `speechSynthesis` | 글만 | `frontend/lib/voice-play.ts` `playSpeech()` · `lib/voice.ts` `speechOutcome()` |
| 듣기(STT): 연속 대화(`VoiceConversation`) | 서버 `POST /api/voice/transcribe` | **502 `stt_failed` → 2회 재시도 후** 브라우저 `SpeechRecognition`(Web Speech) / **503 `voice_local_unavailable`·`voice_not_configured` → 바로** 브라우저 인식 / stub(키 없는 시험 모드) 전사도 브라우저 인식 | 브라우저 인식이 없으면(파이어폭스 등) 안내 후 글 입력 | `voice-conversation.tsx` `turn()` · `lib/voice-agent.ts` `sttFailureAction()` |
| 스트리밍 답변 `POST /api/agent/chat/stream` | 서버 문장별 audio 청크 | stub·TTS 실패 → audio 없음 → `playSpeech`(브라우저 목소리) | 글 | `voice/streaming.py` · `voice-conversation.tsx` `answerStreaming()` |
| 능동 안내 카드 | 버튼을 눌렀을 때만 `playSpeech` | 브라우저 목소리 | 글 | `components/proactive-voice.tsx` |
| 단발 마이크 버튼(`agent/page.tsx`) | 서버 `/api/voice/transcribe` | 없음 — 오류 안내 후 글로 입력 | 글 | 남은 개선(브라우저 인식 자동 전환 없음) |

- 서버 오류 계약(`app/voice/errors.py`): `stt_failed`·`tts_failed` 502(retryable, recover `retry`·`browser_voice`·`text`) · `voice_local_unavailable`·`voice_not_configured` 503(non-retryable, recover `browser_voice`·`text`) · `voice_budget_exceeded` 429(브라우저로 넘기지 않고 한도 안내).
- **학교 키 404 시나리오**: ① 로컬 패키지가 있으면 `auto`가 로컬 선택(free) ② 없으면 OpenAI 502 → 연속 대화는 2회 재시도 뒤 브라우저 `SpeechRecognition` 전환 ③ TTS는 `playSpeech`가 브라우저 `speechSynthesis`로 ④ 둘 다 없으면 글.
- 개인정보: 요약 모드 `filter_for_speech`(금액 → "금액", 이름 → "고객님", 연락처 마스킹). 자동 재생 없음(버튼에서만). 음성으로 승인·발송·결제 불가(확인 카드·차단만).

### ②-3. 필요한 환경변수 (`.env.example` 8절과 같은 값)

| env | 기본값 | 설명 |
|---|---|---|
| `VOICE_PROVIDER` | `auto` | `auto` · `openai` · `local` · `stub` (위 정책) |
| `VOICE_STT_MODEL` · `VOICE_TTS_MODEL` · `VOICE_TTS_VOICE` | `gpt-4o-mini-transcribe` · `gpt-4o-mini-tts` · `alloy` | OpenAI 음성 모델(학교 키 404 → 실측대기) |
| `VOICE_MAX_UPLOAD_BYTES` · `VOICE_TIMEOUT_S` | `10485760` · `60` | 업로드 상한 · 호출 시간제한(초) |
| `VOICE_MAX_REQUESTS_PER_HOUR` · `AGENT_CHAT_MAX_*` · `SERVICE_DAILY_*` | `60` · `120/60000/2000` · `2000/2000000/500` | 세션·대화·서비스 전체 한도 |
| `VOICE_LOCAL_STT_MODEL` · `VOICE_LOCAL_DEVICE` | `small` · `cpu` | 로컬 STT 모델(tiny·base·small·medium) · 장치(cpu=int8, cuda=float16) |
| `VOICE_MODEL_CACHE` | 빈칸(OS 캐시 폴더) | 로컬 모델 캐시 루트. `whisper/`·`melo/`·`silero/`·`openvoice/` |
| `VOICE_VAD_BACKEND` | `auto` | `auto`(Silero 있으면 Silero) · `energy` · `silero` |
| `VOICE_VAD_GATE` | `auto` | `/api/voice/transcribe` stt 앞 VAD 게이트: `auto`(Silero 실제 판정 때만) · `true`(음량 VAD 폴백까지) · `false`(끔) |
| `VOICE_LLM_ENABLED` | `auto` | 음성·텍스트 대화 Luna: `auto`(키 있고 `VOICE_PROVIDER != stub`) · `true`(키 있으면) · `false`(항상 규칙) |
| `VOICE_OPENVOICE_REFERENCE` · `VOICE_OPENVOICE_CHECKPOINTS` | 주석 예시 | OpenVoice V2 후보 — 동의 음성·체크포인트 있을 때만(제품 미연결) |
| `MELO_CACHE_DIR` | (설정 불필요) | `voice_local_setup.py` 내부 값. MeloTTS가 읽지 않아 캐시 위치를 못 바꿈(`미연결`) |
| `LIVE_PRICE_PER_MTOK` | 빈칸 | LIVE 평가 단가 `"입력,출력"` USD/1M tokens — gpt-6-luna 학원 안내 단가 `0.10,0.50` |

### ②-4. 설치 · 실행 명령

**A. 브라우저 음성(Web Speech) — 설치 0, 기본 대체 경로**

```powershell
# Windows PowerShell
cd backend; uv sync; uv run uvicorn app.main:app --port 8000        # 터미널 1 (VOICE_PROVIDER=auto, 키 없으면 stub → 화면이 브라우저 음성)
cd ..\frontend; npm ci; $env:NEXT_PUBLIC_API_URL="http://localhost:8000"; npm run dev   # 터미널 2 → http://localhost:3000
# Chrome/Edge에서 설정 → "이 기기에 있는 목소리": 엔진(자동/브라우저/서버)과 한국어 목소리 선택
```

**B. 로컬 오픈소스(faster-whisper + MeloTTS + Silero VAD 선택) — 무료·외부 전송 없음**

```powershell
cd backend
uv pip install -r requirements-voice-local.txt      # faster-whisper>=1.1 · av>=11,<19 · MeloTTS(git+https → git for Windows 필요)
uv pip install silero-vad                            # 선택: 없으면 음량 VAD로 자동 대체
powershell -ExecutionPolicy Bypass -File scripts\voice_local_setup.ps1            # 설치 확인 + 모델 캐시 다운로드 + voice_local_check
powershell -ExecutionPolicy Bypass -File scripts\voice_local_setup.ps1 -CheckOnly # 상태만(패키지 없으면 종료 코드 2)
uv run python scripts\voice_local_setup.py --print-commands                        # 명령만 출력
# .env 에 VOICE_PROVIDER=auto(로컬 패키지가 있으면 자동 로컬) 또는 local
uv run uvicorn app.main:app --port 8000
uv run python scripts\voice_local_check.py --out ..\docs\pm\runs\voice_local      # CER·숫자/날짜 일치·지연·메모리 기록
```

```bash
# macOS·Linux
cd backend
bash scripts/voice_local_setup.sh                    # requirements 설치 + --download + voice_local_check
VOICE_PROVIDER=local uv run uvicorn app.main:app
uv run python scripts/voice_quality_check.py --out ../docs/pm/runs/voice_quality.json   # 실서버 지연 하네스(오디오 0개면 종료 코드 3)
```

- `VOICE_MODEL_CACHE`: Windows 기본 `%LOCALAPPDATA%\ttedon-voice`(경로 260자 제한을 피해 `C:\ttedon-voice`처럼 짧게), macOS `~/Library/Caches/ttedon-voice`, Linux `~/.cache/ttedon-voice`.
- MeloTTS 모델은 HF 캐시(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`)에 내려받는다. 오프라인 재사용이 필요하면 그 경로를 고정한다.
- Windows: `git+https` 설치를 위해 git for Windows 필요, 한글 pytest 출력은 `$env:PYTHONUTF8="1"`.
- Render(운영) 이미지에는 로컬 패키지가 들어가지 않는다(`uv.lock` 미포함). 운영에서 로컬 음성은 브라우저 Web Speech가 대체한다.

**C. 점검 API**

```bash
curl -sS -b jar.txt https://<배포 주소>/api/voice/capabilities
# → provider{name, available, adapters[…faster-whisper/melotts-kr/openvoice-v2/silero-vad 상태]} · fallback_plan · vad · limits
```

---

## ③ 기존 `.env`를 덮어쓰지 않고 빠진 키만 안전하게 추가하는 Windows PowerShell 스크립트

**한 번 복붙** — 아래 코드 블록 전체를 PowerShell 창에 붙여넣고 Enter. 첫 3줄(`$Root` 경로·`$WhatIf`)만 본인 환경에 맞게 고친다.

동작:
1. `$Root\.env.example`의 **활성** `KEY=VALUE`만 템플릿으로 읽는다(주석 줄 제외 → 87키).
2. `$Root\.env`의 기존 줄을 **그대로 둔다**(값·주석·순서·빈 줄 유지). 활성 대입(`KEY=`)과 주석 대입(`# KEY=`)은 "이미 있는 키"로 본다.
3. 템플릿에만 있는 키(빠진 키)만 원본 끝에 `# ── 자동 추가 … ──` 머리말과 함께 덧붙인다. 값은 `.env.example`의 기본값(비밀은 빈칸).
4. 쓰기 전에 같은 폴더에 `.env.bak-YYYYMMDD-HHMMSS`로 **백업**하고, UTF-8 **BOM 없음**으로 저장한다.
5. 추가한 키 이름만 출력한다(값은 출력하지 않음). `$WhatIf = $true`면 파일을 쓰지 않고 미리 보기만.
6. `.env`가 아예 없으면 `.env.example`을 복사해 새로 만든다(값 채우기는 직접).

```powershell
# ════════════════════════════════════════════════════════════════════════════════
# 떼돈 .env — 빠진 키만 안전하게 추가 (기존 값·주석·순서 그대로, 덮어쓰지 않음)
# ════════════════════════════════════════════════════════════════════════════════
$Root    = "C:\dev\langsmith-kch"   # ← 본인 레포 루트 (이 폴더에 .env.example · .env)
$EnvPath = Join-Path $Root ".env"
$Example = Join-Path $Root ".env.example"
$WhatIf  = $false                   # true로 바꾸면 파일을 쓰지 않고 추가될 키만 미리 보기

if (-not (Test-Path -LiteralPath $Example)) {
    Write-Host "ERROR: .env.example 없음 → $Example (레포 루트 경로를 확인하세요)"
} elseif (-not (Test-Path -LiteralPath $EnvPath)) {
    Copy-Item -LiteralPath $Example -Destination $EnvPath
    Write-Host "새 .env를 .env.example에서 만들었어요. 빈칸(API 키·토큰)은 직접 채우세요: $EnvPath"
} else {
    # 1) .env.example의 활성 대입(KEY=VALUE)만 템플릿으로 읽는다 (주석 줄 제외)
    $template = [ordered]@{}
    foreach ($line in [System.IO.File]::ReadAllLines($Example, [System.Text.Encoding]::UTF8)) {
        if ($line -match '^([A-Z][A-Z0-9_]+)=(.*)$') {
            if (-not $template.Contains($matches[1])) { $template[$matches[1]] = $line }
        }
    }
    # 2) 기존 .env에서 이미 있는 키 (활성 KEY= · 주석 # KEY= 모두 "있는 키"로 보고 건드리지 않는다)
    $raw   = [System.IO.File]::ReadAllText($EnvPath, [System.Text.Encoding]::UTF8)
    $lines = @($raw -split "\r?\n")
    $existing = @{}
    $commented = @{}
    foreach ($line in $lines) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') { $existing[$matches[1]] = $true }
        elseif ($line -match '^\s*#\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') { $existing[$matches[1]] = $true; $commented[$matches[1]] = $true }
    }
    # 3) 빠진 키만 순서대로 모은다
    $missing = New-Object System.Collections.Generic.List[string]
    foreach ($key in $template.Keys) {
        if (-not $existing.ContainsKey($key)) { $missing.Add($template[$key]) }
    }
    $names = ($missing | ForEach-Object { ($_ -split '=', 2)[0] }) -join ", "
    if ($missing.Count -eq 0) {
        Write-Host ".env에 빠진 키가 없어요. (템플릿 활성 키 $($template.Count)개 모두 있음) — 아무것도 바꾸지 않았어요."
    } else {
        Write-Host "추가할 빠진 키 $($missing.Count)개: $names"
        if ($WhatIf) {
            Write-Host "(WhatIf=true — 파일은 쓰지 않았어요)"
        } else {
            $stamp  = Get-Date -Format "yyyyMMdd-HHmmss"
            $backup = "$EnvPath.bak-$stamp"
            Copy-Item -LiteralPath $EnvPath -Destination $backup
            $header = "# ── 자동 추가: .env.example에 있던 빠진 키 ($stamp) ──"
            $text = (($lines -join "`r`n").TrimEnd()) + "`r`n`r`n" + $header + "`r`n" + ($missing -join "`r`n") + "`r`n"
            [System.IO.File]::WriteAllText($EnvPath, $text, (New-Object System.Text.UTF8Encoding($false)))
            Write-Host "완료: $($missing.Count)개 추가 · 원본은 그대로 · 백업 $backup"
            Write-Host "※ 빈 값으로 추가된 키(API 키·토큰 등)는 직접 채우세요. 주석(# KEY=)으로 둔 키는 건드리지 않았어요."
        }
    }
}
```

- 다시 실행해도 안전(멱등): 이미 추가된 키는 활성 대입으로 보이므로 두 번 덧붙지 않는다.
- `.env.example`의 **주석 예시**(`RAG_SOURCES_DIR`·`FIXTURES_DIR`·`PERSONAL_SKILL_ROOT`·`STUB_OAUTH_*`·`STUB_STEP_DELAY_S`·`VOICE_OPENVOICE_*`·QA 전용)는 템플릿에 활성 대입이 없으므로 자동 추가 대상이 아니다. 필요할 때만 주석을 풀어 직접 적는다.
- macOS·Linux는 같은 규칙으로 `.env` 끝에 `.env.example`의 빠진 활성 키를 덧붙이면 된다(예: `comm -23 <(grep -E '^[A-Z][A-Z0-9_]+=' .env.example | cut -d= -f1 | sort -u) <(grep -E '^[[:space:]]*#?[[:space:]]*[A-Za-z_][A-Za-z0-9_]*=' .env | sed -E 's/^[[:space:]]*#?[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=.*/\1/' | sort -u)`).

---

## ④ 팀원 공통 로컬 / Render 점검 체크리스트 + 미연결·실측대기

### A. 공통 로컬(Windows PowerShell·macOS/Linux) 체크리스트

- [ ] `git fetch origin && git switch <브랜치> && cd backend && uv sync --frozen`
- [ ] `.env` 준비: ③ 스크립트 실행(또는 `cp .env.example .env`) → 값 채우기(비밀은 커밋·채팅 금지, `.env`는 gitignored)
- [ ] `uv run ruff check . && uv run ruff format --check .` → 통과
- [ ] `uv run pytest -q tests/test_env_example_contract.py tests/test_voice_provider_policy.py tests/test_voice_*.py` → **138 passed**
- [ ] `uv run pytest -q` (전체) → Postgres 테스트는 `TEST_DATABASE_URL` 없으면 skip. 컨테이너 등 자원 제한 환경에서는 스레드/메모리 오류가 날 수 있음(격리 실행·CI로 확인)
- [ ] `PYTHONPATH=. uv run pytest -q ../docs/pm --ignore=../docs/pm/qa` → 120 passed·1 skipped (이 작업 컨테이너에서 1 failed는 clean main에서도 동일 재현 — `can't start new thread` 자원 제한)
- [ ] `cd ../frontend && npm ci && npm test && npm run lint && npm run build` → 127 passed·lint 0·build 성공
- [ ] `git status --short`에 `.env`·키 파일 0건, `git diff origin/main -- .env.example`에 실제 키처럼 생긴 값 0건
- [ ] `uv run uvicorn app.main:app --port 8000` → `GET /health` · `GET /api/voice/capabilities`(provider·adapters·fallback_plan·vad)
- [ ] (선택) 로컬 음성: `uv pip install -r requirements-voice-local.txt && uv pip install silero-vad` → `scripts\voice_local_setup.ps1` → `voice_local_check.py` → 생성 wav를 직접 듣고 `VOICE_COMPARISON.md` 실기기 표에 기록
- [ ] (선택) 브라우저 음성: Chrome/Edge에서 설정 → "이 기기에 있는 목소리" → 한국어 목소리·엔진(자동/브라우저/서버) 확인

### B. Render 운영 배포 전 체크리스트 (영우님 실행 구간 — 이 PR은 배포·Blueprint 변경 없음)

- [ ] `render.yaml` 재확인: `autoDeploy: false` 유지, `plan: 1c-2g`, branch `main`
- [ ] 운영 모드 시작 조건(모두 있어야 시작):
  - [ ] `PRODUCTION_MODE=true` · `SESSION_COOKIE_SECURE=true` · `AUTH_PROVIDER=google`
  - [ ] `GOOGLE_OAUTH_CLIENT_ID` · `GOOGLE_OAUTH_CLIENT_SECRET` (redirect URI: `${APP_BASE_URL}/api/auth/google/callback` · `${APP_BASE_URL}/api/connectors/google/callback`)
  - [ ] `CONNECTOR_TOKEN_KEY`(32바이트 이상, OAuth 비밀과 다른 값 — 예: `python -c "import secrets;print(secrets.token_urlsafe(32))"`)
  - [ ] `APP_BASE_URL` = 공개 https origin(끝 `/` 없이)
  - [ ] `CORS_ORIGINS` = Vercel 프런트 origin 정확히(현재 render.yaml 값 `["http://localhost:3000"]`은 배포 전 교체)
  - [ ] `ALLOW_INCOMPLETE_APPROVAL=false`
  - [ ] `AUTH_SUCCESS_REDIRECT`·`CONNECTOR_SUCCESS_REDIRECT`는 https 절대 주소(넣을 때만)
  - [ ] VAPID: 공개키·개인키 둘 다 또는 둘 다 없음, `VAPID_SUBJECT`는 `mailto:`/`https://`
  - [ ] `SCHEDULER_ENABLED=true`면 `INTERNAL_TICK_TOKEN`(16자 이상) 필수 — 아니면 `false` 유지(Render Cron과 둘 중 하나만)
- [ ] 대시보드에서 직접 입력(render.yaml에 아직 없음): `NTS_SERVICE_KEY` · `LAW_API_OC`(eflaw 미신청) · `KAKAO_REST_API_KEY`(+`KAKAO_LOGIN_ENABLED`/`KAKAO_CLIENT_SECRET`) · `CONSUMER_AGENCY_API_URL`/`CONSUMER_AGENCY_KEY` · `OCR_*` · `VOICE_PROVIDER=auto`(또는 미입력) · `SERVICE_DAILY_*` · `DEEP_AGENT_NOTICE_REVIEW` · `APPROVAL_TTL_S` · `TRUSTED_PROXY_*` · `OPENAI_MODEL`·`OPENAI_VISION_MODEL`·`OPENAI_EMBEDDING_MODEL`
- [ ] `DATABASE_URL` = Render Postgres 연결 문자열 · `OPENAI_API_KEY` · `LANGSMITH_API_KEY`(추적 켤 때 `LANGSMITH_TRACING=true`, 프로젝트 `langsmith-kch`)
- [ ] 배포 전 `main`의 이전 성공 SHA 기록 → Render Deploy History로 롤백 가능 상태
- [ ] 배포 후: `GET /health` 200 · `GET /health/ready` `status:"ok"`(DB durable) · `POST /api/internal/tick` 두 번 호출 시 두 번째 `events_new:0, notifications_new:0` · `GET /api/voice/capabilities`에서 provider·adapters 확인
- [ ] Vercel: `BACKEND_ORIGIN` = 배포된 백엔드 주소(https) · `NEXT_PUBLIC_API_URL` = `/`. Render `APP_BASE_URL`·`CORS_ORIGINS`는 화면 주소 (`docs/submission/DEPLOY_CHECKLIST.md` 2절)
- [ ] Render에서는 로컬 음성 패키지가 없으므로 `VOICE_PROVIDER=auto`는 OpenAI 키가 있으면 OpenAI → 404면 화면이 브라우저 Web Speech로 내려간다. 운영에서 오디오 모델을 쓰려면 정상 키 확보 후 `VOICE_STT_MODEL`·`VOICE_TTS_MODEL` 실측 필요

### C. 미연결 · 실측대기 · 미신청 항목 (정직하게 남긴 것)

| 구분 | 항목 | 현재 상태 | 다음에 할 일 |
|---|---|---|---|
| 실측대기 | **MeloTTS KR 합성**(TTFA·한국어 TTS CER·실제 음질) | 모델 로드 3.19초 성공, 합성은 2GB 컨테이너 `RLIMIT_DATA` OOM(exit 134) | RAM 4GB+ PC에서 `voice_local_check.py` 실행 후 `VOICE_COMPARISON.md` 표에 숫자 기록 |
| 실측대기 | **Web Speech 실제 소리 청취**·모바일(Android Chrome·iPhone Safari·Edge)·스피커 에코·5분 대화 | API 존재·로직·목 OS 음성 주입만 실측, 헤드리스 컨테이너 OS 한국어 목소리 0개 | `voice-35-device-checklist.md`로 실기기 확인 |
| 실측대기 | **OpenAI 음성 모델 4종**(`gpt-4o-mini-transcribe`·`gpt-4o-mini-tts`·`whisper-1`·`gpt-realtime`) | 학교 키 404 확인 → 재조회 금지로 미검증 | 정상 키 확보 후 `VOICE_PROVIDER=openai`로 브리핑·미리 듣기·전사 재측정 |
| 실측대기 | **`OPENAI_VISION_MODEL`(gpt-6-luna Vision)·OCR Vision** | 이미지 입력 지원 미확인(probe dry-run만) | `scripts/ocr_vision_probe.py --live` (유료 호출 승인 후) |
| 실측대기 | **`VOICE_LOCAL_DEVICE=cuda`(GPU float16)** | CPU int8만 실측 | NVIDIA CUDA+torch PC에서 `voice_local_check.py` |
| 미연결 | **Silero VAD 게이트는 WAV만** | 12-22 후속으로 `/api/voice/transcribe` stt 앞 게이트 배선 완료(`VOICE_VAD_GATE=auto`). 브라우저 녹음 webm·ogg·mp4·mp3는 그대로 통과(whisper `vad_filter=True`) | 시간이 되면 변환(av) 후 게이트 적용 검토 |
| 미연결 | **OpenVoice V2 실제 변환** | `OpenVoiceAdapter`·동의 게이트 구현(Mock 테스트만), API·Provider·Streaming 호출부 없음 | 직접 녹음/라이선스 기준 음성 + `.consent.json` + `checkpoints_v2/converter` 확보 후 후처리 경로 연결 |
| BLOCKED | **음성 대화 GPT-6 Luna 실제 호출·LangSmith Run ID** | 12-22 후속으로 경로 배선 완료(`VOICE_LLM_ENABLED=auto`). 가짜 runnable로 정책·컨텍스트·history·반복 방지·V5-13·폴백 전수 테스트(신규 53건(이 중 Luna 26건)) | 유료 `OPENAI_API_KEY` 확보 후 LIVE 실행 명령으로 Run ID 기록(보고서 §5) |
| 미연결 | `MELO_CACHE_DIR`(MeloTTS 캐시 위치) | 스크립트가 지정하지만 MeloTTS는 HF 캐시(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`)를 씀 | 오프라인 재사용이 필요하면 `HF_HOME` 고정으로 안내(코드 변경 아님) |
| 미연결 | `ANTHROPIC_API_KEY` | 제품 코드는 OpenAI만 사용(스크립트 정리 목록·허용목록에만 이름) | 필요 없음(템플릿에 `미연결` 표기) |
| 미연결 | `LANGCHAIN_*` SDK 별칭 | 코드는 `LANGSMITH_*`만 읽음 | SDK가 직접 읽는 이름이 필요하면 같은 값으로(주석 예시) |
| 미신청 | **`LAW_API_OC`의 `eflaw`(시행일 기준 법령 본문)** | 12-22 실측: 법령 검색·연혁 목록 OK, 기준일 조문 조회는 "공동활용 미신청" → 사본 대체(law_lookup 종료 코드 3) | 나경님 law.go.kr에서 eflaw 활용신청·승인 → `law_lookup.py` 기준일 조회 재확인 |
| 미신청 | **`CONSUMER_AGENCY_API_URL`·`CONSUMER_AGENCY_KEY`(한국소비자원 소비자 피해구제)** | 공공데이터포털 활용신청 전 → `/api/public-data/status`에 `connection_pending` | 활용신청 후 odcloud URL·키 입력 |
| 부분 | **단발 마이크 버튼(`agent/page.tsx`)의 브라우저 인식 자동 전환** | 서버 STT 실패 시 오류 안내 후 글 입력(연속 대화 패널은 이번에 전환 추가) | 필요하면 연속 대화와 같은 `sttFailureAction` 패턴 적용 |
| 참고 | `render.yaml`의 `CORS_ORIGINS=["http://localhost:3000"]` | 12-21 기준 Render CORS가 localhost로 고정(운영 배포는 영우님) | 배포 전 실제 Vercel origin으로 교체 |
| 참고 | `render.yaml`에 아직 없는 키들 | 운영 승인 전 Blueprint 변경 보류(PM 결정) | 대시보드에서 직접 입력(위 B 체크리스트) |

### D. 이번 작업에서 건드리지 않은 것

- `main` 머지·운영 배포·`render.yaml` 변경(30키·`autoDeploy: false` 그대로) 없음
- `#117`(`feat/v15-rc5-final`)·`#110`·`#113`·`#114`·`#115`·`#116` 브랜치 무변경
- 프런트 디자인·레이아웃 변경 없음: `voice-conversation.tsx`는 catch 블록의 전환 로직만, 나머지는 `lib/voice-agent.ts` 순수 함수 + 테스트
- 실제 API 키·유료 호출·실제 음성 모델 실행 없음(기존 12-22 실측 기록만 인용)

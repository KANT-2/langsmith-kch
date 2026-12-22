# 음성 6종 실행 가이드 — 연결 상태 · 모델 경로 · 무료 기본/폴백 정책 (2026-12-22, 확장: 음성 Luna 응답·Silero VAD 게이트)

기준 코드: `backend/app/voice/*` · `backend/app/api/voice.py` · `backend/app/config.py` · `backend/app/__init__.py`
· `backend/app/main.py` · `backend/scripts/voice_local_*.py` · `backend/scripts/voice_env_setup.ps1` · `backend/requirements-voice-local.txt`
· `frontend/lib/{voice-agent,voice,voice-play,voice-stream,browser-voice}.ts` · `frontend/components/voice-conversation.tsx`
· `frontend/components/browser-voice-settings.tsx` · `.env.example` · `docs/deploy.md` · `docs/voice/VOICE_COMPARISON.md`

> **2026-12-22 후속 연결** (브랜치 `feat/v15-voice-luna-vad`):
> - **GPT-6 Luna 음성 대화 응답** — `voice/luna.py` · `assistant.run_chat`이 읽기 전용 컨텍스트(이용권·환불·차용·알림·공지 사건·맡긴 일)로 Luna 답변을 만든다 (`VOICE_LLM_ENABLED=auto`).
> - **Silero VAD → `/api/voice/transcribe` 게이트** — `voice/vad.py` `gate()`가 stt 앞에 붙고 무음이면 `transcript=""`+`vad` 기록으로 조용히 `no_speech` (`VOICE_VAD_GATE=auto`).
> - 실제 Luna 호출·LangSmith Run은 이 환경에 유료 키가 없어 `BLOCKED (실제 OPENAI_API_KEY 필요)`이며 가짜 모델로 경로·정책을 전수 검증했다.
> 실제 소리 품질·실기기 청취는 지금도 실측대기 항목이 있다. 아래 표의 "실측"은 2026-12-22
> `voice-35-final-verification-report.md`(PR #109)와 이 후속 검증에서 실제로 실행해 확인한 값만 적었다.

## 1. 음성 6종 실제 연결 상태표

| # | 기술 | 역할 | 연결 상태 | 코드 경로 | 환경변수 | 모델 · 캐시 경로 | 12-22 실측 |
|---|---|---|---|---|---|---|---|
| 1 | **faster-whisper** | STT (한국어 음성 → 글) | **연결됨**(선택 설치 시) | `voice/adapters.py` `FasterWhisperAdapter` · `voice/local_provider.py` `LocalVoiceProvider.transcribe` · `api/voice.py` `/api/voice/transcribe` · `/api/voice/transcribe/partial`(로컬일 때만) | `VOICE_PROVIDER=local` 또는 `auto`(로컬 패키지 설치 시 자동 선택) · `VOICE_LOCAL_STT_MODEL=small` · `VOICE_LOCAL_DEVICE=cpu` · `VOICE_TIMEOUT_S=60` · `VOICE_MODEL_CACHE` | `<VOICE_MODEL_CACHE>/whisper` (Hugging Face `Systran/faster-whisper-*` 계열, 처음 쓸 때 ≈0.5GB 내려받음). 비우면 Windows `%LOCALAPPDATA%\ttedon-voice\whisper` · macOS `~/Library/Caches/ttedon-voice/whisper` · Linux `~/.cache/ttedon-voice/whisper` | **성공**: `faster-whisper 1.2.1` small·CPU int8·ko·vad_filter=True·beam 1 → 평균 CER **0.1195**, 워밍 전사 **1.17–1.33초/발화**, 피크 RSS **782.5MB**. `av>=11,<19` 고정(av 19는 `metadata_errors` TypeError로 전 음성 502). API 경유 CER 0.0(1.54s), 부분 인식 1,275ms |
| 2 | **MeloTTS KR** | TTS (한국어 글 → 음성) | **부분** — 설치·모델 로드까지 성공, 합성은 실측대기(2GB 컨테이너 OOM) | `voice/adapters.py` `MeloTTSAdapter` · `voice/local_provider.py` `LocalVoiceProvider.synthesize` · 말하기 방식은 `LOCAL_SPEEDS`로 속도 반영(careful 0.9 · calm 0.97 · bright 1.05 · relief 0.97) | `VOICE_PROVIDER=local`/`auto` · `VOICE_LOCAL_DEVICE=cpu` (GPU는 `cuda`, RAM 4GB+ 필요) | 모델: Hugging Face **`myshell-ai/MeloTTS-Korean`**(+ 한국어 BERT `kykim/bert-kor-base`)을 `hf_hub_download`로 받아 **HF 캐시**(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`, 기본 `~/.cache/huggingface/hub`)에 저장. `VOICE_MODEL_CACHE/melo`는 설정 스크립트가 `MELO_CACHE_DIR`로 잠시 지정하지만 **MeloTTS가 읽지 않아** 캐시 위치를 옮기지 못한다([미연결]) | 모델 로드 **3.19초**(RSS 1,290MB) 성공. 합성 시 BERT 할당에서 `memory allocation … failed`(exit 134, 컨테이너 `RLIMIT_DATA` 2GB) → **TTFA·한국어 TTS CER 미측정(실측대기: RAM 4GB+ PC)**. `MeloTTSAdapter` 말하기 방식 무시 버그는 #109에서 수정·회귀 테스트 |
| 3 | **Silero VAD** | 발화/비발화 구간 판단 (STT 아님) | **연결됨(선택 설치 시)** — `/api/voice/transcribe`의 stt 앞 VAD 게이트로 배선 | `voice/adapters.py` `SileroVadAdapter`(16kHz **512샘플=32ms 창**, `reset_states()`, 창 확률 최댓값) · `voice/vad.py` `analyze_auto`(Silero → 없거나 실패 시 음량 RMS `energy_rms`) · `vad.gate()`(auto·true·false) · `api/voice.py` `transcribe`(무음이면 `transcript=""`+`vad{checked,speech,reason,backend,probability,skipped_stt}` · stt 호출·한도 차감 없음) · `voice/capabilities.py` `vad.gate` | `VOICE_VAD_BACKEND=auto`(기본) · `energy` · `silero` — `os.environ` 직접 읽기 · **`VOICE_VAD_GATE=auto`**(기본) · `true` · `false` — `Settings` 필드, 선택 설치 `uv pip install silero-vad`(>=5.1, requirements에 주석) | 모델은 `silero-vad` 패키지 `load_silero_vad()` 기본 로더(ONNX/JIT 내장 모델). 별도 경로 설정 없음. 설정 스크립트는 `<cache>/silero` 폴더를 만들어 둔다 | **성공(실측)**: `Silero VAD 6.3` 실제 한국어 발화 **0.9999** → 전사 통과(5,939ms, 워밍 전사 포함) / 무음 600ms **0.039** → `no_speech`, `skipped_stt=true`, 85ms(워밍 82ms) · `vad.backend=silero_vad`. 피크 RSS 280.7MB. 단, 게이트 판정은 **WAV(PCM16)** 만 가능(브라우저 녹음 webm·ogg·mp4는 그대로 통과, whisper `vad_filter=True`가 처리). ※ 대화 화면의 VAD는 `frontend/lib/voice-agent.ts` 음량 상태 기계 |
| 4 | **Web Speech API** | 브라우저 fallback (STT `SpeechRecognition` · TTS `speechSynthesis`) | **연결됨**(무료 브라우저 대체 경로) | `frontend/lib/browser-voice.ts`(`listenOnce`·`speakBrowser`·`pickEngines`·`koreanVoices`) · `lib/voice-play.ts` `playSpeech`(서버 TTS 실패 → 브라우저 목소리) · `components/voice-conversation.tsx`(`startBrowser`·`browserLoop`, STT 502/503 → 전환) · `lib/voice-agent.ts` `sttFailureAction` · `components/browser-voice-settings.tsx`(설정 화면: 엔진 자동/브라우저/서버, 한국어 목소리 미리 듣기) | 환경변수 없음(브라우저 기능). 기기별 설정은 `localStorage` `td.voice.browser`(`{name, pref: auto｜browser｜server}`) | OS·브라우저에 설치된 한국어 목소리만(`speechSynthesis.getVoices()` → `ko-*` 필터, 기기 안 목소리 우선). 없는 목소리를 강제하지 않는다 | API 존재·화면 로직·목 OS 음성 주입으로 재생 상태 전이·중복 방지·되읽기 실측. 헤드리스 컨테이너는 OS 한국어 목소리 0개(`speechSynthesis.getVoices().length=0`, `speak()` 즉시 `synthesis-failed`) → **실제 소리 청취는 실기기 대기**. ※ `SpeechRecognition`은 브라우저 제조사 서버(예: Chrome→Google)를 거칠 수 있어 화면에 안내를 표시한다 |
| 5 | **OpenVoice V2** | 선택적 목소리(톤) 변환 후보 | **선택적 후보 · 제품 경로 미연결** — 어댑터·동의 게이트는 구현됨(Mock 테스트만), API·Provider·Streaming 어디서도 호출하지 않음 | `voice/adapters.py` `OpenVoiceAdapter`(`VoiceConversionAdapter.convert`) · `adapter_catalog()`에 `voice_conversion`·`candidate: true`로 상태 노출. `convert()` 호출부는 테스트뿐 | `VOICE_OPENVOICE_REFERENCE`(기준 음성 wav) · `VOICE_OPENVOICE_CHECKPOINTS`(체크포인트 폴더). 기준 음성 옆 `<파일>.consent.json`에 `{"consent": true, "source": "self_recorded"｜"licensed"}` 필요 | 체크포인트 예: `checkpoints_v2/converter`(`config.json`·`checkpoint.pth`·`ses/ko.pth`), `requirements-voice-local.txt`의 OpenVoice 설치는 **주석**(선택). torch 필요 | 미설치·체크포인트 없음·동의 없음 → `available=false`, `voice_consent_required` 또는 `tts_adapter_unavailable`. 가짜 `openvoice` 모듈로 동의 게이트·변환 경로 단위 테스트만 통과(**실제 모델 변환 미검증**) |
| 6 | **GPT-6 Luna** | 음성 대화의 AI 응답 | **연결됨(키 있을 때)** — `VOICE_LLM_ENABLED=auto`이면 `OPENAI_API_KEY`가 있고 `VOICE_PROVIDER != stub`일 때 Luna, 실패하면 규칙 응답 폴백 | `voice/luna.py`(`decision·complete·make_chat_model`, temperature 없음, LangSmith `voice_luna_chat` Run) · `voice/assistant.py` `_llm_reply`(읽기 전용 컨텍스트 `_llm_context`: 이용권·환불·차용·알림·공지 사건·맡긴 일 · 이전 대화 3턴 · 반복 방지 · `unsafe_claim` 차단) · `voice/streaming.py` `done.llm` · 응답 `llm{used,fallback,reason,model,tokens,latency_ms,traced}`. Luna 사용처는 그대로: `graph/classify.py`, `graph/personal_step.py`, `agents/main_agent.py`, `passes/ocr.py`, 임베딩 | `OPENAI_API_KEY` · `OPENAI_MODEL=gpt-6-luna` · **`VOICE_LLM_ENABLED=auto`**(기본)·`true`·`false` · `OPENAI_EMBEDDING_MODEL` · `OPENAI_VISION_MODEL` · `DEEP_AGENT_NOTICE_REVIEW` | OpenAI API. 학원 키 허용 `gpt-6-luna`(temperature=0은 400 → 보내지 않음). 음성 모델 4종(`gpt-4o-mini-tts`·`gpt-4o-mini-transcribe`·`whisper-1`·`gpt-realtime`)은 같은 키로 404 | **가짜 모델로 전수 검증**: 켜짐 정책·컨텍스트 주입·history·반복 방지·V5-13(차단·확인 카드는 모델 호출 0)·실행 주장 차단·실패 폴백(temperature 없음·LangSmith config 포함) 33+ 테스트. **실제 Luna 호출·Run ID는 `BLOCKED (실제 OPENAI_API_KEY 필요)`** — 복붙 실행 명령은 `downloads/v15-voice-luna-vad-report.md` / PR 본문 |

### 상태 요약

| 기술 | 상태 | 한 줄 |
|---|---|---|
| faster-whisper | 연결됨(선택 설치) | 무료 로컬 STT. 실측 성공 |
| MeloTTS KR | 부분(합성 실측대기) | 무료 로컬 TTS. 로드까지 성공, 2GB 컨테이너 OOM |
| Silero VAD | 연결됨(선택 설치) | 게이트(무음 `no_speech`)로 transcribe에 배선. WAV만 판정 |
| Web Speech API | 연결됨 | 브라우저 STT·TTS 대체. 실제 청취는 실기기 대기 |
| OpenVoice V2 | 선택적 후보(제품 미연결) | 어댑터·동의 게이트 구현(Mock), 호출부 없음 |
| GPT-6 Luna | 연결됨(키 있을 때) | `VOICE_LLM_ENABLED=auto` — 읽기 전용 컨텍스트로 답변, 실패 시 규칙 폴백. 실제 호출은 BLOCKED(키 필요) |

## 2. 무료 기본 / 폴백 정책 (코드 그대로)

### 서버 Provider 선택 — `app/voice/provider.py` `make_voice_provider()`

| `VOICE_PROVIDER` | 선택 순서 | 비고 |
|---|---|---|
| `auto` (기본) | **로컬 오픈소스(faster-whisper + MeloTTS 둘 다 설치됨) → OpenAI(`OPENAI_API_KEY`) → stub** | 학교 키처럼 음성 모델이 404인 키여도, 로컬 패키지가 있으면 **무료 로컬을 먼저** 쓴다. (RC5 최소 수정 + `tests/test_voice_provider_policy.py`) |
| `local` | `LocalVoiceProvider`만 | 패키지가 없으면 어디서든 503 `voice_local_unavailable` → 화면이 브라우저 음성으로 |
| `openai` | `OpenAIVoiceProvider` | 키가 없으면 stub(운영은 503 `voice_not_configured`). 실패는 502 `stt_failed`/`tts_failed` — 가짜 전사·무음으로 대체하지 않는다 |
| `stub` | `StubVoiceProvider` | 로컬·테스트용. 운영(https 쿠키 또는 `PRODUCTION_MODE=true`)에서는 503 `voice_not_configured` |

### 화면 폴백 — 서버 → 브라우저 Web Speech → 글

| 경로 | 1순위 | 2순위(자동) | 3순위 | 코드 |
|---|---|---|---|---|
| 말하기(TTS): 첫 만남·브리핑·미리 듣기·답변 듣기 | 서버 `/api/voice/briefing` 실제 오디오 | 서버 실패(키 없음·404·**502**·**503**) → 브라우저 `speechSynthesis` | 글만 | `frontend/lib/voice-play.ts` `playSpeech()` · `lib/voice.ts` `speechOutcome()` |
| 듣기(STT): 연속 대화(`VoiceConversation`) | 서버 `POST /api/voice/transcribe` | **502 `stt_failed` → 2회 재시도 후** 브라우저 `SpeechRecognition`(Web Speech) / **503 `voice_local_unavailable`·`voice_not_configured` → 바로** 브라우저 인식 / stub(키 없는 시험 모드) 전사도 브라우저 인식 | 브라우저 인식이 없으면(파이어폭스 등) 안내하고 글 입력 | `voice-conversation.tsx` `turn()` · `lib/voice-agent.ts` `sttFailureAction()` |
| 스트리밍 답변 `POST /api/agent/chat/stream` | 서버 문장별 audio 청크 | stub·TTS 실패 → audio 없음 → `playSpeech`(브라우저 목소리) | 글 | `voice/streaming.py` · `voice-conversation.tsx` `answerStreaming()` |
| 능동 안내 카드 | 버튼을 눌렀을 때만 `playSpeech` | 브라우저 목소리 | 글 | `components/proactive-voice.tsx` |
| 단발 마이크 버튼(`agent/page.tsx`) | 서버 `/api/voice/transcribe` | 없음 — 오류 안내 후 글로 입력 | 글 | 남은 개선(브라우저 인식 자동 전환 없음) |

- 서버 오류 계약(`app/voice/errors.py`): `stt_failed`·`tts_failed` 502(retryable, recover `retry`·`browser_voice`·`text`) ·
  `voice_local_unavailable`·`voice_not_configured` 503(non-retryable, recover `browser_voice`·`text`) ·
  `voice_budget_exceeded` 429(브라우저로 넘기지 않고 한도 안내).
- 화면에 표시하는 개인정보 보호: 요약 모드 `filter_for_speech`(금액 → "금액", 이름 → "고객님", 연락처 마스킹).
- 자동 재생 없음(버튼을 눌렀을 때만). 음성으로 승인·발송·결제 불가(확인 카드·차단만).
- 기본 Provider가 OpenAI였을 때의 학교 키 404 시나리오: 이제는 ① 로컬 패키지가 있으면 `auto`가 로컬 선택,
  ② 없으면 502 → 2회 재시도 뒤 브라우저 `SpeechRecognition`, ③ TTS는 `playSpeech`가 브라우저 `speechSynthesis`로.

## 3. 필요한 환경변수 (`.env.example` 8절과 같은 값)

| env | 기본값 | 설명 |
|---|---|---|
| `VOICE_PROVIDER` | `auto` | `auto` · `openai` · `local` · `stub` (위 정책) |
| `VOICE_STT_MODEL` · `VOICE_TTS_MODEL` · `VOICE_TTS_VOICE` | `gpt-4o-mini-transcribe` · `gpt-4o-mini-tts` · `alloy` | OpenAI 음성 모델(학교 키 404 → 실측대기) |
| `VOICE_MAX_UPLOAD_BYTES` · `VOICE_TIMEOUT_S` | `10485760` · `60` | 업로드 상한(MB) · 호출 시간제한(초) |
| `VOICE_MAX_REQUESTS_PER_HOUR` · `AGENT_CHAT_MAX_*` · `SERVICE_DAILY_*` | `60` · `120/60000/2000` · `2000/2000000/500` | 세션·대화·서비스 전체 한도 |
| `VOICE_LOCAL_STT_MODEL` · `VOICE_LOCAL_DEVICE` | `small` · `cpu` | 로컬 STT 모델(tiny·base·small·medium) · 장치(cpu=int8, cuda=float16) |
| `VOICE_MODEL_CACHE` | 빈칸(OS 캐시 폴더) | 로컬 모델 캐시 루트. `whisper/`·`melo/`·`silero/`·`openvoice/` |
| `VOICE_VAD_BACKEND` | `auto` | `auto`(Silero 있으면 Silero) · `energy` · `silero` |
| `VOICE_VAD_GATE` | `auto` | `/api/voice/transcribe` stt 앞 게이트: `auto`(Silero 실제 판정 때만) · `true`(음량 VAD 폴백까지) · `false`(끔) |
| `VOICE_LLM_ENABLED` | `auto` | 음성·텍스트 대화 Luna: `auto`(키 있고 `VOICE_PROVIDER != stub`) · `true`(키 있으면) · `false`(항상 규칙) |
| `VOICE_OPENVOICE_REFERENCE` · `VOICE_OPENVOICE_CHECKPOINTS` | 주석 예시 | OpenVoice V2 후보 — 동의 음성·체크포인트가 있을 때만(현재 제품 미연결) |
| `MELO_CACHE_DIR` | (설정 불필요) | `voice_local_setup.py` 내부 값. MeloTTS가 읽지 않아 캐시 위치를 바꾸지 못함([미연결]) |
| `LIVE_PRICE_PER_MTOK` | 빈칸 | LIVE 평가 단가 `"입력,출력"` USD/1M tokens (gpt-6-luna 0.10,0.50) |
| `LANGSMITH_PROJECT` · `LANGSMITH_API_KEY` · `LANGSMITH_ENDPOINT` | `langsmith-kch` · 빈칸 · `https://api.smith.langchain.com` | LangSmith(`LANGCHAIN_PROJECT`는 SDK 별칭, 쓰려면 같은 값으로) |
| `OPENAI_API_KEY` · `OPENAI_MODEL` | 빈칸 · `gpt-6-luna` | 음성 대화 응답(Luna)은 `VOICE_LLM_ENABLED`에 따라 Luna 또는 규칙. 온도 파라미터 없음 |

## 4. 설치 · 실행 명령

### A. 브라우저 음성(Web Speech) — 설치 0, 기본 대체 경로

```powershell
# Windows PowerShell: 아무 설치 없이
cd backend; uv sync; uv run uvicorn app.main:app --port 8000        # 터미널 1 (VOICE_PROVIDER=auto, 키 없으면 stub → 화면이 브라우저 음성으로)
cd ..\frontend; npm ci; $env:NEXT_PUBLIC_API_URL="http://localhost:8000"; npm run dev   # 터미널 2 → http://localhost:3000
# Chrome/Edge에서 열고 설정 → "이 기기에 있는 목소리": 엔진(자동/브라우저/서버)과 한국어 목소리 선택
```

### B. 로컬 오픈소스(faster-whisper + MeloTTS + Silero VAD 선택) — 무료·외부 전송 없음

```powershell
cd backend
uv pip install -r requirements-voice-local.txt      # faster-whisper>=1.1 · av>=11,<19 · MeloTTS(git+https → git for Windows 필요)
uv pip install silero-vad                            # 선택: 없으면 음량 VAD로 자동 대체
powershell -ExecutionPolicy Bypass -File scripts\voice_env_setup.ps1            # 한 번에: .env 빠진 키만 추가(백업·BOM 없음) + CPU/CUDA 감지 + 캐시 재사용 + 설치 + 모델 + voice_local_check
powershell -ExecutionPolicy Bypass -File scripts\voice_env_setup.ps1 -PreviewOnly # .env에 추가될 키만 미리 보기(파일 안 씀)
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

- `VOICE_MODEL_CACHE`: Windows 기본 `%LOCALAPPDATA%\ttedon-voice`(경로 260자 제한을 피해 `C:\ttedon-voice`처럼 짧게),
  macOS `~/Library/Caches/ttedon-voice`, Linux `~/.cache/ttedon-voice`.
- MeloTTS 모델은 HF 캐시(`HF_HOME`/`HUGGINGFACE_HUB_CACHE`)에 내려받는다. 오프라인 재사용이 필요하면 그 경로를 고정한다.
- Windows: `git+https` 설치를 위해 git for Windows 필요, 한글 pytest 출력은 `$env:PYTHONUTF8="1"`.
- Render(운영) 이미지에는 로컬 패키지가 들어가지 않는다(`uv.lock` 미포함). 운영에서 로컬 음성은 브라우저 Web Speech가 대체한다.

### C. 점검 API

```bash
curl -sS -b jar.txt https://<배포 주소>/api/voice/capabilities
# → provider{name, available, adapters[…faster-whisper/melotts-kr/openvoice-v2/silero-vad 상태]} · fallback_plan · vad · limits
```

## 5. 실측대기 · 미연결 (정직하게 남긴 것)

- MeloTTS KR 합성(TTFA·한국어 TTS CER·실제 음질): 컨테이너 `RLIMIT_DATA` 2GB로 OOM — RAM 4GB+ PC에서 `voice_local_check.py` 재실행 대기.
- Web Speech 실제 소리 청취·모바일(Android Chrome·iPhone Safari·Edge)·스피커 에코·5분 대화: 실기기 대기(`voice-35-device-checklist.md`).
- OpenAI 음성 모델 4종: 학교 키 404 확인 → 정상 키 확보 후 `VOICE_PROVIDER=openai`로 재측정 대기.
- Silero VAD 게이트는 WAV(PCM16)만 판정한다. 브라우저 MediaRecorder의 webm·ogg·mp4(m4a)·mp3 업로드는 그대로 stt로 간다(whisper `vad_filter=True`가 내부 처리). 실시간 녹음 형식까지 서버 VAD로 거르려면 변환(av/ffmpeg) 추가가 필요(이번 범위 밖).
- OpenVoice V2 실제 변환: 어댑터·동의 게이트만 구현(Mock 테스트), 제품 호출부 없음.
- 음성 대화 GPT-6 Luna **실제 호출·LangSmith Run ID**: 이 환경에 유료 키가 없어 `BLOCKED (실제 OPENAI_API_KEY 필요)`. 가짜 모델로 정책·컨텍스트·폴백을 전수 검증했다.
- 단발 마이크 버튼(`agent/page.tsx`)의 502/503 → 브라우저 인식 자동 전환: 미구현(오류 안내 후 글 입력 안내).
- `VOICE_OPENVOICE_*`·`MELO_CACHE_DIR` 캐시 위치: 위 표 참고(OpenVoice는 동의 없으면 절대 켜지지 않는다).

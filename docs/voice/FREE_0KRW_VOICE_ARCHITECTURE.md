# 떼돈 v1.5 — 0원 무료 음성 아키텍처 (HF 무료 Gradio Space · PRO 없음)

> 기준 브랜치 `feat/v15-voice-free-gradio` (base `origin/feat/v15-voice-server-openvoice` = `#134` `878aa05`)
> 작성 2026-12-22 (Asia/Seoul) · **추가 비용 0원 원칙** · 유료 GPU·유료 구독(HF PRO)·유료 음성 API 없음 · 사용자 API 키 0개

## 1. 한 줄 요약

- **실제로 돈이 0원인 무료 경로**는 `HF 무료 계정 → Gradio SDK Space → 하드웨어 ZeroGPU(무료)` 하나뿐이다.
  2026-12 HF 문서 기준으로 **CPU Basic(2 vCPU/16GB)은 하드웨어만 무료이고, 그 위에 Gradio/Docker Space를 만드는
  것 자체가 유료 플랜(PRO $9/월 또는 Team/Enterprise) 전용**이 되었다. 대신 **이메일 인증·계정 30일 이상인 무료 개인
  계정은 ZeroGPU Gradio Space를 최대 2개까지 무료 호스팅**할 수 있다. ZeroGPU는 **Gradio SDK 전용**이다.
- 그래서 이 작업은 기존 `voice_server/` 핵심 엔진을 그대로 재사용하는 **`voice_server/gradio_app.py`** 와
  **`hf_space/` 업로드 폴더**를 만들었다. Space는 uvicorn 한 프로세스 안에서 Gradio 화면(`/`) ·
  Gradio REST(`/gradio_api/call/{synthesize|transcribe|health}`) · REST(`/health`·`/synthesize`·`/transcribe`·
  `/voices/reference`)를 함께 제공한다. 음성 합성·전사는 **CPU에서만** 돌고, ZeroGPU에는 **무동작 핑 함수
  `gpu_probe` 하나**만 `@spaces.GPU(duration=1)`로 붙인다(ZeroGPU가 `@spaces.GPU` 함수를 최소 1개 요구하기 때문 —
  핑을 누르지 않아야 할당하지 않으므로 무료 일일 GPU 한도를 쓰지 않는다).
- 백엔드 `RemoteVoiceProvider`는 **`VOICE_SERVER_API=auto|fastapi|gradio|gradio_call`** 로 기존 `/v1/*`(FastAPI)와
  무료 Gradio Space(`/synthesize`·`/transcribe`·`/health`, 또는 `/gradio_api/call/...`+SSE)에 모두 붙는다.
  `auto`는 주소가 `*.hf.space`면 `gradio`, 아니면 `fastapi`다. **어느 실패에서도 유료 OpenAI 음성 API로 자동 전환하지 않는다.**
- **실제 한국어 오디오 샘플 생성(2GB 샌드박스에서 실제로 됨)**: `edge-tts 7.4.2`(비공식 Microsoft Edge 읽어주기
  Neural, 0원)로 캐릭터 대사 MP3 3개 + WAV 1개를 실제로 합성해 증빙을 남겼다(`/workspace/downloads/voice-free-samples/`).
  제품에는 **선택 0원 폴백(기본 꺼짐, `EDGE_TTS_FALLBACK=false`)** 으로만 연결했다 — 비공식·인터넷 필요·상업 배포
  기본 음성 아님.
- **이 샌드박스에서 못 한 것(정직하게 BLOCKED)**: HF Space **실제 배포**, Space 안에서의 **MeloTTS KR·OpenVoice V2
  실합성**(2GB `RLIMIT_DATA` OOM), 실제 사람의 음질 청취, 실기기 검증. 계획·Mock을 실제 합성 완료로 쓰지 않는다.

---

## 2. 2026-12 기준 HF 무료 계정 제약 (웹 문서 확인)

출처(2026-12-22 열람): HF `spaces-overview` · `spaces-zerogpu` · `spaces-gpus` · `spaces-storage` ·
`spaces-sdks-gradio` · `pricing` · huggingface_hub `manage-spaces` · HF 공식 `skills/huggingface-spaces`.

| 항목 | 무료 개인 계정 (PRO 없음) | 근거 |
|---|---|---|
| Static HTML Space | 가능(무료, 하드웨어 불필요) | `spaces-overview` |
| Gradio/Docker Space on **CPU Basic**(2 vCPU·16GB·50GB) | **불가** — 생성/복제/이동에 유료 플랜 필요(HTTP 402) | `spaces-overview`: "Gradio and Docker Spaces run on compute and require a paid plan to create: PRO for personal accounts, Team or Enterprise for organizations." |
| Gradio Space on **ZeroGPU**(무료 하드웨어) | **최대 2개 무료** — 조건: 계정 상태 양호(이메일 인증, 계정 30일 이상) | `spaces-zerogpu`: "Free personal accounts: accounts in good standing (verified email, account older than 30 days) can host up to 2 ZeroGPU Spaces for free." |
| ZeroGPU SDK·요구 | **Gradio SDK 전용**, Gradio 4+ · PyTorch 2.8.0~2.13.0 · Python 3.10.13/3.12.12 · `@spaces.GPU` 함수 최소 1개 · `import spaces`를 torch보다 먼저 | `spaces-zerogpu`, HF skill `references/zerogpu.md` |
| ZeroGPU 일일 GPU 한도(방문자 기준) | 로그인 안 함 2분/일 · **무료 계정 5분/일** · PRO 40분 · Team 40분 · Enterprise 60분 (24시간 주기) | `spaces-zerogpu` Usage Tiers |
| 유휴 휴면(Sleep) | 무료 하드웨어는 무사용 시 잠든다. CPU Basic은 **48시간**(문서 명시), 방문자가 오면 자동 재시작. 무료 하드웨어는 사용자 지정 sleep time 불가 | `spaces-gpus` "If your Space runs on the default `cpu-basic` hardware, it will go to sleep if inactive for more than a set time (currently, 48 hours). Anyone visiting your Space will restart it automatically." / `manage-spaces`: cpu-basic은 자동 48시간 |
| 콜드스타트 | 잠든 Space의 첫 방문/요청에서 컨테이너가 다시 뜬다(빌드 아님, 시작 시간 별도; `startup_duration_timeout` 기본 30분) | `spaces-overview`, `spaces-config-reference` |
| 디스크 | 50GB **비영속** — 재시작·중지 때 비워짐. 영속 저장은 Storage Buckets(무료 저장 쿼터 범위를 넘으면 과금 가능 → 0원 원칙상 안 씀) | `spaces-storage`, `spaces-gpus` |
| 공개 범위 | Public·Protected·Private. **Protected는 PRO/Team 전용**. Private은 소스·앱 모두 소유자/협업자만(남에겐 404) — 무료 계정의 ZeroGPU Space를 Private로 만들 수 있는지는 별도 제한 문구를 **확인하지 못함(미확인)** | `spaces-overview` Space visibility |
| 네트워크 | 80·443·8080 포트만 나갈 수 있음 | `spaces-overview` Networking |
| 상업적/무료 API 호출 한도 | HF가 Space HTTP 호출 수 자체에 별도 과금·고정 한도를 공개한 문구는 **확인 못 함**. 제약은 RAM/CPU·동시성·휴면·ZeroGPU GPU 쿼터. 이 앱은 자체 `ThreadGate`로 동시 1명을 강제한다 | `pricing`, `spaces-overview` |

> **계획서의 "무료 CPU Basic Gradio Space"는 2026-12 문서상 무료 계정에서 만들 수 없다.** 무료 계정의 실제 경로는
> **ZeroGPU Gradio Space(무료 하드웨어)에서 CPU로 음성 엔진을 돌리는 것**이다. ZeroGPU 하드웨어의 CPU/RAM은 문서에
> "dynamic"으로만 적혀 있어 정확한 수치가 공표돼 있지 않다(기본 Space 한도는 16GB RAM·2 CPU 코어·50GB 디스크,
> 실행 중에는 `CPU_CORES`·`MEMORY`·`ACCELERATOR=zero` 환경변수로 실제 값을 읽을 수 있다). → Space를 만들면
> `/health`의 `memory.rss_mb`·`engines`로 실측해야 한다(이 샌드박스에서는 **UNVERIFIED**).

---

## 3. 아키텍처 다이어그램 (나경님 PC가 꺼져 있어도 동작)

```mermaid
flowchart LR
  subgraph U["사용자"]
    B["브라우저 / 휴대폰<br/>(주소·토큰 모름)"]
  end
  subgraph R["Render 백엔드 (떼돈 FastAPI, 기존)"]
    API["/api/voice/* · /api/agent/chat/stream"]
    RVP["RemoteVoiceProvider<br/>VOICE_SERVER_API=auto → *.hf.space=gradio<br/>실패 시 FallbackChainProvider: remote → local(있으면) → stub"]
  end
  subgraph H["HF 무료 Gradio Space (ZeroGPU 하드웨어·무료, CPU 실행)"]
    UV["uvicorn :7860 · FastAPI + gr.mount_gradio_app"]
    REST["REST: GET /health · POST /synthesize · POST /transcribe · POST /voices/reference"]
    GAPI["Gradio REST: /gradio_api/call/{synthesize|transcribe|health} → SSE event: complete"]
    UI["Gradio 화면 / (상태 · 문장 읽기 · 말→글 · ZeroGPU 무동작 핑)"]
    SVC["GradioVoiceService<br/>ThreadGate(동시 1 · 대기열 8) · LazyLoader · MemoryGuard"]
    subgraph E["CPU 엔진 (전부 0원 오픈소스)"]
      TTS["MeloTTS KR → (선택) OpenVoice V2 톤 변환"]
      STT["Silero VAD → faster-whisper (int8)"]
      EDGE["(선택·기본 꺼짐) edge-tts 0원 비공식 폴백"]
    end
  end

  B -->|"/api/voice/*"| API --> RVP
  RVP -->|"Bearer VOICE_SERVER_TOKEN<br/>HTTPS 443"| REST
  RVP -->|"VOICE_SERVER_API=gradio_call"| GAPI
  REST --> SVC
  GAPI --> SVC
  UI --> SVC
  SVC --> TTS --> EDGE
  SVC --> STT
  RVP -. "실패·타임아웃 502/503/504" .-> B
  B -. "화면 복구: 브라우저 TTS → 글" .-> B
```

```
브라우저 ──▶ Render 백엔드(FastAPI, 기존) ──(Bearer VOICE_SERVER_TOKEN)──▶ HF 무료 Gradio Space
                                                POST /synthesize  ·  POST /transcribe  ·  GET /health
                                                또는 POST /gradio_api/call/synthesize → GET …/{event_id}(SSE)
                 실패 시: MeloTTS 원본 → (서버 실패) 브라우저 TTS → 글      (유료 OpenAI 자동 전환 0건)
```

- **나경님 PC 꺼도 동작? 예** — 모델은 나경님 PC가 아니라 HF Space(무료 하드웨어)에서 돈다. 백엔드는 Render가
  계속 돌고, 브라우저는 백엔드 주소만 안다(HF Space 주소·토큰은 Render 환경변수에만 존재 — 브라우저는 모름).
  단 HF 무료 하드웨어가 **48시간 무사용이면 잠들므로**, 잠든 뒤 첫 요청은 콜드스타트로 느리다(§5).
- **사용자 API 키 0개** — OpenAI 키·ElevenLabs 키 등을 요구하지 않는다. HF 토큰도 Space를 *만들 때*의 소유자
  로그인일 뿐, 앱·백엔드에는 필요 없다(`VOICE_SERVER_TOKEN`은 우리가 만든 임의의 긴 문자열 — HF Secret).
- **유료 API 자동 전환 0건** — 실패 체인은 `MeloTTS → (선택 edge-tts) → 브라우저 TTS → 글` 뿐이다.
  `make_voice_provider(auto + VOICE_SERVER_URL)`는 `OpenAIVoiceProvider`를 절대 만들지 않는다(기존·신규 테스트로 고정).

---

## 4. 무엇을 만들었나 (코드)

| 파일 | 내용 |
|---|---|
| `voice_server/gradio_app.py` | **0원 무료 Gradio 앱.** `MemoryGuard`(torch 스레드 2·OMP/MKL=2·`gc.collect()`·`low_cpu_mem_usage` 전달·RSS 기록) · `LazyLoader`(모델을 첫 요청에 한 번만 로드, 로딩/실패를 상태에 남김) · `GradioVoiceService`(REST·Gradio API·화면 공용 창구, 동시 1 게이트, 기존 `Synthesizer`/`SttService`/`ReferenceVoiceStore` 재사용, 선택 edge-tts 폴백) · `create_gradio_api_app`(gradio 없이 REST만) · `build_gradio_ui`(`gr.Blocks`+`gr.api`) · `create_gradio_app`(`gr.mount_gradio_app(app, demo, "/")`) |
| `voice_server/limits.py` | `ThreadGate`(동기 핸들러용 동시성·대기열 게이트 — 규칙은 `ConcurrencyGate`와 동일: 429 busy / 503 queue timeout) · `run_blocking_with_timeout`(504) 추가 |
| `voice_server/engines/edge_tts.py` | 0원 **선택** 폴백 TTS(`EdgeTTSEngine`, 비공식 Edge Neural). 프로필→음성(`ko-KR-SunHiNeural`, `thinking`은 `ko-KR-InJoonNeural`), speed→rate(±%), pitch→Hz. 기본 **꺼짐** |
| `hf_space/` | Space 업로드 완비 폴더: `README.md`(SDK Gradio · sdk_version `6.34.0` · app_file `app.py` · python `3.12`) · `app.py`(uvicorn 엔트리, `import spaces` 먼저, 무동작 `@spaces.GPU(duration=1) gpu_probe`, CPU 강제, MeloTTS 런타임 `--no-deps` 1회 설치) · `requirements.txt` · `packages.txt`(git·ffmpeg·libsndfile1·build-essential) · `prepare_upload.py`(업로드 폴더 생성) |
| `backend/app/voice/remote_provider.py` | `api_mode` 3종(`fastapi`/`gradio`/`gradio_call`) + `auto`(`*.hf.space`→gradio) · `health()`(fastapi `/health/ready`의 503 warming_up도 본문 그대로 읽음 · gradio `/health`의 cold_start·idle_sleep) · `_gradio_call()`(POST `{"data":[…]}` → event_id → GET SSE `complete`/`error`/`heartbeat`/`generating` 파싱) · Gradio 모드 스트림은 실제 합성 1청크(`meta→audio_chunk→done`) · 오류 JSON(`{"error":…}`)→`RemoteVoiceProviderError` |
| `backend/app/voice/provider.py` · `backend/app/config.py` · `.env.example` | `VOICE_SERVER_API=auto` 설정 연결(`_make_remote`가 `api_mode`로 전달). `.env.example`에 `VOICE_SERVER_API=auto` 활성 줄 추가 |
| `backend/tests/test_voice_free_gradio.py` (46) · `test_voice_free_hf_space.py` (4) · `test_voice_free_gradio_ui.py` (4, gradio 있을 때만) | 새 계약 테스트 54개(CI에선 UI 4개 skip) |

### 4.1 엔드포인트 (한 앱에 모두 마운트)

| 메서드 · 경로 | 하는 일 |
|---|---|
| `GET /health` | 상태(`cold_start`·`warming_up`·`ready`·`degraded`) · `free`(paid_apis=[] · cost_krw=0 · hf_pro_required=false · user_api_keys_required=0) · `cold_start`(모델별 로딩·실패) · `idle_sleep`(48h·keep_alive_hint) · `engines` · `memory` · `memory_guard` · `limits` · `requests`. **인증 없음**(토큰 있어도 열림) |
| `POST /synthesize` | JSON `{text, profile|emotion|style, speed, tau, voice, reference_voice_id, openvoice}` → `audio_base64`·`content_type`·`engine`·`voice_profile`·`openvoice`·`warning`·`fallback_chain`·`cost{krw:0,paid_api_used:false}` |
| `POST /transcribe` | multipart `file`(+`language`) → `transcript`·`duration_s`·`skipped_stt`(무음이면 whisper 미호출)·`vad`·`model`·`cost{krw:0}` |
| `POST /voices/reference` · `GET /voices` | 기존 `voices.ReferenceVoiceStore` 규칙 그대로 — **동의·권한 4개 필수**: `consent_confirmed=true` · `owner` · `license`(self_recorded·licensed·written_consent·cc0·public_domain) · `purpose`. WAV만, sha256 검증 |
| `POST /gradio_api/call/{synthesize\|transcribe\|health}` → `GET …/{event_id}` | Gradio 6 REST. `{"data":[text,profile,openvoice,voice]}` / `{"data":[base64_audio,language]}` / `{"data":[]}` → SSE `event: complete` + **JSON 문자열 1개** |
| `/` | Gradio 화면(상태 · 문장 읽기 · 말→글 · ZeroGPU면 무동작 핑) |

- **토큰(선택)**: `VOICE_SERVER_TOKEN` Secret을 넣으면 `/synthesize`·`/transcribe`·`/voices*`·`/gradio_api/call/synthesize|transcribe`가
  `Authorization: Bearer <토큰>`을 요구한다(`secrets.compare_digest`, 실패 401 `unauthorized`). `/health`는 연다.
  Gradio 핸들러에서는 `gr.Request`의 헤더로 확인한다(실제 gradio 6.34.0으로 테스트 확인).
- **감정/속도 프리셋 재사용**: `calm(neutral, 0.97)` · `warm(reassuring/bright/relief, 0.95)` · `urgent(alert/careful, 1.08)` ·
  `thinking(briefing, 0.93)` — `/v1/*`과 같은 `profiles.py` 표.
- **OpenVoice V2**: 기존 `Synthesizer` 그대로. 패키지·체크포인트·기준 화자 임베딩·**동의된 기준 음성**이 모두 있을 때만
  `MeloTTS+OpenVoice V2`로 변환하고, 없거나 실패·타임아웃이면 `melotts` 원본 + `warning="openvoice_fallback:melotts (이유)"`.
  **무료 Space는 50GB 디스크가 재시작 때 비워지므로** 등록한 기준 음성·체크포인트도 사라진다(재기동 후 재등록 필요).

### 4.2 지연 로딩 · 메모리 최적화 (무료 CPU 2 vCPU 기준)

| 장치 | 구현 | 정직한 한계 |
|---|---|---|
| 지연 로딩 | `LazyLoader.ensure(name)` — 첫 요청 때 한 번만 `load()`, 두 번째 요청부터는 재사용. `load_events`·`load_ms`·실패 `error`를 `/health.cold_start.models`에 기록. **health·화면 열기는 모델을 부르지 않는다** | 로딩 중 첫 요청은 응답이 느리다(모델 다운로드 포함 수십 초~수 분, `startup_duration_timeout` 30분 안). 모델 캐시는 50GB 비영속 디스크라 재시작 시 다시 받는다 |
| torch 스레드 | `torch.set_num_threads(2)` (`MemoryGuard.apply`) + `OMP_NUM_THREADS=2`·`MKL_NUM_THREADS=2`·`OPENBLAS=2`·`NUMEXPR=2`·`TOKENIZERS_PARALLELISM=false` (이미 설정된 값은 덮지 않음) | torch 스레드 설정 실패 시 `torch_threads: null`로 정직 표시 |
| gc | 모델 로드 직후 `gc.collect()` + RSS 기록 (`gc_collections` 누적) | — |
| `low_cpu_mem_usage=True` | `MemoryGuard.load_kwargs_for(loader)` — 로더 시그니처에 `low_cpu_mem_usage`가 있을 때만 넘긴다 | **MeloTTS(KR)·faster-whisper(CTranslate2)·OpenVoice V2 로더는 이 인자를 받지 않는다** → 억지로 넘기지 않는다. 그래서 현재 실측은 `low_cpu_mem_usage_passed=0`이 정상이고, transformers 계열 로더(추후 Kokoro 등)에만 전달된다 |
| 동시 요청 1 | `ThreadGate(max_concurrency=1, max_queue=8, queue_timeout_s=10, request_timeout_s=120)` — 빈 슬롯이면 바로, 대기열 초과 429 `voice_server_busy`, 대기 초과 503 `voice_server_queue_timeout`, 처리 초과 504 `voice_server_timeout`(응답 즉시, 슬롯 해제) | 동시 사용자 1명 기준. 두 번째 사용자가 오면 대기(최대 10초) 후 429/503 → 백엔드 502 → 화면 브라우저 TTS → 글 |
| HF_HOME 캐시 재사용 | `config.apply_cache_env()`가 `HF_HOME`·`MELO_CACHE_DIR`·`OPENVOICE_CACHE_DIR` 설정(FastAPI 앱 생성 시). `hf_space/app.py`는 캐시를 Space 폴더 `.voice-cache`로 | 재시작 시 디스크가 비워져 캐시도 사라진다 |
| CPU 전용 | `device="cpu"` 강제(MeloTTS·OpenVoice·faster-whisper int8). ZeroGPU의 torch CUDA 에뮬레이션 때문에 `auto`에 맡기면 가짜 CUDA를 고를 수 있어 `VOICE_SERVER_DEVICE=cpu`도 강제 | — |
| 유휴 휴면 대응 | `/health`의 `idle_sleep`(48시간·자동 깨움·keep-alive 안내)과 `cold_start`(first_request·models_loaded·loading). **가짜 keep-alive 핑을 주기적으로 쏘지 않는다**(HF 무료 약관·과금 위험 없음, 비용 0원 유지) | 48시간 무사용 후 첫 요청은 느림. 백엔드 `VOICE_SERVER_TIMEOUT_S`를 120~180초로 두길 권장 |

### 4.3 백엔드 어댑터 (`RemoteVoiceProvider`)

| `VOICE_SERVER_API` | 부르는 곳 | 용도 |
|---|---|---|
| `auto` (기본) | 주소가 `*.hf.space` → `gradio`, 그 외 → `fastapi` | 별도 설정 없이 HF 무료 Space에 붙음 |
| `fastapi` | `POST /v1/transcribe` · `/v1/synthesize` · `/v1/synthesize/stream` · `GET /health/ready` | 기존 `voice_server` FastAPI/Docker/GPU 서버 |
| `gradio` | `POST /transcribe` · `/synthesize` · `GET /health` | HF 무료 Gradio Space의 REST(가장 단순·빠름) |
| `gradio_call` | `POST /gradio_api/call/{synthesize\|transcribe\|health}` → `event_id` → `GET …/{event_id}`(SSE) | HF Gradio REST를 그대로 쓰는 모드 |

- `gradio`/`gradio_call`에서 스트림(`stream_synthesize`)은 **실제 합성 결과 1개**를 `meta → audio_chunk → done`으로 흘려보낸다
  (무료 Gradio 앱에는 문장별 스트림 엔드포인트가 없다 — 가짜 청크를 만들지 않는다).
- 서버·Gradio가 `{"error":"warming_up",…}` 같은 오류 JSON을 돌려주면 `RemoteVoiceProviderError`
  (`cause="voice_server_remote:warming_up"`, `remote_error`, `detail`)로 바꾼다. SSE `event: error`는
  `voice_server_gradio:error`, `complete` 없이 끝나면 `voice_server_gradio_no_complete`.
- `health()`는 503(콜드스타트 `warming_up`)도 예외로 던지지 않고 `{"status":"warming_up","http_status":503,"mode":"fastapi"}`처럼
  상태와 본문을 함께 돌려준다. `gradio` 모드는 `idle_sleep`·`free`·`cold_start`를 그대로 읽는다.

---

## 5. 무료 경로의 한계 (숨기지 않는다)

1. **휴면(Sleep)**: 무료 하드웨어는 무사용 시 잠든다(CPU Basic 문서 기준 48시간). 잠든 Space에 요청이 오면 HF가 자동으로
   다시 띄우고(콜드스타트), 그동안 요청은 실패하거나 오래 걸린다. → 백엔드 타임아웃 120~180초, 화면은 502면 브라우저 TTS로.
2. **콜드스타트**: 컨테이너 시작 + (첫 합성/전사 때) 모델 다운로드·로드. 모델은 50GB 비영속 디스크에 캐시되어
   같은 컨테이너 수명 동안만 재사용된다.
3. **동시 사용자 1명**: `max_concurrency=1`. 2 vCPU에서 MeloTTS 합성은 수 초~수십 초가 걸릴 수 있어 두 번째 사용자는
   대기열(최대 10초) 후 429 → 백엔드 502 → 화면 브라우저 TTS. 대규모 동시 사용은 이 무료 구조의 범위 밖이다.
4. **응답 지연**: MeloTTS KR CPU 합성 지연은 이 샌드박스(2GB)에서 실측 불가(OOM). OpenVoice V2 CPU 공개 벤치는
   워밍 TTFA 1.48s · RTFx 4.10 · 피크 RAM 2.78GB(기존 `voice_server/README.md` 표에 출처 정리). Space에서 실측 필요.
5. **ZeroGPU 하드웨어의 CPU/RAM은 문서에 "dynamic"**: 정확 수치 미공표. Space 실행 시 `CPU_CORES`·`MEMORY`·`ACCELERATOR=zero`를
   읽고 `/health`로 확인해야 한다(미확인).
6. **50GB 디스크 비영속**: 재시작하면 모델 캐시·OpenVoice 체크포인트·동의된 기준 음성을 다시 준비해야 한다.
7. **MeloTTS 본체 설치는 런타임 1회**: MeloTTS `setup.py`의 `install_requires`가 `transformers==4.27.4`·`librosa==0.9.1`·
   `gradio`(무버전) 등을 고정해 requirements.txt에 넣으면 충돌한다. 그래서 `hf_space/app.py`가 첫 기동 때
   `pip install --no-deps git+…MeloTTS@2091453`을 한 번 시도한다(실패해도 앱은 뜨고 `tts_unavailable`로 정직 표시 →
   브라우저 TTS / 켰으면 edge-tts). `MELOTTS_RUNTIME_INSTALL=0`으로 끌 수 있다.
8. **ZeroGPU 규칙**: `import spaces`가 torch보다 먼저여야 하고, `@spaces.GPU` 함수가 최소 1개 필요하다.
   우리는 무동작 `gpu_probe`만 붙였고 음성 처리는 CPU라 **핑을 누르지 않으면 GPU를 요청하지 않는다**.

---

## 6. MeloTTS · OpenVoice V2 — 16GB CPU Basic 가능성 vs 2GB 샌드박스 OOM

| 환경 | RAM | MeloTTS KR | OpenVoice V2 | 판정 |
|---|---|---|---|---|
| 이 작업 샌드박스 | **RLIMIT_DATA 2GB 하드** (호스트 4 vCPU) | 모델 로드까지 성공(**RSS 1,299MB**, 3.19s) → **합성에서 `memory allocation of 67090136 bytes failed` → Aborted(exit 134)** (2026-12-22 `voice-35-final-verification-report.md`·본 브랜치와 동일 조건) | 피크 RAM 약 2.78GB(공개 벤치) → 2GB에서 불가 | **BLOCKED** (실행 안 됨) |
| HF 기본 Space 한도 / CPU Basic | **2 vCPU · 16GB** (하드웨어 무료지만 무료 계정은 생성 불가 = PRO 필요) | 로드 1.3GB + 합성 여유 → 16GB 안에 들어갈 **것으로 추정** | 2.78GB 피크 고려 시 여유 있음(추정) | 문서상 가능하나 **이 작업에서 실측 못 함** |
| HF 무료 계정의 실제 경로: **ZeroGPU 하드웨어** | "dynamic"(미공표) · Gradio SDK 전용 · CPU 실행 | **UNVERIFIED** — ZeroGPU는 torch CUDA를 에뮬레이션하므로 `VOICE_SERVER_DEVICE=cpu`로 강제해야 한다(구현됨). 실제 RAM은 Space 환경변수 `MEMORY`로 확인 필요 | 동일(체크포인트 340MB 별도, 비영속) | **Space 배포 후 실측 필요** |

- 요점: **2GB 샌드박스에서 MeloTTS/OpenVoice가 안 되는 것은 컨테이너 `RLIMIT_DATA` 한도 때문**이고, HF Space(16GB 기본 한도 또는 ZeroGPU 동적 자원)에서는
  메모리 관점의 여유가 크다. 다만 **ZeroGPU 하드웨어의 실제 CPU/RAM·합성 속도는 문서에 수치가 없고, 이 작업은 외부 배포 금지로 Space를 만들 수 없어
  "가능성(추정)"과 "실측"을 나눠 표기한다**. `/health`의 `memory.rss_mb`·`cold_start.models.*.load_ms`가 Space에서 첫 실측값이 된다.
- OpenVoice V2는 TTS가 아니라 **MeloTTS 합성음의 톤을 바꾸는 변환기**다. OpenVoice만으로는 말소리를 만들지 못한다(= MeloTTS 실패 시 OpenVoice도
  의미가 없다). 그래서 폴백 체인은 `MeloTTS(+OpenVoice) → edge-tts(선택) → 브라우저 TTS → 글` 순서다.

---

## 7. 무료 0원 한국어 TTS 대체 기술 비교

| 후보 | 추가 비용 0원? | 한국어 자연스러움 | 캐릭터 음색 커스터마이징 | RAM/CPU (HF 무료 16GB 기준 / 2GB 샌드박스) | 상업·해커톤 리스크 | 지연(TTFA) | 나경 PC 꺼도 동작 |
|---|---|---|---|---|---|---|---|
| **MeloTTS KR** (현재 기본) | **예** (MIT, 공개 가중치) | 이 샌드박스에서 **미청취(BLOCKED)** — 학습 데이터 한국어, 커뮤니티 평가는 "무난·빠름" | 기본 화자 1개 + **OpenVoice V2 톤 변환**으로 캐릭터 음색 | 16GB: 가능 추정(로드 1.3GB) / 2GB: **OOM(실측)** | MIT 코드·가중치 라이선스 확인 필요(상업 이용 조건을 이 작업에서 재검증하지 않음 — 확인 필요) | CPU 실측 불가(2GB OOM). Space에서 측정 | **예** (HF Space에서 CPU 실행, PC 무관) |
| **OpenVoice V2** (톤 변환, TTS 아님) | **예** (코드 MIT / MyShell) | 변환 후 품질 미청취(피크 RAM 2.78GB로 2GB 불가) | **예 — 기준 음성의 톤 색을 입힘. 단 동의·권한 있는 기준 음성 필수**(기존 `voices.py` 게이트) | 16GB: 가능 추정(피크 2.78GB) / 2GB: 불가 | 기준 목소리 사용권은 별도 확보 필요(코드 라이선스와 별개) — 앱이 동의 4필드로 강제 | 공개 벤치 CPU 워밍 TTFA 1.48s | **예** (Space CPU, 체크포인트 340MB 비영속 → 재시작 시 재배치) |
| **edge-tts** (비공식 Edge Neural) | **예** (pip 패키지 · 키·계정·결제 없음) | **실제 한국어 샘플 3개 생성(실측)** — ko-KR SunHi/InJoon Neural, mp3 7.0~9.1초, 평균 -18.3dB. 사람 청취 평가는 미실시 | 음성 3종(SunHi 여성·InJoon 남성·Hyunsu 다국어)뿐 · **프로필별 rate/pitch 조절만** 가능 · 기준 음성 톤 입히기 불가 | **로드할 모델 없음**(매 요청 네트워크 스트림) · 2GB에서 실제 3건 생성 성공 | **비공식** — Edge 브라우저 읽어주기 서비스를 그대로 호출. 약관·SLA·지속성 보장 없음, 막힐 수 있음, **텍스트가 Microsoft 서버로 전송**. 상업 배포 기본 음성 비권장 → **기본 꺼짐 선택 폴백** | **실측 TTFA 0.73 / 0.99 / 1.10초**, 총 1.38 / 2.28 / 2.90초 | **예** (HF Space 443 켜짐 — 단 HF Space도 인터넷 443만 허용, 정상) |
| **Kokoro** (kokoro-onnx, 82M) | **예** (Apache 2.0, 추론 MIT) | v1.0 다국어에 한국어 포함(espeak G2P 경유)으로 알려짐 — **이 작업에서 품질·동작 미검증** | 다수 보이스, 단 한국어 전용 보이스 품질 미확인 | 모델 ~300MB(fp32)·~80MB(양자화) ONNX → CPU에서 가벼움. 2GB에서 이론상 가능(미설치·미검증) | Apache 2.0으로 상업 리스크 낮음 | 미측정 (ONNX CPU, "실시간 근처" 주장) | **예** (ONNX CPU → HF Space·경량) |
| **Sherpa-ONNX** (MeloTTS 계열 ONNX) | **예** (오픈소스) | 한국어 VITS-mimic3-ko 모델 존재 · **MeloTTS-KR ONNX 변환은 BERT를 0으로 넣어 억양이 어색해지는 이슈가 논의됨(scikit 확인)** — 품질 미검증 | 보이스 제한, 커스터마이즈 어려움 | onnxruntime CPU 소형 — 2GB에서 이론상 가능(미검증) | 모델별 라이선스 확인 필요 | 미측정 | **예** (ONNX CPU) |
| **Web Speech API** (`speechSynthesis`) | **예** (브라우저 내장 · 서버 0원) | 사용자 OS·브라우저 한국어 음성에 따라 다름 — 실기기 청취 필요(BLOCKED) | 음성 목록 제한 · 서버 음색 입히기 불가 | 서버 부하 0 | 브라우저 보이스는 OS 가용성·로컬 여부가 제각각(일부 기기에서 한국어 음성 없음) | 수십 ms~ (로컬) | **화면은 서버/PC와 무관** — 단 사용자 브라우저에서 재생(서버 없어도 됨) |

**평가 결론**
- **기본 음성은 MeloTTS KR + (선택) OpenVoice V2** 유지 — 0원 오픈소스, 캐릭터 음색(동의 기준 음성)을 입힐 수 있는 유일한 0원 경로.
- **`edge-tts`는 2GB 샌드박스에서도 실제로 한국어 합성을 만들 수 있는 유일한 검증된 0원 엔진**이라 실측 샘플을 증빙으로 남기고,
  `EDGE_TTS_FALLBACK=true`일 때만 MeloTTS 실패 뒤에 부르는 **선택 0원 폴백**으로 연결했다(기본 꺼짐 · 비공식).
- **Kokoro ONNX·Sherpa-ONNX**는 메모리 면에서 2GB·16GB 모두 매력적이지만 이 작업에서 실제로 설치·합성하지 못했으므로
  "다음 후보(미검증)"로만 적는다 — 검증 없이 기본으로 채택하지 않는다.
- **Web Speech API**는 기존 무료 최후 폴백(서버 TTS 실패 시)으로 이미 화면에 연결돼 있다.

### 7.1 edge-tts 실제 합성 증빙 (`/workspace/downloads/voice-free-samples/`)

환경: 이 샌드박스(2GB `RLIMIT_DATA`), `edge-tts==7.4.2`, 2026-12-22 17:17 KST. 대본은 기존 미리듣기 대본
`"안녕하세요, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요."`

| 파일 | 프로필(프리셋 속도) | 음성 | rate / pitch | 바이트 | TTFA | 총 시간 | 길이(ffprobe) |
|---|---|---|---|---|---|---|---|
| `character_warm_sunhi.mp3` | warm(0.95) | `ko-KR-SunHiNeural` | `-5%` / `+0Hz` | 47,808 | **731.6 ms** | 1,380.4 ms | 7.97 s · mp3 24kHz mono |
| `character_calm_injoon.mp3` | calm(0.97) | `ko-KR-InJoonNeural` | `-3%` / `+0Hz` | 54,576 | **1,102.5 ms** | 2,900.5 ms | 9.10 s |
| `character_urgent_sunhi.mp3` | urgent(1.08) | `ko-KR-SunHiNeural` | `+8%` / `+4Hz` | 42,048 | **985.2 ms** | 2,276.9 ms | 7.01 s |
| `character_warm_sunhi.wav` | 위 1번의 WAV 변환 | — | — | 382,542 | — | — | 24kHz mono PCM16 (ffmpeg volumedetect mean -18.3dB · max -4.0dB → **무음 아님**) |

- 기록 JSON: `edge_tts_samples.json` (엔진·시각·파라미터·지연·바이트).
- **정직한 한계**: ① 비공식 서비스(약관·지속성 보장 없음 · 텍스트 외부 전송) ② 음질·자연스러움에 대한 **사람 청취 평가는 하지 않음** ③ mp3 길이는 48kbps
  비트레이트 추정값(`duration_estimated: true`) ④ 프로필별 음색 커스터마이징은 rate/pitch·3개 음성 안에서만 가능하고 OpenVoice식 톤 입히기는 불가.

---

## 8. 음성 평가 35개(V3-01~V5-15) 재점검

기준: 2026-12-22 `voice-35-final-verification-report.md`의 35개 판정(`PASS 25 · BLOCKED 10 · FAIL 0`)을 이 변경 위에서 다시 확인했다.
**이 작업은 새 무료 전송 계층(Gradio Space 앱+어댑터)과 선택 0원 폴백을 더한 것**이라, 35개 중 실기기·실청취 항목의 BLOCKED는 그대로다.
FAKE PASS 금지 원칙에 따라 실제 소리·실기기 없이 PASS로 바꾸지 않았다.

| ID | 항목(요약) | 이전 | 이번 재점검 | 근거 |
|---|---|---|---|---|
| V3-01 | 캐릭터 기본 목소리 정의 | PASS | **PASS** | `profiles.py` 표를 Gradio 앱도 그대로 사용(신규 테스트: 프로필 별칭·speed 매핑) |
| V3-02 | 후보 3종 이상 비교 | BLOCKED | **BLOCKED** | OpenVoice/OpenAI 실청취 불가 그대로. 이번에 edge-tts 음성 3종 샘플은 만들었으나 **사람 비교 청취는 안 함** |
| V3-03 | 첫 만남에서 목소리 선택 | PASS | **PASS** | 프런트 무변경(기존 실측 유지) |
| V3-04 | 설정에서 변경 | PASS | **PASS** | 동일 |
| V3-05 | 미리 듣기·중복 재생 방지 | PASS | **PASS** | 동일 + Gradio 앱도 같은 `/api/voice/preview` 경로로 무료 합성 가능 |
| V3-06 | 사용자별 저장·격리 | PASS | **PASS** | 동일 |
| V3-07 | 실제 TTS 반영(목소리·말투·속도) | BLOCKED | **BLOCKED** | MeloTTS 실합성은 2GB OOM 그대로(BLOCKED). 단 **프리셋→MeloTTS speed·Gradio 호스트 송신은 단위 테스트 PASS**, edge-tts로는 실제 한국어 오디오 3개 생성(부분 증빙, 제품 기본 경로 아님) |
| V3-08 | 모바일·오류·접근성 | BLOCKED | **BLOCKED** | 실기기 스크린리더 미검증 |
| V4-01 | 능동 음성 정책 | PASS | **PASS** | 동일 |
| V4-02 | 첫 만남 음성 인사 | BLOCKED | **BLOCKED** | 실기기 청취 필요 |
| V4-03 | 홈 개인화 음성 브리핑 | BLOCKED | **BLOCKED** | 실기기 청취 필요 |
| V4-04 | 중요 사건 음성 안내 | BLOCKED | **BLOCKED** | 실기기 청취 필요 |
| V4-05 | 상황별 대사 9종 | PASS | **PASS** | 동일 |
| V4-06 | 상황별 말하기 방식 | BLOCKED | **BLOCKED** | 실기기 청취 필요(프리셋 전달은 신규 테스트 PASS) |
| V4-07 | 캐릭터 표정 연결 | PASS | **PASS** | 동일 |
| V4-08 | 음성 동의·끄기 | PASS | **PASS** | 동일 |
| V4-09 | 빈도·중복 방지 | PASS | **PASS** | 동일 |
| V4-10 | 자동 재생 제한 | PASS | **PASS** | 동일 |
| V4-11 | 민감 정보 보호 | PASS | **PASS** | 동일 + Gradio 앱은 `filter_for_speech` 이전 텍스트만 받음(이 앱은 음성 전용 창구) |
| V4-12 | 실제 사용자 흐름 | BLOCKED | **BLOCKED** | 실기기 필요 |
| V5-01 | 연속 대화 UX | PASS | **PASS** | 동일 |
| V5-02 | 시작한 동안만 마이크 | PASS | **PASS** | 동일 |
| V5-03 | VAD(발화 감지) | PASS | **PASS** | 동일(서버 STT 경로 재사용: Gradio REST `/transcribe` 무음 스킵 테스트 PASS) |
| V5-04 | 자동 대화 루프(STT→Agent→TTS) | PASS | **PASS** | 모의/하이브리드 실측 유지 + **Gradio 모드 스트림(실제 1청크 meta→audio_chunk→done)·오류 이벤트 테스트 PASS** |
| V5-05 | 이전 대화 문맥 유지 | PASS | **PASS** | 동일 |
| V5-06 | 중지·재시작 | PASS | **PASS** | 동일 |
| V5-07 | 기술 비교·선정(턴 기반) | PASS | **PASS** | 이 문서로 무료 HF 경로·6개 무료 TTS 비교·edge-tts 실측 추가 |
| V5-08 | 스트리밍 응답·문장별 음성 청크 | PASS | **PASS** | fastapi 모드 NDJSON 유지(기존 테스트). Gradio 모드는 1청크 정직 폴백(문장별 아님을 명시) |
| V5-09 | 말 시작 시 재생 중단(Barge-in) | PASS | **PASS** | 동일 |
| V5-10 | 에코·자기 음성 재인식 방지 | BLOCKED | **BLOCKED** | 실기기 스피커 필요 |
| V5-11 | 네트워크 연결 복구 | PASS | **PASS** | 동일 + Gradio 어댑터 오류 매핑(401/429/503/504 · SSE error · no_complete · 오류 JSON) 테스트 PASS |
| V5-12 | 도구 호출 결과 검증 | PASS | **PASS** | 동일 |
| V5-13 | 음성으로 승인 우회 금지 | PASS | **PASS** | 동일 |
| V5-14 | 비용·사용량 제한 | PASS | **PASS** | 기존 한도 유지 + **무료 경로 비용 0 계약**(`cost.krw=0`, `paid_apis=[]`, 유료 OpenAI 엔드포인트·키 0건 소스 검사) PASS |
| V5-15 | 실제 모바일·장시간 대화 | BLOCKED | **BLOCKED** | 실기기 필요 |

**합계: PASS 25 · BLOCKED 10 · FAIL 0 (이전과 동일).** 35개 밖의 이번 작업 항목:

| 새 항목 | 판정 | 근거 |
|---|---|---|
| Gradio 앱 REST·Gradio API·동의 게이트·토큰·지연 로딩·게이트 429/503/504·메모리 가드 | **PASS(단위·실물 gradio 6.34.0 로컬)** | `test_voice_free_gradio.py` 46 · `test_voice_free_hf_space.py` 4 · `test_voice_free_gradio_ui.py` 4(로컬 실물 gradio) |
| `hf_space/` 업로드 폴더 준비 + 실제 서버 기동 스모크(uvicorn · `/` 200 · `/health` · `/gradio_api/call/health`) | **PASS(로컬)** | `prepare_upload.py` → Space 파일 4개+`UPLOAD_MANIFEST.json`+`voice_server/` 18개 · 2026-12-22 로컬 17860 포트 기동 확인 |
| **HF Space 실제 생성·배포·빌드** | **BLOCKED** | 외부 계정·배포 금지(0원 원칙·지시). 나경님 HF 로그인만 하면 `hf_space/`로 바로 업로드 가능 |
| **Space 안에서 MeloTTS KR·OpenVoice V2 실합성 / ZeroGPU CPU·RAM 실측** | **BLOCKED** | Space 배포 전에는 불가. 2GB 샌드박스는 OOM(실측) |
| **실제 edge-tts 한국어 3건 합성** | **PASS(실측, 비공식·청취 평가 없음)** | §7.1 파일·지연·ffprobe·volumedetect |

---

## 9. 무료 배포 실행 체크리스트 (HF 무료 계정 로그인만 하면 됨)

> 준비물: **HF 무료 계정(이메일 인증 완료 · 가입 30일 이상)** 하나. PRO·결제수단 불필요. 로컬에 이 저장소.
> 외부 배포·계정 생성은 승인 전까지 이 작업에서 하지 않았다 — 아래는 나경님이 직접 하는 단계다.

1. **업로드 폴더 만들기** (저장소 루트, 1회):
   ```bash
   python hf_space/prepare_upload.py ./hf-space-upload
   # → ./hf-space-upload/{README.md, app.py, requirements.txt, packages.txt, UPLOAD_MANIFEST.json, voice_server/}
   ```
2. **Space 만들기**: <https://huggingface.co/new-space>
   - Owner: 본인 개인 계정 · Space name 예: `ttedon-voice-free`
   - **SDK: Gradio** · **Hardware: ZeroGPU (free)** ← CPU Basic은 무료 계정에서 선택/생성 불가(유료)
   - Visibility: Public(누구나 사용) 또는 Private(소유자만 — 무료 계정에서 ZeroGPU Space Private 허용 여부는 **미확인**, 안 되면 Public+토큰으로)
   - License: 원하는 라이선스(예: MIT)
3. **파일 올리기**: Space 화면 → Files → Add file → Upload files 로 `./hf-space-upload` **안의 내용**(폴더째가 아니라 그 안의 파일·`voice_server/` 폴더)를 올린다.
   또는 CLI: `pip install -U huggingface_hub` → `hf auth login` → `hf upload <내계정>/ttedon-voice-free ./hf-space-upload .`
4. **Variables and secrets** (Space → Settings):
   - **Secret** `VOICE_SERVER_TOKEN` = 길고 무작위인 문자열(예: 32자 hex). 백엔드에도 같은 값을 넣는다. (안 넣으면 인증 꺼진 공개 Space가 됨 — 권장 안 함)
   - Variables(선택): `EDGE_TTS_FALLBACK=false`(기본 꺼짐) · `MELOTTS_RUNTIME_INSTALL=1`(기본 켜짐) · `VOICE_PROFILE_DEFAULT=calm` · `OPENVOICE_ENABLED=auto`
5. **빌드·첫 기동 기다리기**: HF가 `requirements.txt` 설치(torch 2.9.1 CPU 등 — 첫 빌드는 수 분) → 컨테이너 시작 → `app.py`가 `pip install --no-deps git+…MeloTTS@commit` 1회 시도(실패해도 앱은 뜸) → 7860 포트.
   빌드 로그에 `[melo] MeloTTS runtime install ok` 또는 실패 메시지가 보인다.
6. **확인 (Space URL `https://<내계정>-ttedon-voice-free.hf.space`)**:
   ```bash
   curl -s https://<space>.hf.space/health                      # status: cold_start · free.cost_krw: 0 · idle_sleep.free_hardware_sleep_hours: 48
   curl -s -X POST https://<space>.hf.space/synthesize \
        -H "Authorization: Bearer <VOICE_SERVER_TOKEN>" -H "Content-Type: application/json" \
        -d '{"text":"안녕하세요, 떼돈이에요.","profile":"warm"}'   # 첫 요청: MeloTTS 모델 다운로드·로드(수십 초~수 분) → audio_base64
   curl -s https://<space>.hf.space/health                      # status: ready · cold_start.models.tts.loaded: true · memory.rss_mb
   ```
   화면(`/`)에서도 "상태 새로고침" → "0원으로 합성"으로 같은 것을 확인한다.
7. **Render 백엔드 환경변수** (기존 `VOICE_PROVIDER=auto` 유지):
   ```
   VOICE_SERVER_URL=https://<space>.hf.space
   VOICE_SERVER_TOKEN=<4번과 같은 값>       # Secret
   VOICE_SERVER_API=auto                    # *.hf.space → gradio. SSE를 쓰려면 gradio_call
   VOICE_SERVER_TIMEOUT_S=180               # 콜드스타트 여유(기본 60은 짧을 수 있음)
   ```
   → 백엔드 `/api/voice/preview`·`/api/voice/briefing`을 눌러 무료 Space가 답하는지 확인.
8. **자주 막히는 것**:
   - 402 Payment Required로 Space 생성 실패 → 무료 계정은 **ZeroGPU** 하드웨어여야 함(CPU Basic 선택 불가).
   - Space가 시작 직후 실패 → 로그에서 `No @spaces.GPU function detected` 여부(우리는 `gpu_probe`로 회피), 포트는 `GRADIO_SERVER_PORT`·`PORT`·7860 순으로 읽음.
   - 첫 합성이 `tts_unavailable` → `MELOTTS_RUNTIME_INSTALL` 로그 확인(네트워크 443 GitHub/HF 막힘 여부). 급하면 `EDGE_TTS_FALLBACK=true`(비공식)로 0원 임시 합성 가능.
   - 48시간 넘게 안 써서 첫 응답이 느림 → 정상(휴면→콜드스타트). 백엔드 타임아웃 180초, 화면은 실패 시 브라우저 TTS.
   - 응답 JSON에 `warning: "openvoice_fallback:melotts (...)"` → OpenVoice 패키지·체크포인트·기준 음성이 없어 MeloTTS 원본으로 정직 폴백한 것(정상).

---

## 10. 검증 결과 (2026-12-22, 이 작업 환경)

- `ruff check .` · `ruff format --check .` — 통과(저장소 루트 기준; `voice_server/`·`hf_space/`·`backend/`).
- 백엔드 pytest(신규 포함 전체 음성 계열): `tests/test_voice_free_gradio.py` **46 passed** · `tests/test_voice_free_hf_space.py` **4 passed** ·
  `tests/test_voice_free_gradio_ui.py` CI에선 **1 skipped**(gradio 없음).
- **실물 gradio 6.34.0**으로 UI 테스트 별도 실행: 4 passed(한 앱에서 `/` 200 · REST 3개 · `/gradio_api/call/{health,synthesize,transcribe}` SSE · 토큰 헤더 · gpu_probe 버튼).
- 기존 회귀: `test_voice_remote_provider.py` · `test_env_example_contract.py` · `test_voice_env_setup_script.py` ·
  `test_voice_server_api.py` · `test_voice_server_ops.py` · `test_voice_fallback_chain.py` · `test_voice_free_local_policy.py` ·
  `test_voice_provider_policy.py` **111 passed**.
- Space 스모크(로컬 17860 포트, gradio 6.34.0): `GET /` 200(52,635 bytes) · `GET /health` → `cold_start` · `POST /gradio_api/call/health` SSE `complete` ·
  `POST /gradio_api/call/synthesize` → MeloTTS 미설치 환경에서 예외 없이 `{"error":"tts_unavailable","fallback_chain":["browser_tts","text"]}` JSON.
- `hf_space/prepare_upload.py`: Space 파일 4개 + `UPLOAD_MANIFEST.json` + `voice_server/` 18개 복사, Dockerfile·`__pycache__`·비밀 0건.
- **실제 유료 API 호출 0건.** 동결 해시·`render.yaml autoDeploy: false`·`main` 불변.
- 샘플 증빙: `/workspace/downloads/voice-free-samples/` (`character_warm_sunhi.mp3` · `character_calm_injoon.mp3` ·
  `character_urgent_sunhi.mp3` · `character_warm_sunhi.wav` · `edge_tts_samples.json`).

## 11. 다음에 사람이 할 일 (남은 것)

1. 위 §9 체크리스트로 **HF 무료 Space 실제 배포**(나경님 HF 로그인 필요) → Space 로그·`/health`로 `memory.rss_mb`·`load_ms`·MeloTTS 합성 성공/실패 실측.
2. Space에서 실패하면 `EDGE_TTS_FALLBACK=true`로 0원 비공식 폴백을 켜서 데모 가능 여부 확인(상업 기본은 MeloTTS 유지).
3. Render에 `VOICE_SERVER_URL`·`VOICE_SERVER_TOKEN`(Secret)·`VOICE_SERVER_API=auto`·`VOICE_SERVER_TIMEOUT_S=180` 설정 후 `/api/voice/preview` 실기기 확인.
4. 실기기·청취 BLOCKED 10건(V3-02·07·08, V4-02·03·04·06·12, V5-10·15)은 기존 `voice-35-device-checklist.md`대로 사람이 확인.
5. Kokoro ONNX·Sherpa-ONNX는 "다음 후보(미검증)" — 필요하면 별도 작업에서 2GB/16GB 실측 후 비교표 갱신.

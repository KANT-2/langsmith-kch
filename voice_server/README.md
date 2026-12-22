# voice_server — 떼돈 v1.5 독립 음성 서버

`faster-whisper`(STT) + `Silero VAD`(무음 게이트) + `MeloTTS KR`(TTS) + `OpenVoice V2 ToneColorConverter`
(선택 톤 변환)를 한곳에 묶은 독립 FastAPI 마이크로서비스입니다. 백엔드(떼돈 FastAPI)는
`VOICE_PROVIDER=remote` 또는 `auto`+`VOICE_SERVER_URL`로 이 서버를 부릅니다. 브라우저는 이 서버의
주소·토큰을 알지 못합니다(백엔드 환경변수 전용).

```
브라우저 ──(음성 업로드/요청)──▶ 백엔드 FastAPI ──(Bearer VOICE_SERVER_TOKEN)──▶ voice_server
                                                     POST /v1/transcribe
                                                     POST /v1/synthesize
                                                     POST /v1/synthesize/stream
                                                     POST /v1/voices/reference
실패하면: OpenVoice V2 → MeloTTS 원본 → (서버 실패) 브라우저 TTS → 글   (유료 OpenAI 자동 전환 없음)
```

## 엔드포인트

| 메서드 · 경로 | 하는 일 | 실패 시 |
|---|---|---|
| `POST /v1/transcribe` | multipart `file`(+`language`) → Silero VAD 무음 게이트 → faster-whisper 전사. 무음이면 `transcript=""`, `skipped_stt=true`(whisper 미호출) | 413 크기 · 422 빈 파일 · 503 warming_up · 504 timeout · 502/503 엔진 |
| `POST /v1/synthesize` | JSON `{text, profile|emotion|style, speed, tau, reference_voice_id, openvoice}` → MeloTTS KR(+OpenVoice V2) → JSON `{audio_base64, engine, openvoice, voice_profile, fallback_chain, warning, …}` | 422 프리셋·길이 · 429 busy · 503 warming_up/unavailable · 504 timeout |
| `POST /v1/synthesize/stream` | 같은 본문 → `application/x-ndjson` 한 줄씩: `meta` → `audio_chunk`(문장별) → `done`/`error` | 응답 전 429/503, 스트림 중 `error` 이벤트 |
| `POST /v1/voices/reference` | multipart `file`(WAV) + `voice_id` + **`consent_confirmed=true` · `owner` · `license` · `purpose`** → 동의·권한이 모두 맞을 때만 WAV + 메타(sha256) 저장 | 422 `consent_required`(+`missing`) · `invalid_license` · `invalid_voice_id` · `invalid_audio` · 413 |
| `GET /v1/voices` | 등록된 기준 음성 요약(오디오·경로 없음) | — |
| `GET /health/live` | 살아 있음(인증 없음) | — |
| `GET /health/ready` | 모델 로드·캐시·메모리(RSS)·동시성·콜드스타트. **로딩 중이면 503 `warming_up`**, 끝나면 200 `ready`/`degraded` | — |

모든 `/v1/*`은 `VOICE_SERVER_TOKEN`이 있으면 `Authorization: Bearer <토큰>`을 요구합니다
(`secrets.compare_digest`). 토큰이 비어 있으면 개발 모드(인증 끔)이고 `/health/ready`의
`auth_enabled=false`로 보입니다. **공개 배포(HF Spaces 등)에서는 반드시 토큰을 넣으세요.**

응답 헤더 `X-Request-Id`는 요청마다 생깁니다(없으면 `vr-<hex>`). 로그는 JSON 한 줄:
`{"ts","level","service","event","request_id",...}` — 토큰·음성 본문은 남기지 않습니다.

### 감정/속도 프리셋 (`profiles.py`)

| 프리셋 | 감정 이름 | speed (MeloTTS) | tau (OpenVoice 톤 강도) | pitch(반음 힌트, 메타) | 백엔드 STYLES |
|---|---|---|---|---|---|
| `calm` | `neutral` | 0.97 | 0.30 | 0.0 | calm |
| `warm` | `reassuring` | 0.95 | 0.35 | +0.02 | bright · relief |
| `urgent` | `alert` | 1.08 | 0.25 | +0.04 | careful |
| `thinking` | `briefing` | 0.93 | 0.30 | -0.02 | — |

프리셋 이름·감정 이름·백엔드 style 키를 모두 받습니다. `speed`·`tau` 요청 값으로 덮어쓸 수 있습니다.
MeloTTS·OpenVoice V2 공개 API에 pitch 인자가 없어 pitch는 응답 메타에만 남기고 실제 소리는
`speed`·`tau`로 반영합니다(과장하지 않음).

### OpenVoice V2 배선 (`OPENVOICE_ENABLED=auto|true|false`)

1. MeloTTS KR로 문장을 합성한다.
2. `auto`면 패키지(`openvoice`)·체크포인트(`OPENVOICE_CACHE_DIR/checkpoints_v2/converter/{config.json,checkpoint.pth}`)
   ·기준 화자 임베딩(`…/base_speakers/ses/kr.pth`)·**동의된 기준 음성**(`/v1/voices/reference` 등록, sha256 일치)이
   모두 있을 때만 `ToneColorConverter.convert(..., tau=프리셋)`으로 톤을 바꾼다.
3. 기준 음성 미등록·동의 불일치·패키지 없음·변환 실패·**`VOICE_SERVER_OPENVOICE_TIMEOUT_S` 초과** →
   `engine="melotts"`, `openvoice.applied=false`, `warning="openvoice_fallback:melotts (이유)"`로 원본을 그대로 돌려준다.
4. MeloTTS 자체가 실패하면 5xx + `fallback_chain:["browser_tts","text"]` → 백엔드 502 → 화면 브라우저 TTS → 글.

## 환경변수

| 이름 | 기본 | 설명 |
|---|---|---|
| `VOICE_SERVER_TOKEN` | 빈칸 | `/v1/*` Bearer 토큰. 비우면 인증 끔(개발 전용) |
| `VOICE_SERVER_HOST` · `VOICE_SERVER_PORT` · `PORT` | `0.0.0.0` · `7860` | HF Spaces Docker는 7860 |
| `VOICE_SERVER_DEVICE` | `auto` | `auto`(torch CUDA 있으면 `cuda:0`) · `cpu` · `cuda:0` |
| `VOICE_SERVER_STT_MODEL` | `small` | faster-whisper 모델(tiny·base·small·medium) |
| `VOICE_SERVER_STT_COMPUTE_TYPE` | 자동 | cpu→`int8`, cuda→`float16` |
| `VOICE_SERVER_CACHE_DIR` | `~/.cache/ttedon-voice` | 캐시 뿌리(whisper 하위 폴더 포함) |
| `HF_HOME` · `MELO_CACHE_DIR` · `OPENVOICE_CACHE_DIR` | `{cache}/huggingface` 등 | 모델 캐시 볼륨 |
| `VOICE_OPENVOICE_CHECKPOINTS` | `{OPENVOICE_CACHE_DIR}/checkpoints_v2/converter` | ToneColorConverter 폴더 |
| `VOICE_REFERENCE_DIR` | `{cache}/voice_references` | 동의된 기준 음성 저장 폴더 |
| `PRELOAD_MODELS` | `all` | `all`·`stt`·`tts`·`openvoice`·`none`(또는 `true/false`). 백그라운드 로딩, 끝나기 전까지 503 `warming_up` |
| `OPENVOICE_ENABLED` | `auto` | `auto`·`true`·`false` |
| `VOICE_PROFILE_DEFAULT` | `calm` | 기본 프리셋 |
| `VOICE_SERVER_MAX_CONCURRENCY` | `1` | 동시 추론 수(`asyncio.Semaphore`). 2 vCPU CPU면 1 |
| `VOICE_SERVER_MAX_QUEUE` | `8` | 대기열 길이. 넘으면 429 `voice_server_busy` |
| `VOICE_SERVER_QUEUE_TIMEOUT_S` | `10` | 대기 최대(초). 넘으면 503 `voice_server_queue_timeout` |
| `VOICE_SERVER_REQUEST_TIMEOUT_S` | `120` | 요청 처리 한도(초). 넘으면 504 `voice_server_timeout` |
| `VOICE_SERVER_OPENVOICE_TIMEOUT_S` | `30` | OpenVoice 변환 한도(초). 넘으면 MeloTTS 원본 폴백 |
| `VOICE_SERVER_VAD_ENABLED` · `VOICE_SERVER_VAD_THRESHOLD` | `true` · `0.5` | Silero VAD 무음 게이트 |
| `VOICE_SERVER_MAX_AUDIO_BYTES` | `10485760` | 전사 업로드 최대(10MB) |
| `VOICE_SERVER_REFERENCE_MAX_BYTES` | `20971520` | 기준 음성 업로드 최대(20MB) |
| `VOICE_SERVER_MAX_TEXT_CHARS` | `1000` | 한 번에 합성할 글자 수 |
| `VOICE_SERVER_LOG_LEVEL` | `INFO` | 구조화 로그 레벨 |
| `EDGE_TTS_FALLBACK` | `false` | (Gradio 앱 전용) MeloTTS 실패 때만 부르는 선택 0원 폴백(비공식 edge-tts). 켜지 않으면 끔 |
| `EDGE_TTS_VOICE` | 빈칸 | (Gradio 앱 전용) edge-tts 음성 직접 지정(예: `ko-KR-SunHiNeural`) |

## 0원 무료 HF Gradio Space (`gradio_app.py` · `hf_space/`)

2026-12 기준 무료 HF 개인 계정은 CPU Basic Gradio/Docker Space를 만들 수 없고(PRO 유료),
**ZeroGPU Gradio Space를 최대 2개**까지 무료로 호스팅할 수 있습니다(Gradio SDK 전용). 그래서
`voice_server/gradio_app.py` + `hf_space/`를 추가했습니다.

- 엔드포인트: `GET /health` · `POST /synthesize` · `POST /transcribe` · `POST /voices/reference` · `GET /voices`
  + Gradio REST `POST /gradio_api/call/{synthesize|transcribe|health}` → `GET …/{event_id}`(SSE) + Gradio 화면 `/`
- 지연 로딩(첫 요청에 한 번) · 메모리 가드(torch 스레드 2 · `gc.collect()` · `low_cpu_mem_usage`는 받는 로더에만 · 동시 1 · `HF_HOME` 캐시)
- ZeroGPU에는 무동작 `@spaces.GPU(duration=1)` 핑만 붙여 GPU 할당을 요청하지 않음(CPU 실행)
- 업로드: 저장소 루트에서 `python hf_space/prepare_upload.py <폴더>` → HF `new-space`(SDK Gradio · Hardware ZeroGPU)
- 백엔드: `VOICE_SERVER_URL=https://<space>.hf.space`, `VOICE_SERVER_TOKEN=<Secret>`, `VOICE_SERVER_API=auto|gradio|gradio_call`

전체 제약·비교·체크리스트는 [`docs/voice/FREE_0KRW_VOICE_ARCHITECTURE.md`](../docs/voice/FREE_0KRW_VOICE_ARCHITECTURE.md).

## 로컬 실행

```bash
# 저장소 루트에서 (Python 3.12)
pip install --extra-index-url https://download.pytorch.org/whl/cpu -r voice_server/requirements.txt
pip install --no-deps git+https://github.com/myshell-ai/MeloTTS.git@209145371cff8fc3bd60d7be902ea69cbdb7965a
export VOICE_SERVER_TOKEN=dev-secret
export VOICE_SERVER_CACHE_DIR=~/.cache/ttedon-voice
export PRELOAD_MODELS=stt            # 컨테이너 RAM이 작으면 stt만 먼저
python -m voice_server               # http://127.0.0.1:7860

curl -s localhost:7860/health/live
curl -s localhost:7860/health/ready | python -m json.tool

# 전사 (Silero VAD 게이트 + faster-whisper)
curl -s -X POST localhost:7860/v1/transcribe \
  -H "Authorization: Bearer dev-secret" \
  -F "file=@speech.wav;type=audio/wav" -F "language=ko"

# 합성 (프리셋 warm = reassuring: speed 0.95 · tau 0.35) → JSON audio_base64
curl -s -X POST localhost:7860/v1/synthesize \
  -H "Authorization: Bearer dev-secret" -H "Content-Type: application/json" \
  -d '{"text":"민지님, 이번 달 이용권 기한이 3일 남았어요.","profile":"warm"}'

# 기준 음성 등록 — 동의·권한 4개가 모두 없거나 `consent_confirmed`가 true가 아니면 422로 거부된다
curl -s -X POST localhost:7860/v1/voices/reference \
  -H "Authorization: Bearer dev-secret" \
  -F "file=@character_reference.wav;type=audio/wav" \
  -F "voice_id=ttedon-character" \
  -F "consent_confirmed=true" \
  -F "owner=고나경" \
  -F "license=self_recorded" \
  -F "purpose=떼돈 캐릭터 음성 안내(본인 녹음)"
```

## Docker

```bash
# CPU (HF Spaces Docker 기본)
docker build -f voice_server/Dockerfile -t ttedon-voice:cpu voice_server
docker run --rm -p 7860:7860 -v voice-data:/data \
  -e VOICE_SERVER_TOKEN=life-secret -e PRELOAD_MODELS=all ttedon-voice:cpu

# CUDA (T4 이상 GPU 서버)
docker build -f voice_server/Dockerfile \
  --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124 \
  --build-arg INSTALL_OPENVOICE=1 -t ttedon-voice:cuda voice_server
docker run --rm --gpus all -p 7860:7860 -v voice-data:/data \
  -e VOICE_SERVER_TOKEN=life-secret ttedon-voice:cuda
```

- 이미지는 **비루트 사용자(uid 1000 `voice`)** 로 실행하고, 모델 캐시는 `/data` 볼륨
  (`HF_HOME=/data/hf` · `MELO_CACHE_DIR=/data/melo` · `OPENVOICE_CACHE_DIR=/data/openvoice`)에만 씁니다.
- `VOICE_SERVER_DEVICE=auto`면 torch가 CUDA를 쓸 수 있을 때만 GPU(`float16`), 아니면 CPU(`int8`)로 돕니다.
- `HEALTHCHECK`는 `/health/live`를 봅니다. 모델 로딩은 백그라운드라 `/health/live`는 바로 200이고
  `/health/ready`는 로딩 동안 503 `warming_up`입니다.
- **정직 표시**: 이 저장소의 2GB 샌드박스에는 Docker 데몬이 없어 위 `docker build/run`을 실제로 돌려
  검증하지 못했습니다. 구성·명령만 제공하며, 처음 배포하는 환경에서 `/health/ready`의 `engines`로 확인하세요.

## HF Spaces Docker (CPU Basic 2 vCPU / 16GB · PRO 유료 필요) 배포 절차

> 이 절은 Docker SDK(Space 이미지)가 필요할 때만 쓰세요. **무료 계정(PRO 없음)** 은 위 `0원 무료 HF Gradio Space`
> (`gradio_app.py` + `hf_space/`)를 쓰면 됩니다 — 무료 계정은 ZeroGPU Gradio Space만 만들 수 있습니다.

> 2026-12-22 HF 문서 기준: **Docker/Gradio Space 생성은 유료 플랜(PRO $9/월 또는 Team $20/인/월)이 필요**합니다.
> 무료 계정은 Static HTML Space와 ZeroGPU Gradio Space(2개)만 만들 수 있습니다. 하드웨어(CPU Basic)는 무료입니다.

1. Docker Space를 새로 만듭니다(제목 `ttedon-voice-server`, 하드웨어 **CPU Basic · 2 vCPU · 16GB · 무료**).
2. 저장소 `voice_server/` 폴더 내용을 Space 저장소 루트로 올립니다(`Dockerfile`, `requirements*.txt`, `*.py`, `engines/`).
   HF는 Space 루트의 `Dockerfile`을 찾으므로 `voice_server/Dockerfile`을 루트로 복사합니다.
3. Space **Settings → Variables and secrets**:
   - Secret: `VOICE_SERVER_TOKEN` = 길고 무작위인 토큰(백엔드 `VOICE_SERVER_TOKEN`과 같은 값)
   - Variables: `PRELOAD_MODELS=all`, `VOICE_SERVER_DEVICE=cpu`, `OPENVOICE_ENABLED=auto`, `VOICE_PROFILE_DEFAULT=calm`
4. 첫 부팅 후 Space 로그에서 `/health/ready`를 확인합니다. 첫 로딩에 모델 다운로드(whisper small ≈0.5GB,
   MeloTTS KR ≈0.2GB, 선택 OpenVoice V2 ≈0.34GB)가 있어 수 분 걸릴 수 있습니다.
   무료 CPU Basic Space는 약 48시간 무방문이면 잠들고, 50GB 디스크는 재시작 때 비워집니다(모델은 다시 받음).
5. 백엔드(Render 등) 환경변수에 `VOICE_SERVER_URL=https://<space>.hf.space`, `VOICE_SERVER_TOKEN=<같은 토큰>`,
   `VOICE_PROVIDER=auto`(또는 `remote`)를 넣습니다. `.env`/Git에는 토큰을 커밋하지 않습니다.
6. OpenVoice V2를 쓰려면 `INSTALL_OPENVOICE=1`로 빌드하고, Space Storage 또는 시작 시
   `huggingface-cli download myshell-ai/OpenVoiceV2 --local-dir /data/openvoice/checkpoints_v2`로 체크포인트를 둡니다
   (HF Spaces Docker 빌드 인자는 Space 저장소의 `Dockerfile`에서 `ARG` 기본값을 바꾸거나, `README.md` 메타
   `docker_build_args`를 쓰지 않는 경우 빌드 단계에서 `ENV INSTALL_OPENVOICE=1`로 지정).
   기준 음성은 `/v1/voices/reference`에 **동의·권한 메타와 함께** 등록합니다.

## GPU 서버 (T4 16GB 이상) 배포 절차

1. GPU 인스턴스(RunPod Pod/Modal/Vast/HF T4 small 등)에 CUDA 빌드 이미지를 올립니다(위 Docker 참고, `--gpus all`).
2. 볼륨(또는 영속 디스크)을 `/data`에 붙여 모델·체크포인트·기준 음성을 유지합니다.
3. `VOICE_SERVER_TOKEN`(Secret), `PRELOAD_MODELS=all`, `VOICE_SERVER_DEVICE=cuda:0`(또는 `auto`)를 넣습니다.
4. 리버스 프록시(HTTPS) 뒤에 두고, 백엔드 `VOICE_SERVER_URL`을 https 주소로 연결합니다.
   공개 주소가 열려 있다면 **토큰은 필수**입니다.

### 배포별 기대치(2026-12-22 요금·측정 기준 요약)

| 환경 | RAM | GPU | OpenVoice V2 포함 MeloTTS+OpenVoice 실행 | 예상 지연(TTFA, 워밍) | 콜드스타트 | 월 비용(24/7 기준) |
|---|---|---|---|---|---|---|
| HF Spaces CPU Basic | 2 vCPU / 16GB | — | **가능(CPU)** — 다만 느림 | MeloTTS CPU 부하에 따라 수 초~수십 초. OpenVoice v2 공개 벤치 CPU 워밍 TTFA 1.48s · RTFx 4.10 · 피크 RAM 2.78GB | 모델 로드 수십 초~수 분(다운로드 포함) | 하드웨어 $0 (Docker Space 생성에 PRO $9/월 필요) |
| HF Spaces T4 small | 4 vCPU / 15GB | T4 16GB | **가능·권장** | OpenVoice v2 CUDA 워밍 TTFA 0.36s · RTFx 16.9 · 피크 RAM 2.65GB + VRAM 1.35GB | 수십 초 | $0.40/h = $288/월(24/7) · 켜 둔 시간만 분 단위 과금 |
| Render Starter 0.5c/512MB · Standard 1c/2GB | 0.5~2GB | — | **불가** — MeloTTS 모델 로드만 1.3GB(RSS), OpenVoice 피크 2.78GB. 이 배치로는 OOM | — | — | $7 · $25/월 |
| Render 2c/4GB | 2 vCPU / 4GB | — | **가능하지만 빠듯**(Melo+OpenVoice 동시 피크 ~3GB+) — 실측 필요 | CPU | 수십 초 | $85/월 |
| Modal (서버리스) | 요청 지정 | T4 16GB | 가능 | T4 GPU 초당 $0.000150 | 컨테이너 기동+모델 로드(모델 로드도 과금) | 쓰는 초만 과금. 1회 10초 요청+60초 유휴 기본이면 약 $0.01/요청 수준 |
| RunPod Serverless | 요청 지정 | 16GB급 $0.58/h~ | 가능 | L4/3090 24GB $0.75/h | worker 시작·모델 로드 과금, FlashBoot | 쓰는 초만 과금(최소 16GB $0.58/h) |
| Vast.ai | 표에 따라 | T4 16GB $0.14/h~ · RTX 3090 $0.20/h(중앙값) · 4090 $0.29~$0.46/h | 가능 | GPU | 인스턴스 시작 | 시간당 과금. 24/7이면 T4 $100~$150/월 수준 |

- **최소 권장 사양**: OpenVoice V2 포함 CPU 전용은 **RAM 4GB+ (권장 8GB+), 2~4 vCPU**.
  GPU를 쓰면 **T4 16GB · 4 vCPU · RAM 15GB**(HF T4 small / 저가 GPU Far)가 가장 단순합니다.
- **무료 2GB 컨테이너(이 저장소 샌드박스)에서는 불가**: MeloTTS 모델 로드(RSS 1,299MB)까지는 되지만 합성에서
  `memory allocation of 67090136 bytes failed` → `Aborted`(exit 134). OpenVoice V2는 피크 RAM 2.78GB(공개 벤치)로 더 큼.
  그래서 이 샌드박스 검증에서는 STT(Silero VAD + faster-whisper)와 서버 정책·동의 게이트·동시성·타임아웃·폴백을
  실제로/가짜 엔진으로 검증하고, **MeloTTS 합성·OpenVoice V2 실변환은 BLOCKED**로 분리한다.
- 상세 비교·출처·실측은 최종 보고서 `downloads/v15-voice-server-openvoice-report.md`에 있다.

## 기준 음성 등록 시 동의·권한 규칙

- 필수: `consent_confirmed=true` · `owner` · `license` · `purpose`. 하나라도 없으면 422와 함께 `missing` 목록을 돌려준다.
- `license`: `self_recorded`(본인 녹음) · `licensed` · `written_consent` · `cc0` · `public_domain`.
- `voice_id`: `^[a-z0-9][a-z0-9_-]{0,63}$`만. 경로 이동 금지. 저장 이름은 `{voice_id}.wav` 하나뿐이다.
- WAV(PCM, 8~48kHz, 0.5초 이상, 20MB 이하)만 받는다. 임시 파일에 쓰고 `os.replace`로 원자 교체, 권한 `0600`.
- `{voice_id}.meta.json`에 sha256을 저장해 읽을 때 다시 검증한다. 바뀌면 그 기준 음성은 쓰지 않는다.
- 백엔드 `OpenVoiceAdapter`와 같은 폴더의 `{voice_id}.wav.consent.json` sidecar를 읽을 수 있다.

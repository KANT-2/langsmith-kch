---
title: 떼돈 0원 무료 음성 (TTS·STT)
emoji: 🎙️
colorFrom: indigo
colorTo: green
sdk: gradio
sdk_version: 6.34.0
app_file: app.py
python_version: "3.12"
startup_duration_timeout: 30m
pinned: false
short_description: 0원 무료 한국어 음성 STT·TTS — HF 무료 Space (PRO 없음)
---

# 떼돈 v1.5 — 0원 무료 음성 (HF 무료 Gradio Space)

유료 API·유료 GPU·HF PRO 없이 CPU에서 도는 한국어 음성 서버입니다. 모델은 공개 오픈소스
(MeloTTS KR · faster-whisper · Silero VAD · 선택 OpenVoice V2)이고, 사용자 API 키가 필요 없습니다.
실패해도 유료 음성 API로 자동 전환하지 않고 **브라우저 TTS → 글** 순서로 내려갑니다.

## 이 Space가 쓰는 무료 하드웨어 (2026-12 HF 문서 기준)

- 무료 개인 계정은 **ZeroGPU Gradio Space를 최대 2개**까지 무료 호스팅할 수 있어요
  (이메일 인증·계정 30일 이상). CPU Basic Gradio/Docker Space 생성은 PRO(유료)가 필요해서,
  무료 계정에서는 **ZeroGPU(`zero-a10g`) Gradio SDK**가 유일한 무료 Gradio 경로입니다.
- ZeroGPU는 `@spaces.GPU` 함수가 최소 1개 있어야 시작해요. 이 앱은 **무동작 핑 함수**(`gpu_probe`)만
  두고 음성 합성·전사는 전부 CPU에서 합니다 — 핑 버튼을 누르지 않으면 GPU 할당을 요청하지 않아요.
- 무료 하드웨어는 약 **48시간 무사용이면 잠들고**, 첫 요청이 오면 자동으로 깨어납니다(콜드스타트).
  모델은 **첫 요청 때 불러오는 지연 로딩**이라 첫 합성/전사가 수십 초~수 분 걸릴 수 있어요.
- 50GB 디스크는 재시작 때 비워집니다(모델은 다시 받고, 등록한 기준 음성도 사라짐).
- MeloTTS 본체는 의존성 메타데이터 충돌로 requirements.txt에 못 넣어서, 첫 기동 때 `pip install --no-deps`로
  한 번 설치합니다(인터넷 443 필요 · 실패해도 앱은 뜨고 합성은 브라우저 TTS로 내려감 · `MELOTTS_RUNTIME_INSTALL=0`으로 끔).
- 동시 요청은 **1명**(대기열 소수, 넘으면 429 / 대기 초과 503 / 처리 초과 504).

## 엔드포인트

| 메서드 · 경로 | 하는 일 |
|---|---|
| `GET /health` | 상태·콜드스타트·메모리·한도·유휴 휴면 안내(JSON, 인증 없음) |
| `POST /synthesize` | JSON `{text, profile, openvoice}` → `audio_base64` JSON |
| `POST /transcribe` | multipart `file`(+`language`) → 전사 JSON |
| `POST /voices/reference` | 기준 음성 등록(WAV + 동의·권한 4개 필수) · `GET /voices` |
| `POST /gradio_api/call/{synthesize\|transcribe\|health}` | Gradio REST — `{"data": [...]}` → `event_id` → `GET /gradio_api/call/{api}/{event_id}`(SSE) |
| `/` | Gradio 화면(상태 · 문장 읽기 · 말→글) |

`VOICE_SERVER_TOKEN` Secret을 넣으면 `/synthesize`·`/transcribe`·`/voices*`가
`Authorization: Bearer <토큰>`을 요구합니다(상태 `/health`는 열림). 공개 Space에서는 토큰을 권장합니다.

## 올리는 방법

저장소 루트에서:

```bash
python hf_space/prepare_upload.py /tmp/ttedon-voice-space   # hf_space/ + voice_server/ 를 Space용 한 폴더로
# 만든 폴더를 HF Space 저장소(huggingface.co/new-space → SDK Gradio → 하드웨어 ZeroGPU)에 올립니다.
```

자세한 체크리스트·한계·비교는 저장소 `docs/voice/FREE_0KRW_VOICE_ARCHITECTURE.md`에 있습니다.

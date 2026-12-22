"""오픈소스 로컬 음성 Provider (API 호출료 없음, 서버 CPU·메모리 사용).

- STT: faster-whisper (CTranslate2, CPU int8 기본, 한국어 language="ko") — ``FasterWhisperAdapter``
- TTS: MeloTTS 한국어(KR) — ``MeloTTSAdapter`` (라이선스 MIT)
- OpenVoice V2 톤 변환은 ``OpenVoiceAdapter`` 후보(권한 확보 음성 필요 → 미연결)
- VAD: faster-whisper ``vad_filter=True`` + ``app.voice.vad`` 자체 음량 VAD(발화 없는 업로드 거절)
- 브라우저 fallback: 서버 provider가 없거나 실패하면 화면은 Web Speech로 간다
  (``app.voice.capabilities.voice_fallback_plan`` · frontend ``lib/voice-play.ts``)

어댑터 계약은 ``app/voice/adapters.py``에 있다. 의존성은 선택 설치:
``uv pip install -r requirements-voice-local.txt`` (uv.lock·Render 이미지에 넣지 않음).
모델 파일은 처음 쓸 때 Hugging Face에서 내려받는다(수백 MB). 없거나 막히면 available()=False → 503.
원본 음성은 메모리에서만 처리하고 디스크에 남기지 않는다(TTS 임시 wav는 즉시 삭제).
금액·날짜 인식 결과는 글자로만 돌려준다. 기록 변경은 사용자가 확인한 뒤 기존 API로만 일어난다.
"""

from __future__ import annotations

from .adapters import FasterWhisperAdapter, MeloTTSAdapter, adapter_catalog
from .provider import (
    SpeechResult,
    STTProvider,
    TranscriptionResult,
    TTSProvider,
)


class LocalVoiceProvider(STTProvider, TTSProvider):
    name = "local"

    def __init__(
        self,
        *,
        stt_model: str = "small",
        device: str = "cpu",
        compute_type: str | None = None,
        tts_speed: float = 1.0,
    ) -> None:
        # 기본 정밀도: CPU는 int8, CUDA는 float16 (adapters.FasterWhisperAdapter 문서와 같은 값)
        resolved = compute_type or ("float16" if str(device).startswith("cuda") else "int8")
        self.stt_model, self.device, self.compute_type, self.tts_speed = (
            stt_model,
            device,
            resolved,
            tts_speed,
        )
        self._stt = FasterWhisperAdapter(model=stt_model, device=device, compute_type=resolved)
        self._tts = MeloTTSAdapter(device=device, speed=tts_speed)

    @staticmethod
    def available() -> dict[str, bool]:
        """설치 여부만 본다 (모델 다운로드는 첫 호출 때)."""
        return {
            "stt": FasterWhisperAdapter.is_installed(),
            "tts": MeloTTSAdapter.is_installed(),
        }

    @staticmethod
    def adapters() -> list[dict]:
        return adapter_catalog()

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        if not self.available()["stt"]:
            from .provider import VoiceProviderError

            raise VoiceProviderError("stt_unavailable", "faster_whisper not installed")
        return self._stt.transcribe(data, language=language or "ko", vad_filter=True, beam_size=1)

    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult:
        if not self.available()["tts"]:
            from .provider import VoiceProviderError

            raise VoiceProviderError("tts_unavailable", "melo not installed")
        return self._tts.synthesize(text, voice=voice, instructions=instructions)

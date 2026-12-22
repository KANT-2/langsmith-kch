"""HF 무료 Gradio Space 엔트리 — 떼돈 v1.5 0원 음성.

HF Gradio Space는 이 파일을 ``python app.py``로 실행한다. 한 프로세스(uvicorn)가 마운트된
FastAPI 앱을 7860 포트에 띄우고, 그 안에서 Gradio 화면(``/``)과
``/gradio_api/call/{synthesize|transcribe|health}`` ·
REST ``/health``·``/synthesize``·``/transcribe``가 함께 돈다.

- **0원**: 유료 API·유료 GPU·HF PRO 없음. 모델은 공개 오픈소스(MeloTTS KR · faster-whisper ·
  Silero VAD · 선택 OpenVoice V2)이고 사용자 API 키가 0개다.
- **ZeroGPU 무료 하드웨어(``zero-a10g``)**: 2026-12 기준 무료 개인 계정은 CPU Basic Gradio
  Space를 만들 수 없고 ZeroGPU Gradio Space를 최대 2개까지 무료로 호스팅할 수 있다. ZeroGPU는
  ``@spaces.GPU`` 함수가 최소 1개 필요해서 **무동작 핑 함수**(``gpu_probe``)만 붙였다.
  음성 합성·전사는 CPU에서 돌기 때문에 이 핑을 누르지 않으면 GPU 할당을 요청하지 않는다
  (무료 일일 GPU 한도 소모 없음).
- ``import spaces``는 torch보다 먼저 해야 한다(ZeroGPU 규칙). 로컬·CI에는 ``spaces`` 패키지가 없어
  그때만 조용히 넘어간다.
- ``VOICE_SERVER_DEVICE=cpu``를 강제한다 — ZeroGPU 메인 프로세스는 torch CUDA를 에뮬레이션하므로
  ``auto``에 맡기면 엔진이 가짜 CUDA를 고를 수 있다.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# MeloTTS는 setup 메타데이터가 transformers==4.27.4·librosa==0.9.1·gradio 같은 구버전/관리 패키지를
# 고정해 requirements.txt에 넣으면 이 앱의 고정 버전과 충돌한다. 그래서 Space 첫 기동(<main>) 때
# `pip install --no-deps git+…MeloTTS@commit`을 한 번만 시도한다. 실패해도 앱은 그대로 뜨고,
# 합성은 정직하게 tts_unavailable → 브라우저 TTS(→ 켰으면 edge-tts 폴백)로 내려간다.
MELOTTS_COMMIT = "209145371cff8fc3bd60d7be902ea69cbdb7965a"


def _ensure_melotts() -> bool:
    """MeloTTS가 없으면 런타임에 --no-deps로 한 번 설치한다(이미 있으면 그대로 True)."""
    flag = (os.environ.get("MELOTTS_RUNTIME_INSTALL", "1") or "").strip().lower()
    if flag in ("0", "false", "off", "no"):
        return False
    try:
        if importlib.util.find_spec("melo") is not None:
            return True
    except (ImportError, ValueError):
        pass
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-deps",
        "--disable-pip-version-check",
        f"git+https://github.com/myshell-ai/MeloTTS.git@{MELOTTS_COMMIT}",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=int(os.environ.get("MELOTTS_INSTALL_TIMEOUT_S", "300")),
        )
    except Exception as e:  # noqa: BLE001 — 설치 실패가 앱 기동을 막지 않는다
        print(f"[melo] runtime install error: {type(e).__name__}: {e}", flush=True)
        return False
    if proc.returncode != 0:
        print(
            f"[melo] runtime install failed rc={proc.returncode}: "
            f"{(proc.stderr or proc.stdout or '')[-400:]}",
            flush=True,
        )
        return False
    print("[melo] MeloTTS runtime install ok (--no-deps)", flush=True)
    return True


# ZeroGPU: torch / CUDA를 만지기 전에 spaces를 먼저 import한다(HF 런타임에는 기본 설치).
try:
    import spaces  # type: ignore[import-not-found]
except ModuleNotFoundError:  # 로컬·CI에는 없는 패키지
    spaces = None

# 무료 경로는 CPU만 쓴다(가짜 CUDA 선택 방지). 캐시는 Space의 지속되지 않는 디스크에 둔다.
os.environ.setdefault("VOICE_SERVER_DEVICE", "cpu")
os.environ.setdefault("VOICE_SERVER_CACHE_DIR", str(HERE / ".voice-cache"))
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

from voice_server.config import VoiceServerConfig  # noqa: E402
from voice_server.gradio_app import create_gradio_app  # noqa: E402

gpu_probe = None
if spaces is not None:

    @spaces.GPU(duration=1)
    def gpu_probe() -> str:  # type: ignore[no-redef]
        """ZeroGPU 연결 확인용 무동작 함수 — 음성 합성·전사는 CPU에서 하고 GPU를 쓰지 않는다."""
        return "cpu-only voice ok (gpu not needed)"


config = VoiceServerConfig.from_env()
app = create_gradio_app(config, gpu_probe=gpu_probe)
demo = getattr(app.state, "gradio_demo", None)


if __name__ == "__main__":
    import uvicorn

    _ensure_melotts()  # Space 첫 기동: MeloTTS가 없으면 --no-deps로 한 번 설치(실패해도 계속)
    port = int(os.environ.get("GRADIO_SERVER_PORT") or os.environ.get("PORT") or "7860")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")

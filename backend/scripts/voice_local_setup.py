"""무료 로컬 음성(faster-whisper · MeloTTS · Silero VAD) 설치·모델 캐시 준비 스크립트 (F01).

    cd backend
    uv run python scripts/voice_local_setup.py --check   # 설치 상태만 확인 (없으면 종료 코드 2)
    uv run python scripts/voice_local_setup.py --download       # 모델을 캐시 폴더에 미리 받기
    uv run python scripts/voice_local_setup.py --download --cache-dir D:\\ttedon-voice

Windows PowerShell 원본 명령은 ``--print-commands``로 출력한다. 이 스크립트는:
- 실제로 패키지를 불러 성공한 것만 "받음"으로 기록한다 (가짜 성공·mock 측정 없음)
- 모델 캐시를 VOICE_MODEL_CACHE(기본: OS별 캐시 폴더) 아래 한곳에 모은다
- OpenVoice V2는 체크포인트·동의 음성이 있어야만 쓰므로 설치 대상에서 빼고 상태만 알린다
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import platform
import sys
import time
from typing import Any

CORE = ("faster_whisper", "melo")
OPTIONAL = ("silero_vad", "openvoice")
PROJECT_BACKEND = pathlib.Path(__file__).resolve().parents[1]


def default_cache_dir() -> pathlib.Path:
    env = (os.environ.get("VOICE_MODEL_CACHE") or "").strip()
    if env:
        return pathlib.Path(env).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home() / "AppData" / "Local")
        return pathlib.Path(base) / "ttedon-voice"
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Caches" / "ttedon-voice"
    xdg = os.environ.get("XDG_CACHE_HOME") or str(pathlib.Path.home() / ".cache")
    return pathlib.Path(xdg) / "ttedon-voice"


def _installed(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def _version(module_name: str) -> str | None:
    try:
        from importlib.metadata import version

        return version(module_name.replace("_", "-"))
    except Exception:  # noqa: BLE001
        return None


def cache_layout(cache_dir: pathlib.Path) -> dict[str, str]:
    return {
        "root": str(cache_dir),
        "whisper": str(cache_dir / "whisper"),
        "melo": str(cache_dir / "melo"),
        "silero": str(cache_dir / "silero"),
        "openvoice": str(cache_dir / "openvoice"),
    }


def install_commands(shell: str = "powershell") -> list[str]:
    if shell == "powershell":
        return [
            "cd backend",
            "py -3.12 -m pip install uv  # 없으면 한 번만",
            "uv pip install -r requirements-voice-local.txt",
            "uv pip install silero-vad  # 선택: 발화 감지 (없으면 음량 VAD)",
            '$env:VOICE_MODEL_CACHE = "$env:LOCALAPPDATA\\ttedon-voice"',
            "uv run python scripts\\voice_local_setup.py --download",
            "uv run python scripts\\voice_local_check.py --out ..\\docs\\pm\\runs\\voice_local",
        ]
    return [
        "cd backend",
        "uv pip install -r requirements-voice-local.txt",
        "uv pip install silero-vad  # 선택: 발화 감지 (없으면 음량 VAD)",
        'export VOICE_MODEL_CACHE="$HOME/.cache/ttedon-voice"',
        "uv run python scripts/voice_local_setup.py --download",
        "uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local",
    ]


def platform_notes() -> dict[str, Any]:
    return {
        "system": platform.system() or os.name,
        "machine": platform.machine(),
        "python": platform.python_version(),
        "is_windows": os.name == "nt",
        "cpu_gpu": {
            "cpu": "faster-whisper는 device=cpu·compute_type=int8, MeloTTS는 device=cpu (기본)",
            "gpu": "NVIDIA CUDA가 있으면 VOICE_LOCAL_DEVICE=cuda·compute_type=float16 "
            "(정확한 메모리는 사용자 PC에서 voice_local_check가 기록)",
            "ram_note": "small 모델 + torch는 1~2GB 이상 RAM을 쓴다. Render 무료 인스턴스보다 "
            "사용자 PC·별도 음성 서버에 두는 것을 권장",
        },
        "windows": {
            "long_paths": "경로 260자 제한을 피하려 VOICE_MODEL_CACHE를 C:\\ttedon-voice처럼 짧게",
            "powershell": "Set-ExecutionPolicy -Scope CurrentUser RemoteSigned (스크립트 실행 시)",
            "melo_note": "MeloTTS는 git+https 설치라 git for Windows가 PATH에 있어야 한다",
            "mic": "마이크 권한은 브라우저(https·localhost)에서 허용, 서버는 마이크를 쓰지 않는다",
        },
    }


def collect_status(cache_dir: pathlib.Path | None = None) -> dict[str, Any]:
    cache = cache_dir or default_cache_dir()
    packages: dict[str, dict[str, Any]] = {}
    for name in (*CORE, *OPTIONAL):
        ok = _installed(name)
        packages[name] = {"installed": ok, "version": _version(name) if ok else None}
    missing_core = [n for n in CORE if not packages[n]["installed"]]
    return {
        "cache_dir": str(cache),
        "dirs": cache_layout(cache),
        "packages": packages,
        "core_ready": not missing_core,
        "missing_core": missing_core,
        "optional_installed": [n for n in OPTIONAL if packages[n]["installed"]],
        "platform": platform_notes(),
    }


def download_models(
    cache_dir: pathlib.Path,
    *,
    stt_model: str = "small",
    load_whisper: Any = None,
    load_melo: Any = None,
    load_silero: Any = None,
) -> list[dict[str, Any]]:
    """실제 패키지로 모델을 받아 캐시 폴더에 둔다. 실패는 그대로 기록(가짜 성공 없음)."""
    dirs = cache_layout(cache_dir)
    for path in dirs.values():
        pathlib.Path(path).mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    if not _installed("faster_whisper"):
        results.append({"name": "faster-whisper", "ok": False, "error": "not installed"})
    else:
        t0 = time.monotonic()
        try:
            if load_whisper is None:
                from faster_whisper import WhisperModel

                WhisperModel(
                    stt_model, device="cpu", compute_type="int8", download_root=dirs["whisper"]
                )
            else:
                load_whisper(stt_model, dirs["whisper"])
            results.append(
                {
                    "name": "faster-whisper",
                    "ok": True,
                    "model": stt_model,
                    "dir": dirs["whisper"],
                    "ms": round((time.monotonic() - t0) * 1000, 1),
                }
            )
        except Exception as e:  # noqa: BLE001
            results.append({"name": "faster-whisper", "ok": False, "error": type(e).__name__})

    if not _installed("melo"):
        results.append({"name": "melotts-kr", "ok": False, "error": "not installed"})
    else:
        t0 = time.monotonic()
        try:
            old = os.environ.get("MELO_CACHE_DIR")
            os.environ["MELO_CACHE_DIR"] = dirs["melo"]
            try:
                if load_melo is None:
                    from melo.api import TTS

                    TTS(language="KR", device="cpu")
                else:
                    load_melo(dirs["melo"])
            finally:
                if old is None:
                    os.environ.pop("MELO_CACHE_DIR", None)
                else:
                    os.environ["MELO_CACHE_DIR"] = old
            results.append(
                {
                    "name": "melotts-kr",
                    "ok": True,
                    "dir": dirs["melo"],
                    "ms": round((time.monotonic() - t0) * 1000, 1),
                }
            )
        except Exception as e:  # noqa: BLE001
            results.append({"name": "melotts-kr", "ok": False, "error": type(e).__name__})

    if _installed("silero_vad"):
        t0 = time.monotonic()
        try:
            if load_silero is None:
                from silero_vad import load_silero_vad

                load_silero_vad()
            else:
                load_silero(dirs["silero"])
            results.append(
                {
                    "name": "silero-vad",
                    "ok": True,
                    "dir": dirs["silero"],
                    "ms": round((time.monotonic() - t0) * 1000, 1),
                }
            )
        except Exception as e:  # noqa: BLE001
            results.append({"name": "silero-vad", "ok": False, "error": type(e).__name__})
    else:
        results.append(
            {
                "name": "silero-vad",
                "ok": False,
                "skipped": "optional",
                "error": "not installed (음량 VAD로 대체)",
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="무료 로컬 음성 설치·모델 캐시 준비")
    ap.add_argument("--check", action="store_true", help="설치 상태만 확인")
    ap.add_argument("--download", action="store_true", help="모델을 캐시 폴더에 미리 받기")
    ap.add_argument("--cache-dir", type=pathlib.Path, default=None)
    ap.add_argument("--stt-model", default=os.environ.get("VOICE_LOCAL_STT_MODEL", "small"))
    ap.add_argument("--print-commands", action="store_true")
    ap.add_argument("--shell", choices=("powershell", "bash"), default="powershell")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.print_commands:
        print("\n".join(install_commands(args.shell)))
        return 0
    cache = args.cache_dir or default_cache_dir()
    status = collect_status(cache)
    out: dict[str, Any] = {"status": status}
    code = 0 if status["core_ready"] else 2
    if args.download:
        if not status["core_ready"]:
            out["downloaded"] = []
            out["note"] = "핵심 패키지(faster-whisper·MeloTTS)가 없어 받지 않았어요"
            code = 2
        else:
            results = download_models(cache, stt_model=args.stt_model)
            out["downloaded"] = results
            ok_core = all(r["ok"] for r in results if r["name"] in ("faster-whisper", "melotts-kr"))
            code = 0 if ok_core else 1
            manifest = cache / "voice_setup_manifest.json"
            manifest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            out["manifest"] = str(manifest)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"cache: {cache}")
        for name, info in status["packages"].items():
            print(
                f"  {name}: {'설치됨' if info['installed'] else '없음'}"
                + (f" ({info['version']})" if info["version"] else "")
            )
        if "downloaded" in out:
            for r in out["downloaded"]:
                print(f"  download {r['name']}: {'ok' if r['ok'] else r.get('error')}")
        if code == 2:
            print("필요한 패키지가 없어요. --print-commands 로 설치 명령을 확인하세요.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

"""HF 무료 Gradio Space 배포 폴더(hf_space/) 계약 — PRO 없음 · 0원 · 비밀 0개.

- README 프런트매터(SDK Gradio · app_file app.py · python 3.12 · short_description ≤60자).
- hf_space/requirements.txt: gradio · spaces · huggingface_hub(런타임 관리)는 적지 않고,
  torch==2.9.1(ZeroGPU 지원 목록 안) · faster-whisper · MeloTTS KR 의존성을 유지한다.
- hf_space/app.py: torch보다 먼저 `import spaces`, 무동작 ZeroGPU 핑(gpu_probe)만 사용 ·
  음성 엔진은 CPU 고정(`VOICE_SERVER_DEVICE=cpu`) · 유료 API·키 없음.
- prepare_upload.py: hf_space/ + voice_server/ 를 한 폴더로 복사(Dockerfile·캐시 제외, 비밀 0).
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HF_SPACE = REPO_ROOT / "hf_space"
ALLOWED_COLORS = {"red", "yellow", "green", "blue", "indigo", "purple", "pink", "gray"}


def _front_matter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, "README.md에 YAML 프런트매터가 없어요"
    out: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip().strip('"')
    return out


def _prepare_module():
    spec = importlib.util.spec_from_file_location(
        "hf_space_prepare_upload", HF_SPACE / "prepare_upload.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_hf_space_required_files_and_readme_front_matter():
    for name in ("README.md", "app.py", "requirements.txt", "packages.txt", "prepare_upload.py"):
        assert (HF_SPACE / name).is_file(), name
    fm = _front_matter((HF_SPACE / "README.md").read_text(encoding="utf-8"))
    assert fm["sdk"] == "gradio" and fm["app_file"] == "app.py"
    assert re.match(r"^\d+\.\d+\.\d+$", fm["sdk_version"]), fm["sdk_version"]
    assert fm["python_version"] == "3.12"
    assert fm["title"] and fm["emoji"]
    assert fm["colorFrom"] in ALLOWED_COLORS and fm["colorTo"] in ALLOWED_COLORS
    assert 0 < len(fm["short_description"]) <= 60
    assert "ZeroGPU" in (HF_SPACE / "README.md").read_text(encoding="utf-8")


def test_hf_space_requirements_keep_free_cpu_stack_without_managed_packages():
    active = [
        line.strip()
        for line in (HF_SPACE / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    names = [re.split(r"[=<>!~\[ ]", line, maxsplit=1)[0].lower() for line in active]
    assert "gradio" not in names and "spaces" not in names
    assert "huggingface_hub" not in names  # HF Gradio Space 런타임이 관리
    assert "torch==2.9.1" in active and "torchaudio==2.9.1" in active  # ZeroGPU 지원 목록 안
    joined = "\n".join(active)
    for needle in ("faster-whisper==", "silero-vad==", "fastapi==", "uvicorn[standard]=="):
        assert needle in joined, needle
    lowered = joined.lower()
    # openai-whisper(OpenVoice 의존성, 오픈소스 패키지)는 있지만 유료 OpenAI 음성 API·키는 없다
    for paid in ("api.openai", "openai_api", "elevenlabs", "azure-cognitiveservices"):
        assert paid not in lowered, paid
    packages = (HF_SPACE / "packages.txt").read_text(encoding="utf-8")
    for apt in ("ffmpeg", "libsndfile1", "build-essential", "git"):
        assert apt in packages


def test_hf_space_app_imports_spaces_first_and_keeps_voice_on_cpu():
    src = (HF_SPACE / "app.py").read_text(encoding="utf-8")
    assert "import spaces" in src
    assert src.index("import spaces") < src.index("voice_server.gradio_app")
    assert "@spaces.GPU(duration=1)" in src and "def gpu_probe" in src
    assert "VOICE_SERVER_DEVICE" in src and '"cpu"' in src
    assert "create_gradio_app(config, gpu_probe=gpu_probe)" in src
    assert "GRADIO_SERVER_PORT" in src and "uvicorn.run" in src
    # MeloTTS 본체는 requirements.txt가 아니라 첫 기동 때 --no-deps로 한 번 설치한다(실패해도 계속)
    assert "--no-deps" in src and "MeloTTS.git@" in src and "MELOTTS_RUNTIME_INSTALL" in src
    assert "_ensure_melotts()" in src
    for forbidden in ("api.openai.com", "OPENAI_API_KEY", "HF_TOKEN", "sk-"):
        assert forbidden not in src, forbidden


def test_prepare_upload_stages_free_space_folder_without_dockerfile_or_secrets(tmp_path):
    module = _prepare_module()
    dst = tmp_path / "space"
    manifest = module.prepare(dst)
    assert (dst / "app.py").is_file() and (dst / "README.md").is_file()
    assert (dst / "requirements.txt").is_file() and (dst / "packages.txt").is_file()
    staged = dst / "voice_server"
    assert (staged / "gradio_app.py").is_file()
    assert (staged / "engines" / "edge_tts.py").is_file()
    assert (staged / "engines" / "tts.py").is_file()
    assert not (staged / "Dockerfile").exists()
    assert not (staged / "requirements.txt").exists()
    assert not list(dst.rglob("*.pyc")) and not list(dst.rglob("__pycache__"))
    assert not list(dst.rglob(".env"))
    manifest_file = json.loads((dst / "UPLOAD_MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest_file["free_only"] is True and manifest_file["paid_apis"] == []
    assert manifest_file["secrets_included"] is False
    assert manifest == manifest_file

    # 비밀로 보이는 값이 복사된 폴더에 없어야 한다
    blob = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in dst.rglob("*")
        if p.is_file() and p.suffix in (".py", ".txt", ".md", ".json")
    )
    assert not re.search(r"sk-[A-Za-z0-9_-]{16,}", blob)
    assert not re.search(r"hf_[A-Za-z0-9]{20,}", blob)
    assert not re.search(r"lsv2_[A-Za-z0-9_]{10,}", blob)

    # 비어 있지 않으면 --force 없이는 덮어쓰지 않는다
    with pytest.raises(SystemExit):
        module.prepare(dst)
    module.prepare(dst, force=True)

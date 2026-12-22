"""scripts/voice_env_setup.ps1 계약 검사 (PowerShell 없이 정적 검사 + 병합 규칙 시뮬레이션).

이 컨테이너(CI 포함)에는 PowerShell이 없어 .ps1을 실행할 수 없다. 스크립트가 지켜야 할
규칙(기존 .env 보존·빠진 키만 추가·백업·UTF-8 BOM 없음·미리보기·CPU/CUDA 구분·캐시 재사용·
설치·점검 실행)을 문구로 확인하고, 같은 병합 알고리즘을 Python으로 옮겨
.env.example에 대해 검증한다.
"""

from __future__ import annotations

import re

from app.config import ROOT_DIR, Settings

SCRIPT = ROOT_DIR / "backend" / "scripts" / "voice_env_setup.ps1"
EXAMPLE = ROOT_DIR / ".env.example"

TEMPLATE_RE = re.compile(r"^([A-Z][A-Z0-9_]+)=(.*)$")
EXISTING_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")
COMMENTED_RE = re.compile(r"^\s*#\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")


def test_script_exists_and_has_safety_contracts():
    text = SCRIPT.read_text(encoding="utf-8")
    for token in (
        "New-Object System.Text.UTF8Encoding($false)",  # BOM 없는 UTF-8
        ".bak-$stamp",  # 타임스탬프 백업
        "[switch]$PreviewOnly",  # 미리보기
        "nvidia-smi",  # CPU/CUDA 자동 구분
        "VOICE_MODEL_CACHE = $CacheDir",
        "HF_HOME",  # 모델 캐시 재사용
        "requirements-voice-local.txt",
        "silero-vad",
        "voice_local_setup.py --download",
        "voice_local_check.py",
        "^([A-Z][A-Z0-9_]+)=(.*)$",  # 활성 대입만 템플릿
        "'^\\s*#\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*='",  # 주석 키도 '있는 키'로 본다
    ):
        assert token in text, token
    assert not SCRIPT.read_bytes().startswith(b"\xef\xbb\xbf")  # 스크립트 자체도 BOM 없음
    assert text.count("{") == text.count("}")


def _template() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        m = TEMPLATE_RE.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = line
    return out


def _merge(env_text: str, template: dict[str, str], overrides: dict[str, str]):
    """.ps1 Update-EnvFromExample 과 같은 규칙(기존 파일용): 빠진 키만 추가."""
    lines = re.split(r"\r?\n", env_text)
    existing = set()
    for line in lines:
        m = EXISTING_RE.match(line) or COMMENTED_RE.match(line)
        if m:
            existing.add(m.group(1))
    missing, added = [], []
    for key, line in template.items():
        if key in existing:
            continue
        line = f"{key}={overrides[key]}" if key in overrides else line
        missing.append(line)
        added.append(key)
    if not missing:
        return env_text, added
    header = "# ── 자동 추가: .env.example에 있던 빠진 키 (stamp) ──"
    text = "\r\n".join(lines).rstrip() + "\r\n\r\n" + header + "\r\n" + "\r\n".join(missing)
    return text + "\r\n", added


def test_merge_preserves_existing_and_adds_only_missing_keys():
    template = _template()
    assert len(template) == len(Settings.model_fields)
    original = (
        "# 메모\r\nOPENAI_API_KEY=sk-my-secret\r\nVOICE_PROVIDER=stub\r\n"
        "VOICE_LOCAL_DEVICE=cpu\r\n# VOICE_TTS_VOICE=coral\r\n"
    )
    merged, added = _merge(original, template, {"VOICE_MODEL_CACHE": "C:\\ttedon-voice"})
    assert merged.startswith(original.rstrip("\r\n"))
    assert "OPENAI_API_KEY=sk-my-secret" in merged
    assert "VOICE_LOCAL_DEVICE=cpu" in merged  # 기존 값은 감지값으로 덮지 않는다
    assert merged.count("VOICE_TTS_VOICE=") == 1  # 주석으로 둔 키는 건드리지 않는다
    assert "VOICE_LLM_ENABLED" in added and "VOICE_VAD_GATE" in added
    assert len(added) == len(template) - 4  # 활성 3 + 주석 1
    # 추가된 키는 .env.example 기본값(비밀은 빈칸)
    assert "OPENAI_MODEL=gpt-6-luna" in merged and "VOICE_LLM_ENABLED=auto" in merged
    # 멱등: 두 번째 실행은 아무것도 추가하지 않는다
    again, added2 = _merge(merged, template, {})
    assert added2 == [] and again == merged

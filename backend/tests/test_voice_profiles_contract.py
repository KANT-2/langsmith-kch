"""감정/속도 프리셋 계약 — 백엔드 ``app.voice.profiles`` ↔ 독립 음성 서버 ``voice_server.profiles``.

두 표가 배포 단위가 달라 파일을 나눴으므로, 값이 갈라지면 이 테스트가 먼저 깨진다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.voice import preferences as vprefs
from app.voice import profiles as backend_profiles

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from voice_server import profiles as server_profiles  # noqa: E402


def test_preset_tables_are_identical_between_backend_and_voice_server():
    assert backend_profiles.catalog() == server_profiles.catalog()
    assert backend_profiles.ALIASES == server_profiles.ALIASES
    assert backend_profiles.STYLE_TO_PROFILE == server_profiles.STYLE_TO_PROFILE
    assert set(backend_profiles.PROFILES) == {"calm", "warm", "urgent", "thinking"}


def test_required_aliases_cover_emotion_names_and_backend_styles():
    """calm/neutral · warm/reassuring · urgent/alert · thinking/briefing."""
    for alias, key in (
        ("calm", "calm"),
        ("neutral", "calm"),
        ("warm", "warm"),
        ("reassuring", "warm"),
        ("urgent", "urgent"),
        ("alert", "urgent"),
        ("thinking", "thinking"),
        ("briefing", "thinking"),
        # 백엔드 말하기 방식(STYLES) 키
        ("bright", "warm"),
        ("careful", "urgent"),
        ("relief", "warm"),
    ):
        assert backend_profiles.resolve_key(alias) == key
        assert server_profiles.resolve_key(alias) == key
    assert set(vprefs.STYLES) <= set(backend_profiles.STYLE_TO_PROFILE)


def test_presets_map_speed_and_tau_inside_documented_ranges():
    for key, preset in backend_profiles.PROFILES.items():
        assert 0.85 <= preset.speed <= 1.15, key  # 과장된 속도 변화 금지
        assert 0.15 <= preset.tau <= 0.5, key  # OpenVoice 기본 0.3 부근만
        assert preset.emotion in backend_profiles.EMOTIONS
    # urgent는 가장 빠르고 thinking은 가장 느리다
    speeds = {k: p.speed for k, p in backend_profiles.PROFILES.items()}
    assert speeds["urgent"] == max(speeds.values())
    assert speeds["thinking"] == min(speeds.values())


def test_resolve_priority_and_unknown_values():
    assert backend_profiles.resolve(profile="reassuring")[0] == "warm"
    assert backend_profiles.resolve(emotion="alert")[0] == "urgent"
    assert backend_profiles.resolve(style="careful")[0] == "urgent"
    assert backend_profiles.resolve(default="thinking") == ("thinking", None)
    assert server_profiles.resolve(profile="warm", emotion="alert")[0] == "warm"
    with pytest.raises(ValueError, match="unknown_profile"):
        backend_profiles.resolve(profile="excited")
    with pytest.raises(ValueError, match="unknown_emotion"):
        server_profiles.resolve(emotion="excited")
    with pytest.raises(ValueError, match="unknown_style"):
        server_profiles.resolve(style="shout")


def test_resolve_for_call_reads_instructions_and_voice_names():
    assert (
        backend_profiles.resolve_for_call(voice="alloy", instructions=vprefs.STYLES["careful"])
        == "urgent"
    )
    assert backend_profiles.resolve_for_call(
        voice="alloy", instructions=vprefs.STYLES["bright"]
    ) == ("warm")
    assert backend_profiles.resolve_for_call(voice="thinking") == "thinking"
    assert backend_profiles.resolve_for_call(voice="alloy") == "calm"
    assert backend_profiles.resolve_for_call(voice="alloy", default="warm") == "warm"

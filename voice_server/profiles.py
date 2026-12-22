"""상황별 감정·속도 프리셋 (calm/neutral · warm/reassuring · urgent/alert · thinking/briefing).

같은 표가 백엔드 ``backend/app/voice/profiles.py``에도 있다(독립 배포를 위해 복사).
두 표가 갈라지지 않게 ``backend/tests/test_voice_profiles_contract.py``가 동등성을 검사한다.

- ``speed``: MeloTTS 합성 속도 배율 (1.0 = 기본)
- ``tau``: OpenVoice V2 ``ToneColorConverter.convert(..., tau=)`` 톤 색 변환 강도
  (기본 0.3, 클수록 기준 음색에 가까움)
- ``pitch``: 반음 힌트(메타데이터). MeloTTS·OpenVoice V2 공개 API에는 pitch 인자가 없어
  실제 소리에는 ``speed``·``tau``로만 반영하고, 응답 메타에 의도한 값을 남긴다(과장 금지).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class VoiceProfile:
    key: str  # 정식 이름: calm | warm | urgent | thinking
    emotion: str  # 같은 뜻의 감정 이름: neutral | reassuring | alert | briefing
    speed: float
    tau: float
    pitch: float  # 반음 힌트 (메타데이터)
    style: str  # 백엔드 말하기 방식(STYLES) 키 중 대표
    description: str

    def as_dict(self) -> dict:
        return asdict(self)


PROFILES: dict[str, VoiceProfile] = {
    "calm": VoiceProfile(
        key="calm",
        emotion="neutral",
        speed=0.97,
        tau=0.30,
        pitch=0.0,
        style="calm",
        description="차분하고 또박또박, 기본 속도",
    ),
    "warm": VoiceProfile(
        key="warm",
        emotion="reassuring",
        speed=0.95,
        tau=0.35,
        pitch=0.02,
        style="bright",
        description="부드럽고 다정하게, 조금 천천히",
    ),
    "urgent": VoiceProfile(
        key="urgent",
        emotion="alert",
        speed=1.08,
        tau=0.25,
        pitch=0.04,
        style="careful",
        description="중요한 일을 놓치지 않게 또렷하고 조금 빠르게",
    ),
    "thinking": VoiceProfile(
        key="thinking",
        emotion="briefing",
        speed=0.93,
        tau=0.30,
        pitch=-0.02,
        style="calm",
        description="정리하듯 차분히, 가장 느리게",
    ),
}

# 정식 이름·감정 이름·백엔드 STYLES 키를 모두 받아 정식 이름 하나로 모은다.
ALIASES: dict[str, str] = {
    "calm": "calm",
    "neutral": "calm",
    "warm": "warm",
    "reassuring": "warm",
    "bright": "warm",
    "relief": "warm",
    "urgent": "urgent",
    "alert": "urgent",
    "careful": "urgent",
    "thinking": "thinking",
    "briefing": "thinking",
}

PROFILE_KEYS: tuple[str, ...] = tuple(PROFILES)
EMOTIONS: tuple[str, ...] = tuple(p.emotion for p in PROFILES.values())

# 백엔드 preferences.STYLES 키 → 프리셋
STYLE_TO_PROFILE: dict[str, str] = {
    "calm": "calm",
    "bright": "warm",
    "careful": "urgent",
    "relief": "warm",
}


def resolve_key(value: str | None) -> str | None:
    """프리셋 이름·감정 이름·말하기 방식 키 → 정식 키. 모르는 값은 None."""
    if value is None:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    return ALIASES.get(raw)


def resolve(
    *,
    profile: str | None = None,
    emotion: str | None = None,
    style: str | None = None,
    default: str = "calm",
) -> tuple[str, str | None]:
    """(정식 키, 요청에 쓴 이름). 우선순위 profile > emotion > style > default.

    모르는 이름이면 ``ValueError("unknown_profile")`` / ``ValueError("unknown_emotion")``.
    """
    if profile is not None and str(profile).strip():
        key = resolve_key(profile)
        if key is None:
            raise ValueError("unknown_profile")
        return key, str(profile).strip().lower()
    if emotion is not None and str(emotion).strip():
        key = resolve_key(emotion)
        if key is None:
            raise ValueError("unknown_emotion")
        return key, str(emotion).strip().lower()
    if style is not None and str(style).strip():
        raw = str(style).strip().lower()
        if raw in STYLE_TO_PROFILE:
            return STYLE_TO_PROFILE[raw], raw
        raise ValueError("unknown_style")
    fallback = resolve_key(default) or "calm"
    return fallback, None


def catalog() -> list[dict]:
    return [p.as_dict() for p in PROFILES.values()]

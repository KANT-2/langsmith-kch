"""상황별 감정·속도 프리셋 (백엔드 쪽 사본).

독립 음성 서버 ``voice_server/profiles.py``와 같은 표다(서로 다른 배포 단위라 파일을 나눴다).
두 표가 갈라지지 않게 ``tests/test_voice_profiles_contract.py``가 값을 비교한다.

| 프리셋 | 감정 이름 | speed | tau (OpenVoice) | pitch(반음 힌트) | 백엔드 STYLES |
|---|---|---|---|---|---|
| calm | neutral | 0.97 | 0.30 | 0.0 | calm |
| warm | reassuring | 0.95 | 0.35 | +0.02 | bright · relief |
| urgent | alert | 1.08 | 0.25 | +0.04 | careful |
| thinking | briefing | 0.93 | 0.30 | -0.02 | — |
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class VoiceProfile:
    key: str
    emotion: str
    speed: float
    tau: float
    pitch: float
    style: str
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

STYLE_TO_PROFILE: dict[str, str] = {
    "calm": "calm",
    "bright": "warm",
    "careful": "urgent",
    "relief": "warm",
}


def resolve_key(value: str | None) -> str | None:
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
    return resolve_key(default) or "calm", None


def catalog() -> list[dict]:
    return [p.as_dict() for p in PROFILES.values()]


def instruction_style(instructions: str | None) -> str | None:
    """OpenAI/로컬 말하기 방식 문장(preferences.STYLES 값) → STYLES 키."""
    if not instructions:
        return None
    from .preferences import STYLES

    return next((k for k, text in STYLES.items() if text == instructions), None)


def resolve_for_call(
    *,
    voice: str | None = None,
    instructions: str | None = None,
    profile: str | None = None,
    default: str = "calm",
) -> str:
    """합성 호출 인자(voice·instructions)에서 프리셋 정식 키를 고른다(모르면 기본값)."""
    if profile is not None and str(profile).strip():
        key = resolve_key(profile)
        if key is not None:
            return key
    if voice is not None:
        key = resolve_key(voice)
        if key is not None:
            return key
    style = instruction_style(instructions)
    if style is None and voice in STYLE_TO_PROFILE:
        style = voice
    if style is not None:
        return STYLE_TO_PROFILE[style]
    return resolve_key(default) or "calm"

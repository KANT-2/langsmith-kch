"""목소리 개인화와 능동 음성 설정 (음성 3·4단계 V3-01~07, V4-08·09·11).

- 목소리는 서버가 가진 목록에서만 고른다. 화면이 보낸 임의 문자열을 TTS에 넘기지 않는다
- 말하기 방식(style)도 목록에서만. 자유 문장 지시는 받지 않는다 (프롬프트 주입 방지)
- 사용자(세션 소유자)별 문서 하나: 버전으로 동시 수정 충돌(409) 처리
- 능동 음성은 기본 꺼짐(동의 기반), 공용 공간 보호(privacy) 기본은 요약(금액·이름 빼고 건수·날짜)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

KIND, DOC = "voice_prefs", "me"
SPOKEN_KIND, SPOKEN_DOC = "voice_spoken", "me"


@dataclass(frozen=True)
class VoiceOption:
    voice_id: str
    label: str
    description: str


# V3-01·02: 떼돈 캐릭터 기본 목소리 + 후보. OpenAI gpt-4o-mini-tts 내장 목소리 이름.
# 한국어 발음·억양 비교는 실제 키로 같은 대본을 들어 본 뒤 PM이 확정
# (docs/voice/VOICE_COMPARISON.md)
VOICE_CATALOG: tuple[VoiceOption, ...] = (
    VoiceOption("alloy", "떼돈 기본", "또렷하고 담백한 기본 목소리"),
    VoiceOption("coral", "포근한", "부드럽고 따뜻하게 말해요"),
    VoiceOption("sage", "차분한", "천천히, 낮게 말해요"),
    VoiceOption("nova", "밝은", "경쾌하고 가볍게 말해요"),
)
VOICE_IDS = frozenset(v.voice_id for v in VOICE_CATALOG)

# V4-06: 상황별 말하기 방식 → TTS instructions. 과장된 감정 연기 금지.
STYLES: dict[str, str] = {
    "calm": "한국어로 차분하고 또박또박, 보통 속도로 말해요. 감정을 과장하지 않아요.",
    "bright": "한국어로 밝고 친근하게, 조금 가볍게 말해요. 과장된 연기는 하지 않아요.",
    "careful": "한국어로 천천히, 중요한 날짜와 숫자를 또렷하게 말해요. 겁주지 않고 침착하게.",
    "relief": "한국어로 안심시키듯 부드럽게 말해요. 과장하지 않아요.",
}
PRIVACY = ("summary", "full")
PREVIEW_SCRIPT = "안녕하세요, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요."


def default_prefs(settings: Any) -> dict:
    default_voice = getattr(settings, "voice_tts_voice", "alloy")
    if default_voice not in VOICE_IDS:
        default_voice = "alloy"
    return {"voice": default_voice, "proactive_voice": False, "privacy": "summary"}


def current(store, settings: Any) -> tuple[int, dict]:
    hit = store.get_doc(KIND, DOC)
    base = default_prefs(settings)
    if hit is None:
        return 0, base
    version, doc = hit
    merged = {**base, **{k: v for k, v in doc.items() if k in base}}
    if merged["voice"] not in VOICE_IDS:  # 목록에서 빠진 옛 값이면 기본으로
        merged["voice"] = base["voice"]
    return int(version), merged


def resolve_voice(requested: str | None, store, settings: Any) -> str:
    """TTS에 넘길 목소리. 요청값은 목록에 있을 때만, 없으면 저장값."""
    if requested is not None:
        if requested not in VOICE_IDS:
            raise ValueError("unknown_voice")
        return requested
    return current(store, settings)[1]["voice"]


def style_instructions(style: str | None) -> str | None:
    if style is None:
        return None
    if style not in STYLES:
        raise ValueError("unknown_style")
    return STYLES[style]


def catalog() -> list[dict]:
    return [
        {"voice_id": v.voice_id, "label": v.label, "description": v.description}
        for v in VOICE_CATALOG
    ]


def spoken_ids(store) -> set[str]:
    hit = store.get_doc(SPOKEN_KIND, SPOKEN_DOC)
    return set((hit[1] if hit else {}).get("ids", []))


def mark_spoken(store, item_id: str, keep: int = 200) -> None:
    hit = store.get_doc(SPOKEN_KIND, SPOKEN_DOC)
    ids = list((hit[1] if hit else {}).get("ids", []))
    if item_id not in ids:
        ids.append(item_id)
    store.put_doc(SPOKEN_KIND, SPOKEN_DOC, {"ids": ids[-keep:]})


# V4-05: 상황별 음성 대사 (요약 모드에서 그대로 읽음 — 금액·이름·가게 이름 없음)
# (대사, 말하기 방식, 캐릭터 표정)
SITUATION_LINES: dict[str, tuple[str, str, str]] = {
    "pass_expiring": (
        "이용권 기한이 곧 끝나요. 남은 횟수를 같이 확인해 볼까요?",
        "careful",
        "caution",
    ),
    "sessions_short": ("남은 기간에 비해 수업이 모자라요. 일정을 한번 볼까요?", "calm", "check"),
    "closure_or_change": (
        "이용 중인 곳의 운영이 바뀌었다는 소식이 있어요. 확인이 필요해요.",
        "careful",
        "caution",
    ),
    "refund_due": ("환불 신청 기한이 다가와요. 놓치지 않게 같이 챙겨요.", "careful", "caution"),
    "refund_unconfirmed": ("환불 예정일이 지났어요. 받으셨는지 알려 주세요.", "calm", "check"),
    "refund_partial": ("환불 일부가 들어왔어요. 남은 금액은 계속 지켜볼게요.", "relief", "relief"),
    "loan_due": ("빌려준 돈 상환일이 다가와요. 말 꺼낼 문구를 준비해 둘까요?", "calm", "check"),
    "loan_unpaid": (
        "상환일이 지났는데 아직 확인된 입금이 없어요. 한번 확인해 볼까요?",
        "careful",
        "caution",
    ),
    "loan_paid": (
        "빌려준 돈을 다 받은 것 같아요. 확인하면 약속을 마무리할게요.",
        "bright",
        "success",
    ),
}
CODE_SITUATION: dict[str, str] = {
    "N09": "pass_expiring",
    "N10": "pass_expiring",
    "N08": "sessions_short",
    "N20": "closure_or_change",
    "N21": "closure_or_change",
    "N22": "closure_or_change",
    "N23": "closure_or_change",
    "N19": "refund_due",
    "N28": "refund_unconfirmed",
    "N29": "refund_partial",
    "N36": "loan_due",
    "N37": "loan_due",
    "N40": "loan_due",
    "N38": "loan_unpaid",
    "N39": "loan_unpaid",
    "N48": "loan_paid",
    "N49": "loan_paid",
}


def situation_line(code: str) -> tuple[str, str, str] | None:
    key = CODE_SITUATION.get(code)
    return SITUATION_LINES[key] if key else None

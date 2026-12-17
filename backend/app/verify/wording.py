"""요청서 문구 검사. frontend/lib/copy.ts의 BANNED_WORDS · ALLOWED_PHRASES와 같은 목록.

목록을 바꾸면 두 곳을 같이 바꾼다.
"""

BANNED_WORDS = (
    "체험",
    "예시",
    "샘플",
    "가상",
    "ACTION",
    "SILENT",
    "HOLD",
    "RAG",
    "에이전트",
    "변호사",
    "법률 대리",
    "환불 보장",
    "지켜드려요",
)
ALLOWED_PHRASES = ("가상계좌", "가상 계좌")


def find_banned_words(text: str) -> list[str]:
    rest = text
    for phrase in ALLOWED_PHRASES:
        rest = rest.replace(phrase, " ")
    return [w for w in BANNED_WORDS if w in rest]

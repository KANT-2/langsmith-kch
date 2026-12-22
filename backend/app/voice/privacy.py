"""음성으로 읽을 때 민감한 금전·개인 정보를 말하지 않게 거르는 규칙 (F02 · V4-11).

설정의 공용 공간 보호(privacy)가 ``summary``이면:
- 금액(1,620,000원 · 162만 원 · 백육십이만 원)은 "금액"으로 바꿔 읽는다
- 이름 존칭(민지님)은 "고객님"으로 바꿔 읽는다
- 전화번호·주민등록번호·이메일·계좌번호는 기존 OCR 마스킹 규칙(app.p0b.ocr_guard)으로 가린다

``full``이면 원문 그대로 둔다. 기록·저장 데이터는 바꾸지 않고 소리로 읽는 문장에만 적용한다.
"""

from __future__ import annotations

import re

from app.p0b import ocr_guard

_MONEY_PATTERNS = (
    re.compile(r"\d{1,3}(?:,\d{3})+\s*원"),
    re.compile(r"\d+(?:\.\d+)?\s*(?:억|만)\s*(?:\d[\d,]*\s*)?(?:억|만)?\s*원?"),
    re.compile(r"(?<!\d)\d+\s*원"),
    re.compile(r"[영일이삼사오육칠팔구십백천만억]+\s*원"),
)
_HONORIFIC = re.compile(r"([가-힣]{2,4})님")
_SAFE_HONORIFIC = {"고객"}


def redact_money(text: str) -> str:
    out = text or ""
    for pat in _MONEY_PATTERNS:
        out = pat.sub("금액", out)
    return out


def filter_for_speech(text: str, privacy: str = "full") -> str:
    """소리로 읽을 문장만 거른다. privacy가 summary일 때만 바꾼다."""
    if privacy != "summary" or not text:
        return text
    out, _ = ocr_guard.mask_pii(text)
    out = redact_money(out)
    out = _HONORIFIC.sub(lambda m: m.group(0) if m.group(1) in _SAFE_HONORIFIC else "고객님", out)
    return out


def has_sensitive_money(text: str) -> bool:
    return any(p.search(text or "") for p in _MONEY_PATTERNS)

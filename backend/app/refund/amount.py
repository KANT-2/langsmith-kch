"""금액 인용 해석. "192만 원", "1,920,000원", "190만 5천원" → int.

모델이 준 amount는 믿지 않는다(LLM 숫자 사용 금지). 서버가 원문 인용(amount_quote)을 다시 읽어
확실히 하나로 정해질 때만 값을 낸다. 애매하면 None → 금액 모름(완료 판정 보류).
"""

import re

_PLAIN = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d+)원")
_MAN = re.compile(r"(?<![\d,])(\d+)만(?:(\d+)천)?원")


def parse_amount(quote: str | None) -> int | None:
    if not quote:
        return None
    q = quote.replace(" ", "")
    found: set[int] = set()
    for m in _MAN.finditer(q):
        found.add(int(m[1]) * 10_000 + int(m[2] or 0) * 1_000)
    for m in _PLAIN.finditer(q):
        found.add(int(m[1].replace(",", "")))
    found.discard(0)
    return found.pop() if len(found) == 1 else None  # 두 금액이 섞이면 고르지 않는다

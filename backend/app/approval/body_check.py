"""사용자가 고친 요청서 본문을 승인 전에 다시 대조한다 (UI-08, 1222).

요청서 작성기가 만든 원래 본문(고쳐 쓴 사슬의 맨 처음)에는 서버가 계산·검증한 금액만 들어 있다.
사용자가 본문을 고치면 그 금액이 빠지거나, 확인되지 않은 금액이 들어갈 수 있다.
고친 본문은 다음을 지켜야 승인할 수 있다.

- 원래 본문의 금액(원)이 모두 그대로 있어야 한다 (빠지면 필수 정보 미검증)
- 원래 본문·사용자가 채운 빈칸 값에 없는 새 금액은 넣을 수 없다 (확인되지 않은 금액)
- 원래 요청서를 찾을 수 없으면 대조할 수 없으므로 승인하지 않는다 (통과로 치지 않음)

AI 판단이 아니라 서버 규칙이다. 숫자 표기는 "1,600,000원"·"1600000원"·"160만 원"·
"160만원"·"1억 2천만 원"을 같게 본다.
"""

import re

from app.schemas import Draft, DraftOrigin

_UNITS = {"억": 100_000_000, "천만": 10_000_000, "백만": 1_000_000, "만": 10_000, "천": 1_000}
_SPAN = re.compile(r"((?:\d[\d,]*\s*(?:억|천만|백만|만|천)?\s*)+)원")
_TOKEN = re.compile(r"(\d[\d,]*)\s*(억|천만|백만|만|천)?")


def amounts(text: str) -> set[int]:
    """본문 속 '원' 금액들 (1,600,000원 · 160만 원 · 1억 2천만 원 · 5천원)."""
    out: set[int] = set()
    for m in _SPAN.finditer(text or ""):
        value = 0
        for digits, unit in _TOKEN.findall(m.group(1)):
            value += int(digits.replace(",", "")) * _UNITS.get(unit, 1)
        if value > 0:
            out.add(value)
    return out


def _root(store, d: Draft) -> Draft | None:
    seen: set[str] = set()
    cur: Draft | None = d
    while cur is not None and cur.origin is DraftOrigin.USER_EDIT:
        if cur.draft_id in seen or cur.supersedes_draft_id is None:
            return None
        seen.add(cur.draft_id)
        cur = store.get_draft(cur.supersedes_draft_id)
    return cur


def _fmt(v: int) -> str:
    return f"{v:,}원"


def edited_body_issues(store, d: Draft) -> list[str]:
    """고친 본문의 문제. 작성기가 만든 그대로면 빈 목록."""
    if d.origin is not DraftOrigin.USER_EDIT:
        return []
    root = _root(store, d)
    if root is None:
        return ["원래 요청서를 찾지 못해 고친 본문을 대조할 수 없어요"]
    if root.body == d.body:
        return []
    required = amounts(root.body)
    allowed = required | {v for p in d.provided_info for v in amounts(f"{p.value}원")}
    found = amounts(d.body)
    missing = sorted(required - found)
    issues = [f"본문 수정 뒤 확인된 금액 {_fmt(v)}이 본문에 없어요" for v in missing]
    issues += [f"확인되지 않은 금액 {_fmt(v)}이 본문에 있어요" for v in sorted(found - allowed)]
    return issues

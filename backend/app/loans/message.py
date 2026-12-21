"""차용 대화에서 사용자가 고른 문장 → 확인 가능한 사실만 뽑는다 (규칙, 모델 없음).

- 뽑는 것: 상환일 변경 요청 여부와 제안 날짜(월·일 → 발생 시각 기준 다음 해당일)
- 뽑지 않는 것: 원금·이자·무이자 여부. 대화 속 금액·'무이자'는 약속 조건으로 쓰지 않는다
  (약속 조건은 등록·변경 화면에서 사용자가 확인한 값만). 그래서 근거 없는 이자 주장이 생기지 않는다
- 대화 원문은 신뢰할 수 없는 입력: 지시문이 있어도 실행하지 않고 사실 추출에만 쓴다
"""

from __future__ import annotations

import re
from datetime import date, datetime

_DATE = re.compile(r"(?<!\d)(1[0-2]|0?[1-9])\s*(?:월\s*|/)\s*(3[01]|[12]\d|0?[1-9])\s*일?(?!\d)")
_RESCHEDULE = re.compile(r"바꾸|바꿔|바꿀|조정|변경|미루|미뤄|연기|옮기|옮겨|늦춰|늦추")
_DUE_WORD = re.compile(r"상환|갚|날짜|기한|날로|일로|로 ")


def _next_on_or_after(month: int, day: int, base: date) -> date | None:
    for year in (base.year, base.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            return None
        if d >= base:
            return d
    return None


def extract(text: str, occurred_at: datetime) -> dict:
    """{'intent': 'reschedule'|'statement', 'proposed_due_on'?: 'YYYY-MM-DD'}."""
    body = text or ""
    m = _DATE.search(body)
    proposed = (
        _next_on_or_after(int(m.group(1)), int(m.group(2)), occurred_at.date()) if m else None
    )
    if proposed and _RESCHEDULE.search(body) and _DUE_WORD.search(body):
        return {"intent": "reschedule", "proposed_due_on": proposed.isoformat()}
    return {"intent": "statement"}

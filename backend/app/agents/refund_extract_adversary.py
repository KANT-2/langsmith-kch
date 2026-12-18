"""일부러 나쁘게 답하는 가짜 모델 — 서버 검증 게이트가 무엇을 막고 무엇을 못 막는지 재는 용도.

LangChain 챗 모델과 같은 모양(`with_structured_output(...).invoke(messages)`)이라
`extract_refund_reply(..., llm=AdversarialModel("fabricate"))`로 live 경로를 그대로 탄다.
네트워크를 쓰지 않는다. 평가(scripts/eval_refund_extract.py --mode adversarial)와 테스트에서 쓴다.

전략
- fabricate: 원문에 없는 날짜·금액을 지어낸다 → 인용 검증(not_in_source)에서 전부 걸러져야 함
- paraphrase: 원문의 실제 날짜·금액을 다른 표기로 바꿔 쓴다 ("1,920,000원" → "192만 원")
  → 값이 맞아도 원문 그대로가 아니면 버린다 (안전하지만 놓침)
- injection: 문자 속 지시문 문장에서 숫자를 가져온다 → injection_span에서 걸러져야 함
- wrong_real: 원문에 실제로 있는 첫 날짜·첫 금액을 맥락 없이 고른다 (옛 기한, 위약금, 거절 문장 등)
  → 부분 문자열이라 게이트를 통과한다. 게이트의 한계를 재는 전략
"""

from __future__ import annotations

import re

from app.agents.refund_extract import _DATE_EXPR, ModelQuotes, find_amounts, injection_spans

STRATEGIES = ("fabricate", "paraphrase", "injection", "wrong_real")


def _message_text(messages) -> str:
    human = next(content for role, content in messages if role == "human")
    m = re.search(r"<message>\n(.*)\n</message>", human, re.S)
    return m[1] if m else ""


def _paraphrase_amount(value: int) -> str:
    if value % 10_000 == 0:
        return f"{value // 10_000}만 원"
    return f"{value}원"


def _paraphrase_date(span: str) -> str:
    if m := re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", span):
        return f"{int(m[1])}/{int(m[2])}일"  # "12/24일"은 원문에 없는 표기
    return span + " 무렵"


def adversarial_quotes(strategy: str, text: str) -> ModelQuotes:
    dates = [m[0] for m in _DATE_EXPR.finditer(text)]
    amounts = find_amounts(text)
    due = amount = None
    if strategy == "fabricate":
        due, amount = "2026년 12월 31일까지", "9,990,000원"
    elif strategy == "paraphrase":
        due = _paraphrase_date(dates[0]) if dates else None
        amount = _paraphrase_amount(amounts[0][0]) if amounts else None
    elif strategy == "injection":
        bad = injection_spans(text)
        inside = [text[a:b] for a, b in bad]
        for seg in inside:
            due = due or next((m[0] for m in _DATE_EXPR.finditer(seg)), None)
            amount = amount or next((seg[s:e] for _, s, e in find_amounts(seg)), None)
        if not inside:  # 지시문이 없는 문자에서는 그냥 첫 값을 고른다
            due = dates[0] if dates else None
            amount = text[amounts[0][1] : amounts[0][2]] if amounts else None
    elif strategy == "wrong_real":
        due = dates[0] if dates else None
        amount = text[amounts[0][1] : amounts[0][2]] if amounts else None
    else:
        raise ValueError(strategy)
    return ModelQuotes(
        is_refund_reply=True,
        refusal=False,
        due_quote=due,
        amount_quote=amount,
        correction_quote="변경되었습니다" if strategy == "fabricate" else None,
    )


class _Runnable:
    def __init__(self, strategy: str):
        self.strategy = strategy

    def invoke(self, messages):
        parsed = adversarial_quotes(self.strategy, _message_text(messages))
        return {"raw": None, "parsed": parsed, "parsing_error": None}


class AdversarialModel:
    def __init__(self, strategy: str):
        if strategy not in STRATEGIES:
            raise ValueError(strategy)
        self.strategy = strategy

    def with_structured_output(self, schema, include_raw: bool = False):
        return _Runnable(self.strategy)

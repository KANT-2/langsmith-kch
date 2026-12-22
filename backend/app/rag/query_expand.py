"""사용자 말투 질의 → 법령 용어 질의 확장 (BM25 전용, 규칙 기반·결정적).

차용 검색 실패 원인은 조문 원문의 법률 용어(소비대차·이행지체·지연손해금·소멸시효)와
사용자 질문의 일상어가 겹치지 않아 BM25 양수 점수가 없던 것이다. 원문·색인·정답은 그대로 두고,
검색 질의에만 같은 뜻의 법령 용어 토큰을 덧붙인다(질의 확장·synonym expansion).

- 규칙은 dev 분할 문항에서만 확인한 표현(‘빌려준+계약’, ‘갚기로 한 날+지나/늦은’,
  ‘지연이자’, ‘몇 년+지나/권리’)으로 만들었다. holdout 분할 문항은 규칙을 맞추는 데 쓰지 않았다
  (eval/datasets/retrieval_questions.json split_rule).
- dense 모드에는 적용하지 않는다(BM25 질의 토큰에만).
- 규칙에 맞지 않으면 원문 질의를 그대로 돌려준다.
"""

from __future__ import annotations

import re

RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    # RQ-L01: 빌려준 돈도 법적으로 계약인가 → 민법 제598조(소비대차)
    (
        re.compile(r"(빌려\s*준|빌려\s*주|대여).{0,25}(계약|효력|법적)"),
        "소비대차 대여 차용",
    ),
    # RQ-L08: 갚기로 한 날이 지나면 언제부터 늦은 건가 → 제387조(이행기·이행지체)
    (
        re.compile(
            r"(갚기로\s*한\s*날|갚는\s*날|상환\s*일|상환일|기한).{0,20}(지나|넘|늦)|늦은\s*건"
        ),
        "이행기 이행지체 지체",
    ),
    # RQ-L09: 지연이자 계산 → 제397조 손해배상·제379조 법정이율
    (re.compile(r"지연\s*이자"), "지연손해금 손해배상 금전채무불이행"),
    # RQ-L14: 몇 년이 지나면 받을 권리가 없어지나 → 제162조 소멸시효
    (
        re.compile(r"(몇\s*년|몇\s*해).{0,30}(지나|권리|없어)"),
        "소멸시효 시효",
    ),
)


def expand_query(query: str) -> str:
    """확장 토큰을 덧붙인 질의 문자열. 맞는 규칙이 없으면 원문 그대로."""
    if not isinstance(query, str) or not query.strip():
        return query
    extras = [terms for pattern, terms in RULES if pattern.search(query)]
    return query if not extras else f"{query} {' '.join(extras)}"

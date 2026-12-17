"""Personal 판단(PR #20) 결과 이유 → Case 이유. 변환은 여기 한 곳에서만 한다 (PM 합의 12/17).

- 공지(이용권): 공통 precheck의 차용식 이름 두 개만 같은 뜻의 공지 이름으로 바꾼다
  duplicate_event → duplicate_notice, newer_event_exists → newer_notice_exists
- 그 밖에는 이름 그대로. 공용 enum에 없는 이유는 임의로 바꾸지 않고 ValueError
"""

from .common import ReasonCode
from .loan import LoanReasonCode
from .personal import AgreementKind

NOTICE_ALIASES: dict[str, ReasonCode] = {
    "duplicate_event": ReasonCode.DUPLICATE_NOTICE,
    "newer_event_exists": ReasonCode.NEWER_NOTICE_EXISTS,
}


def case_reason(kind: AgreementKind, reason: str) -> ReasonCode | LoanReasonCode:
    """Personal 결과의 reason 문자열을 그 약속 종류의 Case 이유 enum으로."""
    if kind is AgreementKind.PASS:
        if reason in NOTICE_ALIASES:
            return NOTICE_ALIASES[reason]
        try:
            return ReasonCode(reason)
        except ValueError:
            raise ValueError(f"공지 Case에 등록되지 않은 이유: {reason}") from None
    try:
        return LoanReasonCode(reason)
    except ValueError:
        raise ValueError(f"차용 Case에 등록되지 않은 이유: {reason}") from None

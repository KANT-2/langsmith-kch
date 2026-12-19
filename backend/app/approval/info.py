"""요청서 빈칸 나누기와 사용자 입력 검사 (PM 12/18 답변 ②, 사용자 결정 12/18).

빈칸 문구는 작성기(AI 또는 규칙)가 적지만, 승인을 막을지는 이 코드가 정한다.
AI가 '(선택)'이라고 적어도 그 말로는 나누지 않는다.

- 근거(evidence): 근거 조항이 없음. 사용자 입력으로 풀 수 없다 → 승인 차단 유지
- 선택(optional): 서버의 '선택' 목록(사본·사진·캡처·영수증·첨부·회신 희망·계좌)에 맞는 빈칸만.
  없어도 요청서가 유효하다 → 승인을 막지 않고 화면에만 보인다
- 필수(required): 그 밖의 모든 빈칸. 처음 보는 말도 필수다 (잘못 승인되는 쪽을 막는다).
  사용자가 항목별 입력(POST /api/drafts/{id}/info)으로 값을 넣고 형식 검사를 통과해야 풀린다.
  본문 수정만으로는 풀리지 않는다

계좌는 선택으로 둔다: 요청서에 계좌번호를 넣지 않는다 (작성기 규칙). 회신 때 직접 안내한다.
"""

import re
from enum import StrEnum

from app.verify.citations import injection_suspected
from app.verify.wording import find_banned_words

MAX_VALUE = 100


class InfoKind(StrEnum):
    REQUIRED = "required"
    OPTIONAL = "optional"
    EVIDENCE = "evidence"


# 근거 자료를 다르게 부른 말도 근거다 (리뷰 011 #41: '자료 출처'·'규정 번호'·'참고 문서')
_EVIDENCE = re.compile(
    r"근거|조항|조문|인용|법령|법률|약관|판례|규정|출처|참고\s*(?:문서|자료)|기준표|고시"
)
# 이 말이 있으면 선택 목록에 걸려도 필수 ("승인번호가 적힌 영수증 사본")
_REQUIRED_HINT = re.compile(
    r"승인\s*번호|연락처|전화|휴대\s*폰|이메일|성명|이름|회원\s*번호|카드\s*(?:번호|끝)"
)
_OPTIONAL = re.compile(
    r"사본|사진|캡처|캡쳐|스크린\s*샷|영수증|첨부|희망\s*(?:처리|회신|답변)|회신\s*희망|계좌"
)


def classify_info(label: str) -> InfoKind:
    """빈칸 문구 하나를 나눈다. 모르는 말은 필수."""
    if _EVIDENCE.search(label):
        return InfoKind.EVIDENCE
    if _REQUIRED_HINT.search(label):
        return InfoKind.REQUIRED
    if _OPTIONAL.search(label):
        return InfoKind.OPTIONAL
    return InfoKind.REQUIRED


def split_missing(labels: list[str]) -> tuple[list[str], list[str]]:
    """(승인을 막는 빈칸 = 필수·근거, 선택 빈칸). 같은 문구는 한 번만, 순서는 그대로."""
    blocking: list[str] = []
    optional: list[str] = []
    for label in dict.fromkeys(x.strip() for x in labels if x and x.strip()):
        (optional if classify_info(label) == InfoKind.OPTIONAL else blocking).append(label)
    return blocking, optional


# 빈칸 문구 → 값 형식. 문구에 걸리는 형식이 여러 개면 그중 하나만 맞으면 된다
_FORMATS: list[tuple[re.Pattern[str], re.Pattern[str], str]] = [
    (re.compile(r"승인\s*번호"), re.compile(r"\d{4,12}"), "승인번호는 숫자 4~12자리로"),
    (
        re.compile(r"카드\s*(?:번호|끝)"),
        re.compile(r"\d{4}"),
        "카드번호는 끝 4자리만 (전체 번호는 받지 않아요)",
    ),
    (
        re.compile(r"연락처|전화|휴대\s*폰"),
        re.compile(r"0\d{1,2}-?\d{3,4}-?\d{4}"),
        "전화번호는 010-0000-0000 모양으로",
    ),
    (
        re.compile(r"연락처|이메일"),
        re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}"),
        "이메일은 name@example.com 모양으로",
    ),
]
_FORMATS += [
    (
        re.compile(r"일자|날짜|결제일|계약일|등록일|개시일|만료일|해지일|납부일"),
        re.compile(
            r"(?:\d{4}\s*[-./년]\s*)?\d{1,2}\s*[-./월]\s*\d{1,2}\s*일?"
            r"|매월\s*\d{1,2}\s*일|\d{1,2}\s*일"
        ),
        "날짜는 2026-12-19 또는 매월 25일 모양으로",
    ),
    (
        re.compile(r"금액|결제액|이용료|할부금|잔액|원금|환급액|대금"),
        re.compile(r"\d{1,3}(?:,\d{3})+\s*원?|\d+\s*(?:만\s*)?원?"),
        "금액은 숫자로 (예: 300,000원)",
    ),
]
_NOT_IN_VALUE = re.compile(r"[{}｛｝\n\r]|https?://|www\.", re.IGNORECASE)
# 도메인처럼 보이는 값 ('abc.com'). 이메일 칸의 주소는 이메일 형식 검사로 따로 본다
_DOMAIN = re.compile(r"(?<![@\w])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")


def check_value(label: str, value: str) -> str | None:
    """사용자가 넣은 값 검사. 문제가 있으면 사유, 없으면 None."""
    v = value.strip()
    if not v:
        return "값이 비어 있어요"
    if len(v) > MAX_VALUE:
        return f"{MAX_VALUE}자 이하로 적어 주세요"
    email = re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", v)
    if _NOT_IN_VALUE.search(v) or injection_suspected(v) or (not email and _DOMAIN.search(v)):
        return "링크·괄호·여러 줄은 넣을 수 없어요"
    if banned := find_banned_words(v):
        return f"쓰지 않는 말이 있어요: {', '.join(banned)}"
    formats = [(fmt, why) for lbl, fmt, why in _FORMATS if lbl.search(label)]
    if formats and not any(fmt.fullmatch(v) for fmt, _ in formats):
        return " 또는 ".join(why for _, why in formats) + " 적어 주세요"
    return None

"""사용자가 고친 요청서 본문을 승인 전에 다시 대조한다 (UI-08, 1222).

요청서 작성기가 만든 원래 본문(고쳐 쓴 사슬의 맨 처음)에는 서버가 계산·검증한 금액과
계약에서 읽은 사실만 들어 있다. 사용자가 본문을 고치면 그 금액·사실이 빠지거나,
확인되지 않은 금액·사실·정보가 들어갈 수 있다. 고친 본문은 다음을 지켜야 승인할 수 있다.

- 원래 본문의 금액(원)이 모두 그대로 있어야 한다 (빠지면 필수 정보 미검증)
- 원래 본문·사용자가 채운 빈칸 값에 없는 새 금액은 넣을 수 없다 (확인되지 않은 금액)
- 원래 본문의 수치 사실(횟수·날짜·비율)이 모두 그대로 있어야 한다 (빠지면 필수 사실 누락)
- 원래 본문·채운 값에 없는 새 수치 사실은 넣을 수 없다 (변조·미확인 사실)
- 원래 본문에 없던 승인번호·연락처·계좌 같은 정보를 본문에 쓸 수 없다 (미확인 정보 생성 금지)
- 원래 요청서를 찾을 수 없으면 대조할 수 없으므로 승인하지 않는다 (통과로 치지 않음)

AI 판단이 아니라 서버 규칙이다. 숫자 표기는 "1,600,000원"·"1600000원"·"160만 원"·
"160만원"·"1억 2천만 원"을 같게 본다.
"""

import re

from app.schemas import Draft, DraftOrigin

_UNITS = {"억": 100_000_000, "천만": 10_000_000, "백만": 1_000_000, "만": 10_000, "천": 1_000}
_SPAN = re.compile(r"((?:\d[\d,]*\s*(?:억|천만|백만|만|천)?\s*)+)원")
_TOKEN = re.compile(r"(\d[\d,]*)\s*(억|천만|백만|만|천)?")
_COUNT = re.compile(r"\d+\s*회(?:차|분)?")
_DATE = re.compile(
    r"(?:\d{4}\s*[-./년]\s*)?\d{1,2}\s*[-./월]\s*\d{1,2}\s*일?"
    r"|\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}"
)
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s*%")
# 미확인 정보를 만들 수 있는 말 (값이 없어도 "기입했어요"처럼 사실을 단정하면 막는다)
_SENSITIVE = (
    "승인번호",
    "승인 번호",
    "카드번호",
    "카드 번호",
    "계좌번호",
    "계좌 번호",
    "연락처",
    "휴대폰",
    "전화번호",
    "이메일",
)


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


def _fact_key(text: str) -> str:
    return re.sub(r"\s+", "", text)


def facts(text: str) -> set[str]:
    """금액 밖의 수치 사실: 횟수(N회)·날짜(12월 15일/2026-12-15)·비율(N%)."""
    found = {_fact_key(m.group(0)) for m in _COUNT.finditer(text or "")}
    found |= {
        _fact_key(m.group(0))
        for m in _DATE.finditer(text or "")
        if "월" in m.group(0)
        or "년" in m.group(0)
        or m.group(0).count("-") + m.group(0).count(".") >= 2
    }
    found |= {_fact_key(m.group(0)) for m in _PERCENT.finditer(text or "")}
    return found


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
    provided = " ".join(p.value for p in d.provided_info)
    required = amounts(root.body)
    allowed = required | amounts(f"{provided} 원")
    found = amounts(d.body)
    missing = sorted(required - found)
    issues = [f"본문 수정 뒤 확인된 금액 {_fmt(v)}이 본문에 없어요" for v in missing]
    issues += [f"확인되지 않은 금액 {_fmt(v)}이 본문에 있어요" for v in sorted(found - allowed)]
    required_facts = facts(root.body)
    allowed_facts = required_facts | facts(provided)
    found_facts = facts(d.body)
    issues += [
        f"본문 수정 뒤 확인된 사실 {x}이 본문에 없어요"
        for x in sorted(required_facts - found_facts)
    ]
    issues += [
        f"확인되지 않은 사실 {x}이 본문에 있어요" for x in sorted(found_facts - allowed_facts)
    ]
    known = root.body + " " + provided + " " + " ".join(p.label for p in d.provided_info)
    issues += [
        f"확인되지 않은 정보({word})를 본문에 쓸 수 없어요"
        for word in _SENSITIVE
        if word in d.body and word not in known
    ]
    return issues


def money_issues(store, d: Draft) -> list[str]:
    """복구 재검증용: 지금 서버가 계산한 금액과 사건·요청서가 말하는 금액이 같은지."""
    from app.verify.money import summarize

    case = store.get_case(d.case_id)
    p = store.get_pass(case.pass_id) if case is not None else None
    if case is None or p is None or case.money is None:
        return []
    latest = summarize(p)
    issues = []
    for name, label in (
        ("unused_value", "받지 못한 수업 금액"),
        ("remaining_installment_principal", "남은 할부 원금"),
    ):
        before, now = getattr(case.money, name), getattr(latest, name)
        if before != now:
            issues.append(f"금액이 바뀌어 다시 확인이 필요해요: {label} {before} → {now}")
    root = _root(store, d) or d
    verified = {
        v
        # 요청서 작성기가 쓸 수 있는 서버 확정 금액과 같은 목록 (request_writer PLACEHOLDERS)
        for v in (
            latest.unused_value,
            latest.remaining_installment_principal,
            p.contract.price,
            p.payment.amount,
        )
        if isinstance(v, int) and v > 0
    }
    found = amounts(root.body)
    issues += [
        f"확인되지 않은 금액 {_fmt(v)}이 요청서 본문에 있어요" for v in sorted(found - verified)
    ]
    return issues

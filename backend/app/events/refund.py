"""S17 환불 후속 추적 — 서버 코드 부분 (시제품, 팀 합의 전).

1) resolve_due: 답변 원문 인용의 날짜 표현 → (due_on, DueBasis). 모델이 아니라 코드가 계산
2) check_refund_deadlines: 예정일 다음 날(D+1) 수령 확인 tick. deadline.py와 같은 키 규칙
3) evaluate_refund: 정규화된 사실 → (판정, 이유). personal_policy.evaluate와 같은 모양
"""

import hashlib
import re
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta

from app.events.deadline import KST, replay_key_prefix
from app.schemas import AgreementKind, AgreementRef, EventEnvelope, EventKind, SourceKind
from app.schemas.refund import DueBasis, RefundPromise, RefundStatus
from app.schemas.refund import RefundReasonCode as R

# ── 1) 날짜 해석 ──────────────────────────────────────────────
_WEEKDAY = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
_WD = "[월화수목금토일]"
# 추정·선택 표현이 있으면 하나로 정할 수 없다 ("24일경", "금요일이나 월요일", "쯤")
_HEDGE = re.compile(r"쯤|무렵|전후|아마|것같|이나|또는|혹은|정도|\d일경|요일경")
_YMD = re.compile(r"(?<!\d)(\d{4})(?:[.\-/]|년)(\d{1,2})(?:[.\-/]|월)(\d{1,2})일?(?!\d)")
_MD_KOR = re.compile(r"(?<!\d)(\d{1,2})월(\d{1,2})일")
_MD_SLASH = re.compile(r"(?<![\d./\-])(\d{1,2})/(\d{1,2})(?![\d/])")
_WEEKDAY_TAG = re.compile(rf"\(({_WD})(?:요일)?\)")
_REL_WEEK = re.compile(rf"(?<!다)(이번|다음|금|차)주({_WD})요일")
_REL_DAY = (("내일모레", 2), ("모레", 2), ("내일", 1), ("오늘", 0))


def resolve_due(quote: str | None, message_date: date) -> tuple[date | None, DueBasis]:
    """원문 인용만 본다. 확실히 하나로 정해지는 표현만 날짜로, 나머지는 UNRESOLVED(HOLD).

    해석: 명시 날짜(12월 25일 · 2026.12.28 · 2027년 1월 6일 · 12/30), 이번·다음(금주·차)주 X요일,
    오늘 · 내일 · 모레. 아래는 모두 UNRESOLVED:
    - 곧 · 처리되는 대로 · 영업일 기준 N일 · 이달 말 · 25일(월 없음) · 다다음 주
    - 추정 표현(쯤 · 경 · 이나 · 아마) · 서로 다른 날짜가 둘 이상 · 괄호 요일 불일치
    - 없는 날짜(2월 30일) · 답변 날짜보다 이른 날짜
    """
    if not quote:
        return None, DueBasis.UNRESOLVED
    q = re.sub(r"\s+", "", quote)
    if _HEDGE.search(q):
        return None, DueBasis.UNRESOLVED
    found: list[tuple[date, DueBasis]] = []

    def take(m: re.Match, d: date) -> str:
        tag = _WEEKDAY_TAG.match(q, m.end())
        if tag and _WEEKDAY[tag[1]] != d.weekday():
            raise ValueError("괄호 요일 불일치")
        found.append((d, DueBasis.EXPLICIT_DATE))
        return "#" * len(m[0])  # 같은 글자를 다른 규칙이 또 읽지 않도록 가린다

    def infer_year(month: int) -> int:
        return message_date.year + (1 if month < message_date.month else 0)  # 12월에 "1월 8일"

    try:
        q = _YMD.sub(lambda m: take(m, date(int(m[1]), int(m[2]), int(m[3]))), q)
        q = _MD_KOR.sub(lambda m: take(m, date(infer_year(int(m[1])), int(m[1]), int(m[2]))), q)
        q = _MD_SLASH.sub(lambda m: take(m, date(infer_year(int(m[1])), int(m[1]), int(m[2]))), q)
    except ValueError:  # 없는 날짜 · 요일 불일치
        return None, DueBasis.UNRESOLVED
    monday = message_date - timedelta(days=message_date.weekday())
    for m in _REL_WEEK.finditer(q):
        week = monday + timedelta(days=7 if m[1] in ("다음", "차") else 0)
        found.append((week + timedelta(days=_WEEKDAY[m[2]]), DueBasis.RELATIVE_RESOLVED))
    for word, days in _REL_DAY:
        if word in q:
            found.append((message_date + timedelta(days=days), DueBasis.RELATIVE_RESOLVED))
            q = q.replace(word, "#")
    dates = {d for d, _ in found}
    if len(dates) != 1:
        return None, DueBasis.UNRESOLVED  # 없음 또는 서로 다른 날짜 여럿
    (due,) = dates
    if due < message_date:
        return None, DueBasis.UNRESOLVED  # 지난 날짜는 앞으로의 기한이 아님
    explicit = any(b is DueBasis.EXPLICIT_DATE for _, b in found)
    return due, DueBasis.EXPLICIT_DATE if explicit else DueBasis.RELATIVE_RESOLVED


# ── 2) 수령 확인 tick ─────────────────────────────────────────
CHECK_AFTER_DAYS = 1  # 예정일 당일엔 입금이 늦게 올 수 있어 다음 날 묻는다 (팀 합의 필요)


def refund_check_key(p: RefundPromise, replay_id: str | None = None) -> str:
    """due_on · terms_version이 키에 들어가므로 정정되면 옛 tick은 자동으로 다른 키가 된다."""
    parts = (p.owner_id, f"refund:{p.refund_id}", p.due_on, f"t{p.terms_version}")
    return replay_key_prefix(replay_id) + "|".join(map(str, parts)) + f"|D+{CHECK_AFTER_DAYS}"


def check_refund_deadlines(
    promises: Iterable[RefundPromise],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
) -> list[EventEnvelope]:
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    today = as_of.astimezone(KST).date()
    out, new_keys = [], []
    for p in sorted(promises, key=lambda x: (x.owner_id, x.refund_id)):
        if p.status is not RefundStatus.ACTIVE or p.due_on is None:
            continue
        check_on = p.due_on + timedelta(days=CHECK_AFTER_DAYS)
        if check_on > today:
            continue
        key = refund_check_key(p, replay_id)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        digest = hashlib.sha256(key.encode()).hexdigest()
        out.append(
            EventEnvelope(
                event_id=f"refund-tick-{digest[:16]}",
                owner_id=p.owner_id,
                ref=AgreementRef(
                    kind=AgreementKind.REFUND, ref_id=p.refund_id, owner_id=p.owner_id
                ),
                kind=EventKind.DEADLINE,
                source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
                source_ref=f"refund-deadline:{p.refund_id}:{p.due_on}:t{p.terms_version}",
                payload_hash=digest,
                occurred_at=datetime.combine(check_on, time.min, KST),
                received_at=now(),
                as_of=as_of,
                sequence=next_sequence(),
                replay_id=replay_id,
            )
        )
    seen_keys.update(new_keys)
    return out


# ── 3) 판정 ──────────────────────────────────────────────────
def evaluate_refund(f: dict) -> tuple[str, R]:
    """f: 서버가 정규화한 사실만. 모델 출력 원본은 들어오지 않는다."""
    if f.get("authorized_owner_id") != f.get("owner_id"):
        raise PermissionError("owner mismatch")
    if f.get("exact_duplicate"):
        return "SILENT", R.DUPLICATE_EVENT
    kind = f["kind"]

    if kind == "refund_reply":
        if f.get("corrects_previous"):  # 정정은 중복보다 우선, 옛 tick·초안 무효
            if f.get("due_basis") == DueBasis.UNRESOLVED:
                return "HOLD", R.DUE_UNRESOLVED
            if f.get("amount_mismatch"):
                return "HOLD", R.AMOUNT_CONFLICT
            return "ACTION", R.CORRECTION_RECEIVED
        if not f.get("request_confirmed"):
            return "HOLD", R.REQUEST_UNCONFIRMED
        if f.get("due_basis") == DueBasis.UNRESOLVED:
            return "HOLD", R.DUE_UNRESOLVED
        if f.get("amount_mismatch"):  # 모델 금액 ≠ 서버가 원문 인용에서 읽은 금액
            return "HOLD", R.AMOUNT_CONFLICT
        cap = f.get("unused_value")  # S01 Case.money.unused_value
        if f.get("amount") and cap is not None and f["amount"] > cap:
            return "HOLD", R.AMOUNT_CONFLICT
        return "ACTION", R.PROMISE_CANDIDATE

    if f.get("status") == RefundStatus.COMPLETED:
        return "SILENT", R.ALREADY_COMPLETED

    if kind == "deadline":
        if f.get("tick_terms_version") != f.get("terms_version"):
            return "SILENT", R.STALE_TERMS
        if f.get("asked_this_cycle"):
            return "SILENT", R.ALREADY_ASKED_THIS_CYCLE
        if f.get("reminder_enabled") is False:
            return "SILENT", R.REMINDER_OFF
        return "ACTION", R.RECEIPT_CHECK_DUE

    if kind == "user_answer_not_received":
        return "ACTION", R.NOT_RECEIVED_FOLLOWUP

    if kind == "refund_receipt":
        if f.get("duplicate_evidence"):
            return "SILENT", R.DUPLICATE_EVENT
        if not f.get("evidence_verified"):
            return "HOLD", R.RECEIPT_UNVERIFIED
        if f.get("amount") is None:
            return "HOLD", R.AMOUNT_UNKNOWN
        if f["confirmed_received"] >= f["amount"]:
            return "ACTION", R.FULLY_RECEIVED
        return "ACTION", R.PARTIAL_RECEIPT

    raise ValueError(f"unknown refund event kind: {kind}")

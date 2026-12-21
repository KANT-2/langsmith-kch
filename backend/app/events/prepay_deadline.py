"""선결제 이용권 기한 점검 — 카드 할부 다음 청구일과 요청서 발송 후 7일 미답변 재확인.

기존 deadline.py(LoanAgreement 상환 기한)는 그대로 두고, 선결제(Pass)용 이벤트를 만든다.

① 카드 할부 다음 청구일 D-day (EventKind.PREPAY_DEADLINE)
- 대상: card_installment · 다음 청구일(next_billing_on)이 있는 이용권. 완납·해결·할부 중단은 뺀다
- 시점: 기본 D-3 · D-0. 이용권 선호(Preference)가 있으면 그 설정을 따른다
  (reminder_enabled=False → D-0만, True+reminder_days → {그 값, D-0}, 미설정 → 기본 D-3·D-0)
- as_of가 여러 시점을 지났으면 가장 최근 시점 하나만 만든다 (loan deadline과 같은 규칙)

② 요청서 발송 후 7일 미답변 재확인 (EventKind.PREPAY_FOLLOWUP)
- 대상: 모의 발송함(OutboxItem.saved_at)에 있거나 사용자가 '보냈어요'로 기록한 요청서
  (거절·무효·대체된 요청서, 정정으로 새 사건이 생긴 경우, 해결 기록이 생긴 경우는 뺀다)
- 발송일(KST) + 7일이 지나면 1회. 같은 요청서·같은 발송일은 다시 만들지 않는다

판단(ACTION/SILENT/HOLD)은 하지 않는다. 이벤트를 넘기면 정책이 판단한다.
중복 방지 키는 deadline.py와 같이 전부 성공한 뒤에만 seen_keys에 넣는다.
"""

import hashlib
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, time, timedelta

from app.events.deadline import KST, replay_key_prefix
from app.schemas import (
    AgreementKind,
    AgreementRef,
    Case,
    Draft,
    DraftStatus,
    EventEnvelope,
    EventKind,
    OutboxItem,
    Pass,
    PaymentMethod,
    Preference,
    ResolutionKind,
    Route,
    SourceKind,
)

# 기본 점검 시점: 3일 전, 당일
BILLING_OFFSETS = (3, 0)
FOLLOWUP_DAYS = 7


def installment_trigger_offsets(pref: Preference | None) -> list[int]:
    """카드 할부 청구일 며칠 전에 점검할지. 큰 값(이른 시점)부터. 당일(0)은 항상 들어간다."""
    if pref is None or pref.reminder_enabled is None:
        offsets = set(BILLING_OFFSETS)
    elif pref.reminder_enabled is True and pref.reminder_days is not None:
        offsets = {0, pref.reminder_days}
    else:  # 명시적으로 끔 → 당일만
        offsets = {0}
    return sorted(offsets, reverse=True)


def installment_active(p: Pass) -> bool:
    """지금 카드 할부 청구가 계속되는 이용권인가."""
    inst = p.payment.installment
    if (
        p.payment.method is not PaymentMethod.CARD_INSTALLMENT
        or inst is None
        or inst.next_billing_on is None
    ):
        return False
    if p.is_settled():
        return False
    stopped = {r.route for r in p.resolutions if r.kind is ResolutionKind.INSTALLMENT_STOPPED}
    if Route.CARD_COMPANY in stopped:
        return False
    return inst.paid_count < inst.months


def due_installment_trigger(
    p: Pass, pref: Preference | None, as_of: datetime
) -> tuple[int, date] | None:
    """as_of 기준으로 지금 점검할 시점 (D-n, 그 날짜). 아직 아무 시점도 안 왔으면 None."""
    if not installment_active(p):
        return None
    billing = p.payment.installment.next_billing_on
    assert billing is not None
    today = as_of.astimezone(KST).date()
    reached = [
        (n, billing - timedelta(days=n))
        for n in installment_trigger_offsets(pref)
        if billing - timedelta(days=n) <= today
    ]
    return min(reached, default=None)  # 가장 최근에 지난 시점 = n이 가장 작은 것


def installment_key(p: Pass, offset: int, replay_id: str | None = None) -> str:
    """중복 방지 키. 이용권·청구일·계약 버전·납부 회차·시점이 같으면 한 번만 만든다."""
    inst = p.payment.installment
    assert inst is not None and inst.next_billing_on is not None
    parts = (
        p.member.member_id,
        f"pass:{p.pass_id}",
        "installment",
        inst.next_billing_on,
        f"c{p.contract.version}",
        f"p{inst.paid_count}",
    )
    return replay_key_prefix(replay_id) + "|".join(map(str, parts)) + f"|D-{offset}"


def followup_key(draft_id: str, sent_on: date, owner_id: str, replay_id: str | None = None) -> str:
    """요청서 발송 후 7일 재확인의 중복 방지 키."""
    parts = (owner_id, f"pass-draft:{draft_id}", "followup7", sent_on.isoformat())
    return replay_key_prefix(replay_id) + "|".join(map(str, parts))


def _envelope(
    *,
    key: str,
    owner_id: str,
    pass_id: str,
    kind: EventKind,
    source_ref: str,
    occurred_at: datetime,
    as_of: datetime,
    replay_id: str | None,
    sequence: int,
    now: Callable[[], datetime],
    event_id_prefix: str,
) -> EventEnvelope:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return EventEnvelope(
        event_id=f"{event_id_prefix}-{digest[:16]}",
        owner_id=owner_id,
        ref=AgreementRef(kind=AgreementKind.PASS, ref_id=pass_id, owner_id=owner_id),
        kind=kind,
        source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
        source_ref=source_ref,
        payload_hash=digest,
        occurred_at=occurred_at,
        received_at=now(),
        as_of=as_of,
        sequence=sequence,
        replay_id=replay_id,
    )


def _is_answered(p: Pass, sent_at: datetime) -> bool:
    """보낸 뒤에 해결 기록(환급 입금 등)이 생겼으면 답을 받은 것으로 본다."""
    for r in p.resolutions:
        if r.recorded_at >= sent_at and r.settles_all:
            return True
    return False


def check_prepay_deadlines(
    passes: Iterable[Pass],
    preferences: Iterable[Preference],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    cases: Iterable[Case] = (),
    drafts: Iterable[Draft] = (),
    outbox: Iterable[OutboxItem] = (),
    sent_by_draft: Mapping[str, datetime] | None = None,
    answered_drafts: Iterable[str] = (),
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
) -> list[EventEnvelope]:
    """새로 만들 선결제 기한·재확인 이벤트 목록. 모델을 부르지 않는 순수 코드다.

    passes·preferences: 이용권과 이용권 선호 (AgreementKind.PASS)
    cases·drafts: 진행 중 사건·요청서. 발송 후 7일 재확인에 쓴다
    outbox: 모의 발송함 (draft_id → saved_at). 재생에서만 발송 시각으로 본다
    sent_by_draft: {'보냈어요'}로 기록한 발송 시각 (draft_id → aware datetime)
    answered_drafts: 답을 받은 요청서 ID (있으면 재확인을 만들지 않는다)
    replay_id: 시연·평가 재생이면 시나리오 ID. 실제 점검이면 None
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    today = as_of.astimezone(KST).date()
    passes = list(passes)
    prefs = {
        (p.ref.owner_id, p.ref.ref_id): p for p in preferences if p.ref.kind is AgreementKind.PASS
    }
    out: list[EventEnvelope] = []
    new_keys: list[str] = []

    # ① 카드 할부 다음 청구일
    for p in sorted(passes, key=lambda x: (x.member.member_id, x.pass_id)):
        pref = prefs.get((p.member.member_id, p.pass_id))
        hit = due_installment_trigger(p, pref, as_of)
        if hit is None:
            continue
        offset, on = hit
        inst = p.payment.installment
        assert inst is not None and inst.next_billing_on is not None
        key = installment_key(p, offset, replay_id)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        out.append(
            _envelope(
                key=key,
                owner_id=p.member.member_id,
                pass_id=p.pass_id,
                kind=EventKind.PREPAY_DEADLINE,
                source_ref=f"prepay:{p.pass_id}:installment:{inst.next_billing_on}:D-{offset}",
                occurred_at=datetime.combine(on, time.min, KST),
                as_of=as_of,
                replay_id=replay_id,
                sequence=next_sequence(),
                now=now,
                event_id_prefix="prepay-deadline",
            )
        )

    # ② 요청서 발송 후 7일 미답변 재확인
    pass_by_id = {p.pass_id: p for p in passes}
    case_by_id = {c.case_id: c for c in cases}
    drafts = list(drafts)
    sent_manual = dict(sent_by_draft or {})
    outbox_sent = {item.draft_id: item.saved_at for item in outbox}
    answered = set(answered_drafts)
    superseded_cases = {c.supersedes_case_id for c in cases if c.supersedes_case_id}
    superseded_drafts = {d.supersedes_draft_id for d in drafts if d.supersedes_draft_id}
    skipped_status = {
        DraftStatus.REJECTED,
        DraftStatus.INVALIDATED,
        DraftStatus.SUPERSEDED,
    }

    for d in sorted(drafts, key=lambda x: x.draft_id):
        sent_at = sent_manual.get(d.draft_id)
        if sent_at is None and replay_id is not None:
            sent_at = outbox_sent.get(d.draft_id)
        if sent_at is None:
            continue
        if d.status in skipped_status:
            continue
        if d.draft_id in answered or d.case_id in superseded_cases:
            continue
        if d.draft_id in superseded_drafts:
            continue
        case = case_by_id.get(d.case_id)
        if case is None:
            continue
        p = pass_by_id.get(case.pass_id)
        if p is None or p.is_settled() or _is_answered(p, sent_at):
            continue
        if sent_at.tzinfo is None:
            raise ValueError("발송 시각은 시간대가 있어야 함")
        sent_local = sent_at.astimezone(KST)
        sent_on = sent_local.date()
        due_on = sent_on + timedelta(days=FOLLOWUP_DAYS)
        if today < due_on:
            continue
        key = followup_key(d.draft_id, sent_on, p.member.member_id, replay_id)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        out.append(
            _envelope(
                key=key,
                owner_id=p.member.member_id,
                pass_id=p.pass_id,
                kind=EventKind.PREPAY_FOLLOWUP,
                source_ref=(f"prepay:{p.pass_id}:followup:{d.draft_id}:{sent_on.isoformat()}"),
                occurred_at=datetime.combine(due_on, time.min, KST),
                as_of=as_of,
                replay_id=replay_id,
                sequence=next_sequence(),
                now=now,
                event_id_prefix="prepay-followup",
            )
        )

    seen_keys.update(new_keys)  # 여기까지 오면 전부 성공
    return out

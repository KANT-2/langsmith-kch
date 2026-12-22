"""요청서 발송 후 7일 미답변 재확인 이벤트 (EventKind.PREPAY_FOLLOWUP) — Wave 3 / 10.

- 대상: 모의 발송함(OutboxItem.saved_at)에 있는 요청서(발송된 것) 중 7일이 지나도록
  답이 없는 건. 거절·무효·대체된 요청서, 정정으로 대체된 사건, 해결된 이용권,
  발송 뒤 해결 기록이나 H9 응답이 생긴 건은 뺀다
- 발송일(KST) + 7일이 지나면 1회. 같은 요청서·같은 발송일은 다시 만들지 않는다
- 이벤트를 넘기면 라우터가 N27(업체 답변·재확인) 알림으로 바꾼다
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from datetime import datetime, time, timedelta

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
    SourceKind,
)

FOLLOWUP_DAYS = 7
SKIPPED_STATUS = {DraftStatus.REJECTED, DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED}


def followup_key(draft_id: str, sent_on, owner_id: str, replay_id: str | None = None) -> str:
    parts = (owner_id, f"pass-draft:{draft_id}", "followup7", sent_on.isoformat())
    return replay_key_prefix(replay_id) + "|".join(map(str, parts))


def check_prepay_followups(
    passes: Iterable[Pass],
    cases: Iterable[Case],
    drafts: Iterable[Draft],
    outbox: Iterable[OutboxItem],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    answered_case_ids: Iterable[str] = (),
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
    actual_sent_by_draft: dict[str, datetime] | None = None,
) -> list[EventEnvelope]:
    """새로 만들 PREPAY_FOLLOWUP 이벤트 목록. 모델을 부르지 않는 순수 코드다.

    모의 발송과 실제 발송을 구분한다 (#49): 실제 점검(replay_id 없음)에서는 사용자가
    '보냈어요'로 기록한 실제 발송 시각(actual_sent_by_draft)만 본다. 모의 발송함(outbox)은
    시연·평가 재생(replay_id 있음)에서만 발송 시각으로 쓴다.
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    today = as_of.astimezone(KST).date()
    passes = list(passes)
    cases = list(cases)
    drafts = list(drafts)
    pass_by_id = {p.pass_id: p for p in passes}
    case_by_id = {c.case_id: c for c in cases}
    answered = set(answered_case_ids)
    superseded_cases = {c.supersedes_case_id for c in cases if c.supersedes_case_id}
    superseded_drafts = {d.supersedes_draft_id for d in drafts if d.supersedes_draft_id}
    actual = dict(actual_sent_by_draft or {})
    if replay_id is not None:
        sent_by_draft = {o.draft_id: o.saved_at for o in outbox}
        sent_by_draft.update(actual)
    else:
        sent_by_draft = actual
    out: list[EventEnvelope] = []
    new_keys: list[str] = []

    for d in sorted(drafts, key=lambda x: x.draft_id):
        sent_at = sent_by_draft.get(d.draft_id)
        if sent_at is None or d.status in SKIPPED_STATUS:
            continue
        if d.case_id in superseded_cases or d.draft_id in superseded_drafts:
            continue
        if d.case_id in answered or d.draft_id in answered:
            continue
        case = case_by_id.get(d.case_id)
        if case is None:
            continue
        p = pass_by_id.get(case.pass_id)
        if p is None or p.is_settled():
            continue
        if sent_at.tzinfo is None:
            raise ValueError("발송 시각은 시간대가 있어야 함")
        if any(r.recorded_at >= sent_at for r in p.resolutions):
            continue  # 보낸 뒤 해결 기록이 생기면 답을 받은 것으로 본다
        sent_on = sent_at.astimezone(KST).date()
        due_on = sent_on + timedelta(days=FOLLOWUP_DAYS)
        if today < due_on:
            continue
        key = followup_key(d.draft_id, sent_on, p.member.member_id, replay_id)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        digest = hashlib.sha256(key.encode()).hexdigest()
        out.append(
            EventEnvelope(
                event_id=f"prepay-followup-{digest[:16]}",
                owner_id=p.member.member_id,
                ref=AgreementRef(
                    kind=AgreementKind.PASS, ref_id=p.pass_id, owner_id=p.member.member_id
                ),
                kind=EventKind.PREPAY_FOLLOWUP,
                source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
                source_ref=f"prepay:{p.pass_id}:followup:{d.draft_id}:{sent_on.isoformat()}",
                payload_hash=digest,
                occurred_at=datetime.combine(due_on, time.min, KST),
                received_at=now(),
                as_of=as_of,
                sequence=next_sequence(),
                replay_id=replay_id,
            )
        )
    seen_keys.update(new_keys)
    return out

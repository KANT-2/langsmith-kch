"""H9 환불 예정일 경과 확인 이벤트 (EventKind.PREPAY_REFUND_CHECK).

떼돈_v1.5_PM반영.html H9 (S17)
- "약속한 날이 지났어요. 계좌를 보지 않아요 · 미확인 ≠ 받지 못함 · 앱 안에서 여쭤봐요"
- 대상: 환불 예정일(expected_refund_on)이 기록된 선결제 사건 중 아직 응답이 없는 건(WAITING)
- as_of(KST 날짜)가 예정일을 지났는데 입금 확인 기록(ResolutionKind.REFUND_RECEIVED)이 없으면
  H9 확인 요청 이벤트 1건 (알림은 N28 '환불 예정일이 지났어요')
- 중복 방지 키 = 출처(live/replay) · 사용자 · 이용권 · 사건 · 예정일 · 계약 버전
  같은 예정일은 한 번만. 바뀌면 새 키라 다시 점검한다
- 응답(received/not_received)을 받은 건, 해결(settled)·입금 확인 기록이 있는 이용권은 만들지 않는다

판단(ACTION/SILENT/HOLD)은 하지 않는다. 이벤트를 넘기면 정책이 확인 요청을 보여 준다.
"""

import hashlib
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta

from app.events.deadline import KST, replay_key_prefix
from app.schemas import (
    AgreementKind,
    AgreementRef,
    EventEnvelope,
    EventKind,
    Pass,
    RefundCheck,
    RefundCheckStatus,
    ResolutionKind,
    SourceKind,
)


def refund_check_key(p: Pass, check: RefundCheck, replay_id: str | None = None) -> str:
    """중복 방지 키. 이용권·사건·예정일·계약 버전이 같으면 한 번만 만든다."""
    parts = (
        p.member.member_id,
        f"pass:{p.pass_id}",
        f"refund:{check.case_id}",
        check.expected_refund_on.isoformat(),
        f"c{p.contract.version}",
    )
    key = replay_key_prefix(replay_id) + "|".join(map(str, parts)) + "|overdue"
    if check.snoozed_until is not None:
        key += f"|snooze:{check.snoozed_until.isoformat()}"
    return key


def is_overdue(expected_on: date, as_of: datetime) -> bool:
    """as_of(KST) 기준 예정일이 지났나. 예정일 당일은 아직 지나지 않은 것으로 본다."""
    return as_of.astimezone(KST).date() > expected_on


def has_refund_received(p: Pass) -> bool:
    """입금 확인 기록이 있나 (환불 받았어요 해결 기록 또는 H9 '받았어요' 응답)."""
    return any(r.kind is ResolutionKind.REFUND_RECEIVED for r in p.resolutions)


def check_refund_checks(
    passes: Iterable[Pass],
    checks: Iterable[RefundCheck],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
) -> list[EventEnvelope]:
    """새로 만들 H9 환불 예정일 경과 확인 이벤트 목록. 모델을 부르지 않는 순수 코드다.

    seen_keys: 이미 만든 키 (저장소가 갖고 있다). 전부 성공한 뒤에만 새 키를 추가한다
    next_sequence: 사용자별 접수 순번을 하나 받는 함수 (저장소가 부여)
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    pass_by_id = {p.pass_id: p for p in passes}
    out: list[EventEnvelope] = []
    new_keys: list[str] = []

    for c in sorted(checks, key=lambda x: x.case_id):
        if c.status is not RefundCheckStatus.WAITING:
            continue  # 받았어요 / 아직 못 받았어요로 이미 응답
        p = pass_by_id.get(c.pass_id)
        if p is None or p.is_settled() or has_refund_received(p):
            continue  # 입금 확인 기록이 있으면 여쭤보지 않는다
        if c.snoozed_until is not None and as_of < c.snoozed_until:
            continue
        if not is_overdue(c.expected_refund_on, as_of):
            continue
        key = refund_check_key(p, c, replay_id)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        digest = hashlib.sha256(key.encode()).hexdigest()
        occurred = datetime.combine(c.expected_refund_on + timedelta(days=1), time.min, KST)
        out.append(
            EventEnvelope(
                event_id=f"prepay-refund-{digest[:16]}",
                owner_id=p.member.member_id,
                ref=AgreementRef(
                    kind=AgreementKind.PASS, ref_id=p.pass_id, owner_id=p.member.member_id
                ),
                kind=EventKind.PREPAY_REFUND_CHECK,
                source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
                source_ref=(
                    f"prepay:{p.pass_id}:refund:{c.case_id}:{c.expected_refund_on.isoformat()}"
                ),
                payload_hash=digest,
                occurred_at=occurred,
                received_at=now(),
                as_of=as_of,
                sequence=next_sequence(),
                replay_id=replay_id,
            )
        )

    seen_keys.update(new_keys)  # 여기까지 오면 전부 성공
    return out


def follow_up_steps(p: Pass) -> list[str]:
    """A12 '아직 못 받았어요' 후속 조치 — 재요청 → 카드사 → 소비자 상담."""
    steps = ["1. 가게에 다시 요청 — 지난 요청서를 날짜만 바꿔 다시 보내요"]
    inst = p.payment.installment
    if inst is not None and inst.paid_count < inst.months:
        steps.append(f"2. 카드사 할부 항변 알아보기 — 남은 할부 {inst.months - inst.paid_count}회")
    else:
        steps.append("2. 카드사에 결제 취소·분쟁 조정을 문의해 보세요")
    steps.append("3. 소비자 상담 — 1372 소비자상담센터")
    return steps

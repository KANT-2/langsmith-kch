"""H9 환불 예정일 경과 확인 이벤트 (EventKind.PREPAY_REFUND_CHECK) — Wave 3 / 10.

떼돈_v1.5_PM반영.html H9 (S17)
- "약속한 날이 지났어요. 계좌를 보지 않아요 · 미확인 ≠ 받지 못함 · 앱 안에서 여쭤봐요"
- 대상: 환불 예정일(expected_refund_on)이 기록된 선결제 사건 중 아직 응답이 없는 건(WAITING),
  또는 '나중에'(LATER)로 3일 유예한 뒤 snooze_until이 지난 건
- as_of(KST 날짜)가 예정일을 지났는데 입금 확인 기록(해결)이 없으면 H9 확인 요청 이벤트 1건
  (알림은 N28 '환불 예정일이 지났어요')
- 중복 방지 키 = 출처(live/replay) · 이용권 · 사건 · 예정일 · 계약 버전 · 재질문 라운드
- 정정·대체된 사건(superseded_case_ids)은 만들지 않는다 (PR #50 리뷰 P1-2)
- 응답(received/partial/not_received)을 받은 건, 해결(settled)된 이용권은 만들지 않는다
- '나중에'로 미룬 건은 snooze_until이 되면 다시 묻는다 (새 라운드 키)

판단(ACTION/SILENT/HOLD)은 하지 않는다. 이벤트를 넘기면 정책이 확인 요청을 보여 준다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.events.deadline import KST, replay_key_prefix
from app.schemas import (
    AgreementKind,
    AgreementRef,
    EventEnvelope,
    EventKind,
    InstallmentDispute,
    Pass,
    PaymentMethod,
    RefundCheck,
    RefundCheckStatus,
    RefundFollowUp,
    ResolutionKind,
    SourceKind,
)
from app.verify.money import summarize

FOLLOWUP_DAYS = 7  # 요청서 발송 후 재확인까지
LATER_SNOOZE_DAYS = 3  # '잘 모르겠어요 · 나중에' 다시 물어보기까지
# A12·A13은 개별 행동 ID가 아니라 화면 묶음(화면 코드)이다.
# A12 = '미수령 · 다음 행동' 화면(재요청·카드 문의·소비자 상담 단계를 한 화면에서 안내),
# A13 = '카드 할부 항변 안내' 화면. 단계별 유일한 식별자는 RefundFollowUp.kind다.
# (프로토타입 H9 → A12 화면 안의 H4 '다시 요청서 준비'·A13 버튼과 같은 묶음)
FOLLOWUP_SCREEN_ACTION = "A12"
FOLLOWUP_SCREEN_CARD_DEFENSE = "A13"


@dataclass(frozen=True)
class CheckEvent:
    """확인 요청 이벤트와 그 주인(check) 쌍. source_ref를 위치로 파싱하지 않게 한다."""

    check: RefundCheck
    event: EventEnvelope
    round_no: int = 0  # 0 = 첫 확인, 1+ = '나중에' 뒤 재질문

    def __getattr__(self, name: str):
        # #50 호환: 예전엔 EventEnvelope를 바로 돌려줬다. e.kind 등은 이벤트로 넘긴다
        return getattr(self.event, name)


def refund_check_key(
    p: Pass,
    check: RefundCheck,
    replay_id: str | None = None,
    *,
    round_no: int = 0,
) -> str:
    """중복 방지 키. 이용권·사건·예정일·계약 버전·재질문 라운드가 같으면 한 번만."""
    parts = (
        p.member.member_id,
        f"pass:{p.pass_id}",
        f"refund:{check.case_id}",
        check.expected_refund_on.isoformat(),
        f"c{p.contract.version}",
    )
    suffix = "|overdue" if round_no == 0 else f"|overdue|r{round_no}"
    return replay_key_prefix(replay_id) + "|".join(map(str, parts)) + suffix


def is_overdue(expected_on: date, as_of: datetime) -> bool:
    """as_of(KST) 기준 예정일이 지났나. 예정일 당일은 아직 지나지 않은 것으로 본다."""
    return as_of.astimezone(KST).date() > expected_on


def awaits_due_date(check: RefundCheck) -> bool:
    """약속한 날을 아직 기다리는 중인가 (한 번도 여쭤보지 않은 건).

    예정일 전에 일부만 받았다고 먼저 알려 준 건도 남은 금액을 그날 여쭤봐야 하므로 포함한다.
    예정일이 지난 뒤에 답한 일부 수령은 이미 답한 것이라 포함하지 않는다.
    """
    if check.checked_event_id is not None:
        return False
    if check.status is RefundCheckStatus.PARTIAL:
        return check.responded_at is not None and not is_overdue(
            check.expected_refund_on, check.responded_at
        )
    return check.status is RefundCheckStatus.WAITING


def later_due(check: RefundCheck, as_of: datetime) -> bool:
    """'나중에' 유예가 끝나 다시 물어볼 날이 됐나 (snooze_until 당일부터)."""
    if check.snooze_until is None:
        return True
    return as_of.astimezone(KST).date() >= check.snooze_until


def has_refund_received(p: Pass) -> bool:
    """입금 확인 기록이 있나 (환불 받았어요 해결 기록 또는 H9 '받았어요' 응답)."""
    return any(r.kind is ResolutionKind.REFUND_RECEIVED for r in p.resolutions)


def expected_refund_amount(p: Pass) -> int | None:
    """계약 기준 남은 수업 금액 (단순 환산). 모르면 None."""
    m = summarize(p)
    return m.unused_value


def installment_dispute(p: Pass) -> InstallmentDispute | None:
    """A13 카드 할부 항변 정보. 카드 할부이고 남은 회차가 있을 때만."""
    inst = p.payment.installment
    if (
        p.payment.method is not PaymentMethod.CARD_INSTALLMENT
        or inst is None
        or inst.paid_count >= inst.months
    ):
        return None
    left = inst.months - inst.paid_count
    return InstallmentDispute(
        months=inst.months,
        paid_count=inst.paid_count,
        remaining_count=left,
        remaining_amount=p.payment.amount * left // inst.months,
        next_billing_on=inst.next_billing_on,
    )


def _won(value: int) -> str:
    return f"{value:,}원"


def follow_up_steps(p: Pass) -> list[str]:
    """A12 '아직 못 받았어요' 후속 조치 요약 — 재요청 → 카드사 → 소비자 상담."""
    steps = ["1. 가게에 다시 요청 — 지난 요청서를 날짜만 바꿔 다시 보내요"]
    inst = p.payment.installment
    if (
        p.payment.method is PaymentMethod.CARD_INSTALLMENT
        and inst is not None
        and inst.paid_count < inst.months
    ):
        steps.append(f"2. 카드사 할부 항변 알아보기 — 남은 할부 {inst.months - inst.paid_count}회")
    else:
        steps.append("2. 카드사에 결제 취소·분쟁 조정을 문의해 보세요")
    steps.append("3. 소비자 상담 — 1372 소비자상담센터")
    return steps


def follow_up_detail(p: Pass) -> tuple[list[RefundFollowUp], InstallmentDispute | None]:
    """A12/A13 구조화된 후속 조치. 화면이 단계별 버튼으로 쓴다."""
    dispute = installment_dispute(p)
    card_detail = (
        f"남은 할부 {dispute.remaining_count}회"
        + (f" · {_won(dispute.remaining_amount)}" if dispute.remaining_amount is not None else "")
        if dispute is not None
        else "할부가 아니면 카드사 결제 취소·분쟁 조정을 문의해 보세요"
    )
    steps = [
        RefundFollowUp(
            step=1,
            kind="re_request",
            code=FOLLOWUP_SCREEN_ACTION,
            title="가게에 다시 요청",
            detail="지난 요청서를 날짜만 바꿔 다시 보내요",
            action="다시 요청서 준비",
            available=True,
        ),
        RefundFollowUp(
            step=2,
            kind="card_installment" if dispute is not None else "card_dispute",
            code=FOLLOWUP_SCREEN_CARD_DEFENSE if dispute is not None else FOLLOWUP_SCREEN_ACTION,
            title="카드사 할부 항변" if dispute is not None else "카드사 결제 취소·분쟁 조정",
            detail=card_detail,
            action="카드사 할부 항변 보기" if dispute is not None else "카드사 문의 안내 보기",
            available=True,
        ),
        RefundFollowUp(
            step=3,
            kind="consumer_agency",
            code=FOLLOWUP_SCREEN_ACTION,
            title="소비자 상담 안내",
            detail="1372 소비자상담센터",
            action="1372 안내 보기",
            available=True,
        ),
    ]
    return steps, dispute


def check_refund_checks(
    passes: Iterable[Pass],
    checks: Iterable[RefundCheck],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
    superseded_case_ids: Iterable[str] = (),
) -> list[CheckEvent]:
    """새로 만들 H9 환불 예정일 경과 확인 이벤트 목록. 모델을 부르지 않는 순수 코드다.

    seen_keys: 이미 만든 키 (저장소가 갖고 있다). 전부 성공한 뒤에만 새 키를 추가한다
    next_sequence: 사용자별 접수 순번을 하나 받는 함수 (저장소가 부여)
    superseded_case_ids: 정정·대체된 사건 ID — 그 사건의 확인 요청은 만들지 않는다
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    pass_by_id = {p.pass_id: p for p in passes}
    superseded = set(superseded_case_ids)
    out: list[CheckEvent] = []
    new_keys: list[str] = []

    for c in sorted(checks, key=lambda x: x.case_id):
        if c.case_id in superseded:
            continue  # 정정·대체된 사건의 옛 N28은 자동 제외
        if c.status is RefundCheckStatus.LATER:
            if not later_due(c, as_of):
                continue
            round_no = c.reask_count + 1
        elif c.status is RefundCheckStatus.WAITING:
            if c.snooze_until is not None and not later_due(c, as_of):
                continue
            round_no = 0
        elif awaits_due_date(c):
            round_no = 0  # 예정일 전에 일부만 받은 건: 남은 금액을 약속한 날 여쭤본다
        else:
            continue  # 받았어요 / 일부 / 못 받았어요 / 대체됨으로 이미 응답
        p = pass_by_id.get(c.pass_id)
        if p is None or p.is_settled():
            continue  # 해결된 이용권은 조용히
        if c.status is RefundCheckStatus.WAITING and round_no == 0 and has_refund_received(p):
            # 다른 경로로 이미 입금 확인 기록(전액 해결)이 생겼으면 첫 질문은 건너뛴다.
            # 일부 환불(settles_all=False)만 받은 경우에는 남은 금액을 계속 챙긴다.
            if any(
                r.kind is ResolutionKind.REFUND_RECEIVED and r.settles_all for r in p.resolutions
            ):
                continue
        if not is_overdue(c.expected_refund_on, as_of):
            continue
        key = refund_check_key(p, c, replay_id, round_no=round_no)
        if key in seen_keys or key in new_keys:
            continue
        new_keys.append(key)
        digest = hashlib.sha256(key.encode()).hexdigest()
        occurred = datetime.combine(c.expected_refund_on + timedelta(days=1), time.min, KST)
        if round_no > 0 and c.snooze_until is not None:
            occurred = datetime.combine(c.snooze_until, time.min, KST)
        source_ref = f"prepay:{p.pass_id}:refund:{c.case_id}:{c.expected_refund_on.isoformat()}"
        if round_no > 0:
            source_ref += f":r{round_no}"
        event = EventEnvelope(
            event_id=f"prepay-refund-{digest[:16]}",
            owner_id=p.member.member_id,
            ref=AgreementRef(
                kind=AgreementKind.PASS, ref_id=p.pass_id, owner_id=p.member.member_id
            ),
            kind=EventKind.PREPAY_REFUND_CHECK,
            source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
            source_ref=source_ref,
            payload_hash=digest,
            occurred_at=occurred,
            received_at=now(),
            as_of=as_of,
            sequence=next_sequence(),
            replay_id=replay_id,
        )
        out.append(CheckEvent(check=c, event=event, round_no=round_no))

    seen_keys.update(new_keys)  # 여기까지 오면 전부 성공
    return out

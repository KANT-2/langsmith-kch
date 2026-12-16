"""기한 점검 — 약속 기한과 알림 선호를 보고 DEADLINE 이벤트를 만든다. 담당: 테크 리드.

기획안 v1.4 08-1 '먼저 알아차리는 장면'. 사용자 입력 없이 서버가 먼저 확인한다.

- 언제 부르나: 접속할 때, 시연에서 as_of(가상 시각)를 옮길 때. 상시 스케줄러는 P1
- 무엇을 만드나: source_kind=internal인 EventEnvelope. 화면 출처 배지 '약속씨가 먼저 확인했어요'
  시연에서 as_of를 옮겨 부르면 replay_id를 넘긴다 → source_kind=replay, 배지 '예제 재생'
- 판단(ACTION/SILENT/HOLD)은 하지 않는다. 이벤트를 넘기면 정책(PM)이 판단한다

발생 시점 (12/16 결정)
- 알림 시점: Preference.reminder_enabled=True면 기한 reminder_days일 전 (3 또는 0=당일)
- 기한 당일: 알림 설정과 상관없이 1건 (입금 미확인 HOLD 판단용)
- 상환 중(active)이고 원금·기한이 있는 차용만. 완료·취소·검토 대기는 만들지 않는다
- as_of가 여러 시점을 지나쳤으면 가장 최근 시점 하나만 (지난 D-3 알림을 기한 뒤에 보내지 않음)

중복 방지 키 = 사용자 · 약속 · 기한 · 조건 버전 · 시점(D-n).
같은 키는 다시 만들지 않는다. 기한이나 조건 버전이 바뀌면(양측 확인 후) 새 키라 다시 점검한다.
"""

import hashlib
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.schemas import (
    AgreementKind,
    AgreementRef,
    EventEnvelope,
    EventKind,
    LoanAgreement,
    LoanStatus,
    Preference,
    SourceKind,
)

KST = ZoneInfo("Asia/Seoul")


def deadline_key(loan: LoanAgreement, offset_days: int) -> str:
    """중복 방지 키. 같은 키의 기한 이벤트는 한 번만 만든다."""
    parts = (loan.owner_id, f"loan:{loan.loan_id}", loan.due_on, f"t{loan.terms_version}")
    return "|".join(map(str, parts)) + f"|D-{offset_days}"


def trigger_offsets(pref: Preference | None) -> list[int]:
    """기한 며칠 전에 점검할지. 큰 값(이른 시점)부터. 당일(0)은 항상 들어간다."""
    offsets = {0}
    if pref is not None and pref.reminder_enabled is True and pref.reminder_days is not None:
        offsets.add(pref.reminder_days)
    return sorted(offsets, reverse=True)


def due_trigger(
    loan: LoanAgreement, pref: Preference | None, as_of: datetime
) -> tuple[int, date] | None:
    """as_of 기준으로 지금 점검할 시점 (D-n, 그 날짜). 아직 아무 시점도 안 왔으면 None."""
    if loan.status is not LoanStatus.ACTIVE or loan.due_on is None:
        return None
    today = as_of.astimezone(KST).date()
    reached = [
        (n, loan.due_on - timedelta(days=n))
        for n in trigger_offsets(pref)
        if loan.due_on - timedelta(days=n) <= today
    ]
    return min(reached, default=None)  # 가장 최근에 지난 시점 = n이 가장 작은 것


def check_deadlines(
    loans: Iterable[LoanAgreement],
    preferences: Iterable[Preference],
    as_of: datetime,
    seen_keys: set[str],
    next_sequence: Callable[[], int],
    *,
    replay_id: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(KST),
) -> list[EventEnvelope]:
    """새로 만들 DEADLINE 이벤트 목록. 모델을 부르지 않는 순수 코드다.

    seen_keys: 이미 만든 키 (저장소가 갖고 있다). 만든 키는 여기에 추가한다
    next_sequence: 사용자별 접수 순번을 하나 받는 함수 (저장소가 부여)
    replay_id: 시연·평가 재생이면 시나리오 ID (예: "S14-A"). 실제 점검이면 None
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    prefs = {p.ref.ref_id: p for p in preferences if p.ref.kind is AgreementKind.LOAN}
    out: list[EventEnvelope] = []
    for loan in sorted(loans, key=lambda x: x.loan_id):
        pref = prefs.get(loan.loan_id)
        if pref is not None and pref.ref.owner_id != loan.owner_id:
            pref = None  # 다른 사용자의 선호는 쓰지 않는다
        hit = due_trigger(loan, pref, as_of)
        if hit is None:
            continue
        offset, on = hit
        key = deadline_key(loan, offset)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        digest = hashlib.sha256(key.encode()).hexdigest()
        out.append(
            EventEnvelope(
                event_id=f"deadline-{digest[:16]}",
                owner_id=loan.owner_id,
                ref=AgreementRef(
                    kind=AgreementKind.LOAN, ref_id=loan.loan_id, owner_id=loan.owner_id
                ),
                kind=EventKind.DEADLINE,
                source_kind=SourceKind.REPLAY if replay_id else SourceKind.INTERNAL,
                source_ref=f"deadline:{loan.loan_id}:{loan.due_on}:D-{offset}",
                payload_hash=digest,
                occurred_at=datetime.combine(on, time.min, KST),  # 그 시점이 된 날 0시
                received_at=now(),
                as_of=as_of,
                sequence=next_sequence(),
                replay_id=replay_id,
            )
        )
    return out

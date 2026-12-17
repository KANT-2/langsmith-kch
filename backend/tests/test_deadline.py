"""기한 점검 (기획안 v1.4 08-1, S14). 예제: 가상 A가 B에게 100만 원, 기한 2027-01-25, 30만 상환."""

import itertools
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.events.deadline import check_deadlines, deadline_key, replay_key_prefix, trigger_offsets
from app.schemas import LoanAgreement, Preference

FIX = Path(__file__).parent / "fixtures"
KST = ZoneInfo("Asia/Seoul")
NOW = datetime(2027, 1, 1, tzinfo=KST)


def loan(**kw) -> LoanAgreement:
    data = json.loads((FIX / "loan_user_a.json").read_text(encoding="utf-8"))
    return LoanAgreement.model_validate({**data, **kw})


def pref(enabled: bool | None = True, days: int | None = 3, owner: str = "user-a") -> Preference:
    return Preference.model_validate(
        {
            "ref": {"kind": "loan", "ref_id": "loan-a-b", "owner_id": owner},
            "version": 1,
            "reminder_enabled": enabled,
            "reminder_days": days,
            "updated_at": "2026-12-16T09:00:00+09:00",
        }
    )


def at(day: str, hour: int = 9) -> datetime:
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour, tzinfo=KST)


def run(as_of: datetime, loans=None, prefs=None, seen=None, **kw):
    seq = itertools.count(1)
    return check_deadlines(
        loans if loans is not None else [loan()],
        prefs if prefs is not None else [pref()],
        as_of,
        seen if seen is not None else set(),
        lambda: next(seq),
        now=lambda: NOW,
        **kw,
    )


def test_d3_reminder_is_created_as_internal_event():
    [e] = run(at("2027-01-22"))
    assert e.kind == "deadline" and e.source_kind == "internal" and e.replay_id is None
    assert e.ref.ref_id == "loan-a-b" and e.owner_id == "user-a"
    assert e.source_ref == "deadline:loan-a-b:2027-01-25:D-3"
    assert e.occurred_at == datetime(2027, 1, 22, tzinfo=KST)
    assert e.as_of == at("2027-01-22") and e.sequence == 1


def test_before_reminder_point_nothing():
    assert run(at("2027-01-21", 23)) == []


def test_same_point_is_not_created_twice():
    seen: set[str] = set()
    assert len(run(at("2027-01-22"), seen=seen)) == 1
    assert run(at("2027-01-22", 18), seen=seen) == []
    assert run(at("2027-01-23"), seen=seen) == []  # D-3 이후, 당일 전


def test_due_day_event_after_reminder():
    seen: set[str] = set()
    run(at("2027-01-22"), seen=seen)
    [e] = run(at("2027-01-25"), seen=seen)
    assert e.source_ref.endswith(":D-0")


@pytest.mark.parametrize(
    ("enabled", "days"),
    [(False, None), (None, None)],  # 알림 끔, 아직 안 고름
)
def test_reminder_off_or_unset_only_due_day(enabled, days):
    assert run(at("2027-01-22"), prefs=[pref(enabled, days)]) == []
    [e] = run(at("2027-01-25"), prefs=[pref(enabled, days)])
    assert e.source_ref.endswith(":D-0")


def test_no_preference_only_due_day():
    assert run(at("2027-01-22"), prefs=[]) == []
    assert len(run(at("2027-01-25"), prefs=[])) == 1


def test_same_day_reminder_is_one_event():
    assert trigger_offsets(pref(True, 0)) == [0]
    assert len(run(at("2027-01-25"), prefs=[pref(True, 0)])) == 1


def test_jumping_past_points_creates_only_the_latest():
    """시연에서 as_of를 기한 뒤로 옮기면 지난 D-3 알림은 만들지 않는다."""
    [e] = run(at("2027-02-01"))
    assert e.source_ref.endswith(":D-0")


PAID_OFF = [
    {
        "repayment_id": "r-all",
        "amount": 1_000_000,
        "on": "2027-01-20",
        "evidence_ref": "ev",
        "status": "confirmed",
    }
]


@pytest.mark.parametrize(
    "kw",
    [{"status": "completed", "repayments": PAID_OFF}, {"status": "cancelled"}],
)
def test_finished_loans_get_no_events(kw):
    assert run(at("2027-01-25"), loans=[loan(**kw)]) == []


def test_pending_review_loan_gets_no_events():
    cand = loan(status="pending_review", due_on=None, principal=None)
    assert run(at("2027-01-25"), loans=[cand]) == []


def test_changed_terms_are_checked_again():
    """양측 확인으로 기한이 바뀌면 새 키라 다시 점검한다 (S11 → S14)."""
    seen: set[str] = set()
    run(at("2027-01-22"), seen=seen)
    moved = loan(due_on="2027-02-25", terms_version=2)
    assert run(at("2027-01-25"), loans=[moved], seen=seen) == []  # 새 기한은 아직 멀다
    [e] = run(at("2027-02-22"), loans=[moved], seen=seen)
    assert e.source_ref == "deadline:loan-a-b:2027-02-25:D-3"


def test_key_includes_owner_loan_due_terms_and_offset():
    assert deadline_key(loan(), 3) == "live|user-a|loan:loan-a-b|2027-01-25|t1|D-3"
    assert deadline_key(loan(), 3, "S14-A").startswith("replay:S14-A|user-a|")


def test_event_id_is_stable_for_same_key():
    a = run(at("2027-01-22"))[0].event_id
    b = run(at("2027-01-22", 20))[0].event_id
    assert a == b


def test_other_users_preference_is_ignored():
    """다른 사람의 선호(같은 loan_id)로 알림을 켜지 않는다."""
    assert run(at("2027-01-22"), prefs=[pref(owner="user-b")]) == []


def test_replay_marks_source_kind():
    [e] = run(at("2027-01-22"), replay_id="S14-A")
    assert e.source_kind == "replay" and e.replay_id == "S14-A"


def test_sequence_comes_from_caller_in_loan_order():
    loans = [loan(loan_id="loan-z"), loan(loan_id="loan-a")]
    events = run(at("2027-01-25"), loans=loans, prefs=[])
    assert [(e.ref.ref_id, e.sequence) for e in events] == [("loan-a", 1), ("loan-z", 2)]


def test_naive_as_of_is_rejected():
    with pytest.raises(ValueError):
        run(datetime(2027, 1, 22))


def test_as_of_uses_korean_date():
    """UTC 1/21 16:00 = KST 1/22 01:00 → D-3."""
    utc = datetime(2027, 1, 21, 16, tzinfo=ZoneInfo("UTC"))
    assert len(run(utc)) == 1


# --- 리뷰 007 ---


def test_r007_1_sequence_failure_leaves_no_key_and_retry_works():
    """리뷰 반례: 순번 발급이 실패해도 키가 남아 영구 누락되면 안 된다."""
    seen: set[str] = set()

    def broken() -> int:
        raise ValueError("순번 발급 실패")

    with pytest.raises(ValueError):
        check_deadlines([loan()], [pref()], at("2027-01-22"), seen, broken, now=lambda: NOW)
    assert seen == set()
    assert len(run(at("2027-01-22"), seen=seen)) == 1


def test_r007_1_failure_on_second_loan_keeps_first_loan_key_out_too():
    seen: set[str] = set()
    calls = itertools.count(1)

    def fail_second() -> int:
        n = next(calls)
        if n == 2:
            raise ValueError("두 번째에서 실패")
        return n

    loans = [loan(loan_id="loan-a"), loan(loan_id="loan-b")]
    with pytest.raises(ValueError):
        check_deadlines(loans, [], at("2027-01-25"), seen, fail_second, now=lambda: NOW)
    assert seen == set()
    assert len(run(at("2027-01-25"), loans=loans, prefs=[], seen=seen)) == 2


def test_r007_2_replay_and_live_do_not_block_each_other():
    """리뷰 반례: D-3 재생 뒤 같은 날 실제 점검이 빈 결과가 되면 안 된다."""
    seen: set[str] = set()
    [r] = run(at("2027-01-22"), seen=seen, replay_id="S14-A")
    [live] = run(at("2027-01-22"), seen=seen)
    assert (r.source_kind, live.source_kind) == ("replay", "internal")
    assert r.event_id != live.event_id
    assert run(at("2027-01-22"), seen=seen, replay_id="S14-B") != []  # 다른 재생도 따로


def test_r007_2_rewinding_a_replay_clears_only_that_replay():
    seen: set[str] = set()
    run(at("2027-01-22"), seen=seen, replay_id="S14-A")
    run(at("2027-01-22"), seen=seen)
    assert run(at("2027-01-22"), seen=seen, replay_id="S14-A") == []
    seen -= {k for k in seen if k.startswith(replay_key_prefix("S14-A"))}  # 되감기
    assert len(run(at("2027-01-22"), seen=seen, replay_id="S14-A")) == 1
    assert run(at("2027-01-22"), seen=seen) == []  # 실제 점검 기록은 그대로


@pytest.mark.parametrize("order", [1, -1])
def test_r007_3_same_loan_id_for_two_users_keeps_each_preference(order):
    """리뷰 반례: 다른 사용자가 같은 loan_id를 쓰면 선호가 덮였다."""
    loans = [loan(), loan(owner_id="user-b")]
    prefs = [pref(owner="user-a"), pref(enabled=False, days=None, owner="user-b")][::order]
    events = run(at("2027-01-22"), loans=loans, prefs=prefs)
    assert [e.owner_id for e in events] == ["user-a"]  # A만 D-3 켬, B는 끔

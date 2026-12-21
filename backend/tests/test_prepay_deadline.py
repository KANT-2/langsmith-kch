"""선결제 기한 점검 — 카드 할부 다음 청구일 D-3·D-0, 요청서 발송 후 7일 미답변 재확인."""

import itertools
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.events.prepay_deadline import (
    check_prepay_deadlines,
    due_installment_trigger,
    followup_key,
    installment_key,
    installment_trigger_offsets,
)
from app.schemas import (
    Case,
    Decision,
    Draft,
    OutboxItem,
    Pass,
    Preference,
    ReasonCode,
    Resolution,
    ResolutionKind,
    Route,
    VersionSnapshot,
)
from tests.test_flow import drafts, notice

KST = ZoneInfo("Asia/Seoul")
FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 1, tzinfo=KST)


def raw_pass() -> dict:
    return json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))


def make_pass(**changes) -> Pass:
    data = raw_pass()
    for path, value in changes.items():
        *head, last = path.split("__")
        node = data
        for k in head:
            node = node[k]
        node[last] = value
    return Pass.model_validate(data)


def pass_pref(enabled: bool | None = True, days: int | None = 3, owner: str = "user-a"):
    return Preference.model_validate(
        {
            "ref": {"kind": "pass", "ref_id": "pass-a", "owner_id": owner},
            "version": 1,
            "reminder_enabled": enabled,
            "reminder_days": days,
            "updated_at": "2026-12-16T09:00:00+09:00",
        }
    )


def at(day: str, hour: int = 9, minute: int = 0) -> datetime:
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour, minute, tzinfo=KST)


def run(as_of: datetime, passes=None, prefs=None, seen=None, **kw):
    seq = itertools.count(1)
    return check_prepay_deadlines(
        passes if passes is not None else [make_pass()],
        prefs if prefs is not None else [],
        as_of,
        seen if seen is not None else set(),
        lambda: next(seq),
        now=lambda: NOW,
        **kw,
    )


# ── ① 카드 할부 다음 청구일 (next_billing_on = 2026-12-25) ──────────


def test_installment_d3_event_is_created():
    [e] = run(at("2026-12-22"), passes=[make_pass()])
    assert e.kind == "prepay_deadline" and e.source_kind == "internal"
    assert e.ref.kind == "pass" and e.ref.ref_id == "pass-a" and e.owner_id == "user-a"
    assert e.source_ref == "prepay:pass-a:installment:2026-12-25:D-3"
    assert e.occurred_at == at("2026-12-22", 0)
    assert e.as_of == at("2026-12-22") and e.sequence == 1


def test_installment_before_d3_creates_nothing():
    assert run(at("2026-12-21", 23), passes=[make_pass()]) == []


def test_installment_d0_after_d3_and_dedup():
    seen: set[str] = set()
    assert len(run(at("2026-12-22"), passes=[make_pass()], seen=seen)) == 1
    assert run(at("2026-12-22", 18), passes=[make_pass()], seen=seen) == []
    assert run(at("2026-12-24"), passes=[make_pass()], seen=seen) == []
    [e] = run(at("2026-12-25"), passes=[make_pass()], seen=seen)
    assert e.source_ref.endswith(":D-0")


def test_installment_jump_past_points_creates_only_latest():
    [e] = run(at("2026-12-29"), passes=[make_pass()])
    assert e.source_ref.endswith(":D-0")


@pytest.mark.parametrize(
    ("enabled", "days", "expect_d3"),
    [(False, None, False), (None, None, True), (True, 3, True), (True, 0, False)],
)
def test_installment_preference_controls_offsets(enabled, days, expect_d3):
    pref = pass_pref(enabled, days)
    assert bool(run(at("2026-12-22"), prefs=[pref])) is expect_d3
    assert len(run(at("2026-12-25"), prefs=[pref])) == 1  # 당일은 항상


def test_installment_default_offsets_are_d3_and_d0():
    assert installment_trigger_offsets(None) == [3, 0]
    assert installment_trigger_offsets(pass_pref(True, 0)) == [0]


def test_other_owners_preference_is_ignored():
    # user-b의 '끔' 선호가 적용되면 D-3가 사라진다. 하지만 user-a는 기본 D-3·D-0
    assert len(run(at("2026-12-22"), prefs=[pass_pref(False, None, owner="user-b")])) == 1


def test_installment_skips_fully_paid_and_non_installment():
    paid_off = make_pass(
        payment__installment={"months": 6, "paid_count": 6, "next_billing_on": None}
    )
    assert run(at("2026-12-25"), passes=[paid_off]) == []
    bank = make_pass(
        payment={"method": "bank_transfer", "amount": 2400000, "paid_on": "2026-09-20"}
    )
    assert run(at("2026-12-25"), passes=[bank]) == []


def test_installment_skips_settled_and_installment_stopped():
    settled = make_pass(
        resolutions=[
            {
                "kind": "refund_received",
                "route": "business",
                "settles_all": True,
                "recorded_at": "2026-12-01T09:00:00+09:00",
                "note": "환급 받음",
            }
        ]
    )
    assert run(at("2026-12-25"), passes=[settled]) == []
    stopped = make_pass(
        resolutions=[
            {
                "kind": "installment_stopped",
                "route": "card_company",
                "recorded_at": "2026-12-01T09:00:00+09:00",
                "note": "카드사 중지",
            }
        ]
    )
    assert run(at("2026-12-25"), passes=[stopped]) == []


def test_changed_installment_round_gets_new_event():
    seen: set[str] = set()
    run(at("2026-12-22"), passes=[make_pass()], seen=seen)
    moved = make_pass(
        payment__installment={"months": 6, "paid_count": 3, "next_billing_on": "2027-01-25"}
    )
    assert run(at("2026-12-23"), passes=[moved], seen=seen) == []
    [e] = run(at("2027-01-22"), passes=[moved], seen=seen)
    assert e.source_ref == "prepay:pass-a:installment:2027-01-25:D-3"


def test_installment_key_shape():
    assert installment_key(make_pass(), 3) == (
        "live|user-a|pass:pass-a|installment|2026-12-25|c1|p2|D-3"
    )
    assert installment_key(make_pass(), 3, "S14-A").startswith("replay:S14-A|user-a|")


def test_installment_replay_separate_from_live():
    seen: set[str] = set()
    [r] = run(at("2026-12-22"), seen=seen, replay_id="S14-A")
    [live] = run(at("2026-12-22"), seen=seen)
    assert (r.source_kind, live.source_kind) == ("replay", "internal")
    assert r.event_id != live.event_id


def test_installment_naive_as_of_rejected():
    with pytest.raises(ValueError):
        run(datetime(2026, 12, 22))


def test_installment_trigger_uses_korean_date():
    utc = datetime(2026, 12, 21, 16, tzinfo=ZoneInfo("UTC"))  # KST 12/22 01:00 → D-3
    assert len(run(utc)) == 1


def test_due_installment_trigger_direct():
    hit = due_installment_trigger(make_pass(), None, at("2026-12-22"))
    assert hit is not None and hit[0] == 3


# ── ② 요청서 발송 후 7일 미답변 재확인 ────────────────────────────


def bank_pass() -> Pass:
    return make_pass(
        payment={"method": "bank_transfer", "amount": 2400000, "paid_on": "2026-09-20"}
    )


def make_case(case_id: str = "case-1", pass_id: str = "pass-a") -> Case:
    return Case(
        case_id=case_id,
        pass_id=pass_id,
        notice_id="notice-1",
        decision=Decision.ACTION,
        reasons=[ReasonCode.CLOSURE_WITH_REMAINING],
        summary="요약",
        created_at=at("2026-12-10"),
    )


def make_draft(draft_id: str = "draft-1", case_id: str = "case-1", **kw) -> Draft:
    base = dict(
        draft_id=draft_id,
        case_id=case_id,
        route=Route.BUSINESS,
        title="요청서",
        body="요청합니다",
        snapshot=VersionSnapshot(
            notice_hash="h", latest_notice_id="notice-1", contract_version=1, pass_hash="p"
        ),
        created_at=at("2026-12-10"),
    )
    return Draft.model_validate({**base, **kw})


def make_outbox(draft_id: str = "draft-1", saved_at=None) -> OutboxItem:
    return OutboxItem(
        outbox_id="out-1",
        draft_id=draft_id,
        route=Route.BUSINESS,
        saved_at=saved_at or at("2026-12-15", 10),
    )


def followups(as_of: datetime, *, passes=None, cases=None, drafts_=None, outbox=None, **kw):
    return run(
        as_of,
        passes=passes if passes is not None else [bank_pass()],
        cases=cases if cases is not None else [make_case()],
        drafts=drafts_ if drafts_ is not None else [make_draft(status="mock_sent")],
        outbox=outbox if outbox is not None else [make_outbox()],
        **({"replay_id": "followup-test"} | kw),
    )


def test_followup_after_7_days_without_answer():
    assert followups(at("2026-12-21", 9)) == []  # 6일 뒤
    [e] = followups(at("2026-12-22", 9))  # 7일 뒤
    assert e.kind == "prepay_followup" and e.ref.ref_id == "pass-a"
    assert e.source_ref == "prepay:pass-a:followup:draft-1:2026-12-15"
    assert e.occurred_at == at("2026-12-22", 0)
    assert e.owner_id == "user-a"


def test_followup_is_created_once():
    seen: set[str] = set()
    assert len(followups(at("2026-12-22"), seen=seen)) == 1
    assert followups(at("2026-12-23"), seen=seen) == []
    assert followups(at("2027-01-10"), seen=seen) == []


def test_followup_from_user_reported_sent():
    [e] = followups(
        at("2026-12-22"),
        drafts_=[make_draft(status="pending_approval")],
        outbox=[],
        sent_by_draft={"draft-1": at("2026-12-15", 10)},
    )
    assert e.kind == "prepay_followup"


def test_followup_skips_rejected_invalidated_or_answered():
    assert followups(at("2026-12-22"), drafts_=[make_draft(status="rejected")]) == []
    assert followups(at("2026-12-22"), drafts_=[make_draft(status="invalidated")]) == []
    assert followups(at("2026-12-22"), answered_drafts=["draft-1"]) == []


def test_followup_skips_when_resolution_recorded_after_sending():
    resolved = bank_pass().model_copy(
        update={
            "resolutions": [
                Resolution(
                    kind=ResolutionKind.REFUND_RECEIVED,
                    route=Route.BUSINESS,
                    settles_all=True,
                    recorded_at=at("2026-12-18"),
                    note="입금",
                )
            ]
        }
    )
    assert followups(at("2026-12-22"), passes=[resolved]) == []


def test_followup_skips_superseded_case_or_draft():
    successor_case = make_case(case_id="case-2").model_copy(update={"supersedes_case_id": "case-1"})
    assert followups(at("2026-12-22"), cases=[make_case(), successor_case]) == []
    newer_draft = make_draft(draft_id="draft-2").model_copy(
        update={"supersedes_draft_id": "draft-1"}
    )
    assert followups(at("2026-12-22"), drafts_=[make_draft(status="mock_sent"), newer_draft]) == []


def test_followup_key_includes_draft_and_sent_date():
    assert followup_key("draft-1", datetime(2026, 12, 15).date(), "user-a") == (
        "live|user-a|pass-draft:draft-1|followup7|2026-12-15"
    )


# ── API: /api/passes/prepay-deadlines · /api/drafts/{id}/sent ──────


def _tick(client, as_of: str | None = None, **kw) -> dict:
    body = {"as_of": as_of, **kw} if as_of else kw
    r = client.post("/api/passes/prepay-deadlines", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_api_tick_creates_installment_event_and_dedups(client):
    out = _tick(client, "2026-12-22T09:00:00+09:00")
    mine = [e for e in out["events"] if e["ref"]["ref_id"] == "pass-a"]
    assert len(mine) == 1
    ev = mine[0]
    assert ev["kind"] == "prepay_deadline"
    assert ev["source_ref"] == "prepay:pass-a:installment:2026-12-25:D-3"
    again = _tick(client, "2026-12-22T18:00:00+09:00")
    assert again["count"] == 0
    d0 = _tick(client, "2026-12-25T09:00:00+09:00")
    mine_d0 = [e for e in d0["events"] if e["ref"]["ref_id"] == "pass-a"]
    assert [e["source_ref"][-3:] for e in mine_d0] == ["D-0"]


def test_api_sent_then_followup_after_7_days(client):
    case = notice(client)["case"]
    draft = drafts(client, case["case_id"])["business"]
    r = client.post(
        f"/api/drafts/{draft['draft_id']}/sent",
        json={"sent_at": "2026-12-15T10:00:00+09:00"},
    )
    assert r.status_code == 200 and r.json()["recorded"] is True
    early = _tick(client, "2026-12-21T09:00:00+09:00")
    assert not [e for e in early["events"] if e["kind"] == "prepay_followup"]
    late = _tick(client, "2026-12-22T09:00:00+09:00")
    follow = [e for e in late["events"] if e["kind"] == "prepay_followup"]
    assert len(follow) == 1
    assert follow[0]["source_ref"] == f"prepay:pass-a:followup:{draft['draft_id']}:2026-12-15"
    after = _tick(client, "2026-12-23T09:00:00+09:00")
    assert after["events"] == []


def test_api_mock_sent_outbox_triggers_followup(client):
    case = notice(client)["case"]
    draft = drafts(client, case["case_id"])["business"]
    r = client.post(f"/api/drafts/{draft['draft_id']}/approve")
    assert r.status_code == 200
    outbox = client.get("/api/outbox").json()
    assert [o["draft_id"] for o in outbox] == [draft["draft_id"]]
    sent_at = datetime.fromisoformat(outbox[0]["saved_at"])
    due = sent_at + timedelta(days=7)
    as_of = due.replace(hour=9, minute=0, second=0, microsecond=0)
    live = _tick(client, as_of.isoformat())
    assert not [e for e in live["events"] if e["kind"] == "prepay_followup"]
    out = _tick(client, as_of.isoformat(), replay_id="mock-followup")
    follow = [e for e in out["events"] if e["kind"] == "prepay_followup"]
    assert len(follow) == 1
    assert draft["draft_id"] in follow[0]["source_ref"]


def test_api_sent_rejects_rejected_draft(client):
    case = notice(client)["case"]
    draft = drafts(client, case["case_id"])["business"]
    client.post(f"/api/drafts/{draft['draft_id']}/reject")
    r = client.post(f"/api/drafts/{draft['draft_id']}/sent", json={})
    assert r.status_code == 409
    assert client.post("/api/drafts/nope/sent", json={}).status_code == 404


def test_live_followup_requires_actual_send():
    assert followups(at("2026-12-22"), replay_id=None) == []
    [event] = followups(
        at("2026-12-23"),
        replay_id=None,
        sent_by_draft={"draft-1": at("2026-12-16")},
    )
    assert event.source_ref.endswith(":2026-12-16")

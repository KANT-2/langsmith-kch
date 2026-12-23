"""기본 예제 1년치 데이터(data/demo)가 실제 서비스 규칙으로 채워지는지 확인."""

import asyncio
import json
import os
import uuid
from datetime import date

import pytest

from app import demo_story
from app.approval import service as approval
from app.approval import store as store_mod
from app.approval.store import InMemoryStore
from app.config import ROOT_DIR, Settings, get_settings
from app.graph import notice_graph
from app.graph.drafting import rule_writer
from app.graph.evidence import EvidenceFinder
from app.loans import service as loans
from app.passes import refund_check
from app.personal import service as personal
from app.schemas import Decision, Notice, NoticeChannel, SourceTrust
from app.session import SessionRegistry
from app.v15 import monthly_report

EVIDENCE = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
DEMO = ROOT_DIR / "data" / "demo"


def _read(name):
    return json.loads((DEMO / name).read_text(encoding="utf-8"))


def _new_session(store=None):
    s = InMemoryStore() if store is None else store
    demo_story.fill(s, DEMO)
    return s


@pytest.fixture(scope="module")
def seeded():
    s = _new_session()
    assert store_mod.story_clock.get() is None and approval._clock is None  # 시계를 되돌렸다
    return s


def test_passes_cover_a_year_and_many_kinds(seeded):
    ps = seeded.list_passes()
    assert len(ps) == 14
    assert len({p.business.name for p in ps}) == 14
    assert {p.member.display_name for p in ps} == {"민지"}
    months = {(p.contract.signed_on.year, p.contract.signed_on.month) for p in ps}
    assert len(months) >= 10
    story = _read("story.json")
    for p in ps:
        days = story["usage_dates"][p.pass_id]
        assert len(days) == p.usage.used_sessions and days == sorted(days)
        assert days[-1] == p.usage.last_used_on.isoformat()
        assert p.contract.signed_on <= date.fromisoformat(days[0])
        assert p.usage.last_used_on <= p.contract.expires_on


def test_main_pass_matches_the_storyboard(seeded):
    p = seeded.get_pass("minji-pilates")
    c, inst = p.contract, p.payment.installment
    assert c.price * (c.total_sessions - p.usage.used_sessions) // c.total_sessions == 1_920_000
    assert c.price // inst.months * (inst.months - inst.paid_count) == 1_600_000


def test_past_refunds(seeded):
    checks = {c.pass_id: c for c in refund_check.list_checks(seeded)}
    assert checks["minji-boxing"].status.value == "received"
    assert checks["minji-boxing"].received_amount == 540_000
    swim = checks["minji-swim"]
    assert (swim.received_amount, swim.remaining_amount) == (400_000, 320_000)
    assert swim.expected_refund_on == date(2026, 12, 29)
    assert {c.created_at.month for c in seeded.list_cases()} == {6, 9}


def test_loans_and_monthly_report(seeded):
    by = {x.counterparty_ref: x for x in loans.list_loans(seeded)}
    assert loans.balance(by["하린"]) == 700_000
    assert by["도윤"].status.value == "completed"
    assert loans.balance(by["서준"]) == 2_000_000
    assert by["유진"].status.value == "pending_review"
    labels = {n: loans.view(seeded, x)["relation_label"] for n, x in by.items()}
    assert labels["하린"] == "친구" and labels["민서"] == labels["서준"] == "가족"
    got = {
        m: monthly_report.build_report(seeded, month=f"2026-{m:02d}", save=False)["totals"]
        for m in range(1, 13)
    }
    assert {m: t["actual"] for m, t in got.items() if t["actual"]} == {
        4: 100_000, 5: 200_000, 7: 540_000, 10: 400_000, 12: 300_000,
    }  # fmt: skip


def test_history_is_in_time_order(seeded):
    at = [r.at for r in seeded.list_records()]
    assert at == sorted(at)
    assert at[0].month == 3 and at[-1].month == 12


def _notice(store, item, corrects=None, body=None):
    n = Notice(
        notice_id=f"n-{item['id']}",
        business_id=store.get_pass(item["pass_id"]).business.business_id,
        channel=NoticeChannel.GROUP_CHAT,
        received_at=store_mod.now(),
        body=body or item["body"],
        corrects_notice_id=corrects,
        source_trust=SourceTrust.OFFICIAL,
    )
    case_id = store.accept_notice(n, item["pass_id"])
    asyncio.run(
        notice_graph.run(
            store, case_id, n.notice_id, item["pass_id"], 0, writer=rule_writer, evidence=EVIDENCE
        )
    )
    return store.get_case(case_id)


def test_recording_notices_play_in_order():
    s = _new_session()
    items = {x["id"]: x for x in _read("notices.json")["notices"]}
    first = _notice(s, items["closure"])
    assert first.decision is Decision.ACTION and len(first.draft_ids) == 2
    again = _notice(s, items["duplicate"], body=items["closure"]["body"])
    assert again is None or again.decision is Decision.SILENT
    fixed = _notice(s, items["correction"], corrects="n-closure")
    assert fixed is not None
    assert all(s.get_draft(d).status.value != "pending_approval" for d in first.draft_ids)
    assert _notice(s, items["rumor"]).decision is Decision.HOLD
    assert _notice(s, items["irrelevant"]).decision is Decision.SILENT


def test_options(monkeypatch):
    monkeypatch.setattr(demo_story, "skip_main", True)
    live = demo_story.build(DEMO)
    assert live.get_pass("minji-pilates") is None and len(live.list_passes()) == 13
    monkeypatch.setattr(demo_story, "skip_main", False)
    monkeypatch.setattr(demo_story, "main_goal", None)
    none = demo_story.build(DEMO)
    assert personal.get_pass_preference(none, "minji-pilates").get("goal") is None


def test_sessions_do_not_share_objects():
    a, b = _new_session(), _new_session()
    a.docs[("profile", "me")] = (9, {"x": 1})
    a.list_passes()[0].usage.used_sessions = 0
    assert b.docs.get(("profile", "me"), (0, {}))[1] != {"x": 1}
    assert b.list_passes()[0].usage.used_sessions == 8


def test_guest_login_does_not_duplicate_the_story():
    account, guest = _new_session(), _new_session()
    before = (len(account.records), len(account.cases), len(account.docs), len(account.passes))
    guest.merge_into(account)
    after = (len(account.records), len(account.cases), len(account.docs), len(account.passes))
    assert after == before


def test_new_session_uses_the_default_folder():
    assert Settings.model_fields["fixtures_dir"].default == DEMO
    reg = SessionRegistry(fixtures_dir=DEMO, ttl_s=3600, max_sessions=10)
    _, store = reg.create()
    assert len(store.list_passes()) == 14 and store.list_records()


def test_broken_story_still_opens_with_passes(tmp_path):
    for p in DEMO.glob("0*.json"):
        (tmp_path / p.name).write_bytes(p.read_bytes())
    (tmp_path / "story.json").write_text("{}", encoding="utf-8")
    s = InMemoryStore()
    demo_story.fill(s, tmp_path)
    assert len(s.list_passes()) == 9


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL 필요")
def test_postgres_gets_the_same_story(seeded):
    from app.approval.pg_store import PgStore, init_db, open_pool

    pool = open_pool(os.environ["TEST_DATABASE_URL"])
    sid = f"story-{uuid.uuid4().hex}"
    try:
        init_db(pool)
        with pool.connection() as conn:
            conn.execute("INSERT INTO sessions VALUES (%s, 0, 0, false)", (sid,))
        pg = _new_session(PgStore(pool, sid))
        assert pg.list_passes() == seeded.list_passes()
        assert pg.list_records() == seeded.list_records()
        assert pg.list_cases() == seeded.list_cases()
        assert pg.list_outbox() == seeded.list_outbox()
        for kind in {k for k, _ in seeded.docs}:
            # JSON으로 저장되므로 튜플은 배열로 돌아온다
            want = json.loads(json.dumps(seeded.list_docs(kind)))
            assert json.loads(json.dumps(pg.list_docs(kind))) == want
    finally:
        with pool.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id = %s", (sid,))
        pool.close()

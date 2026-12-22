"""승인 만료·재검증 우회 방지 (#93 리뷰 12/22).

- 만료된 요청서를 고치거나 빈칸을 채워도 24시간이 새로 시작되지 않는다. 재검증만 연장한다
- 확인된 목표가 바뀌면 그 목표로 만든 요청서는 무효. 알림 날짜·말투만 바뀌면 그대로 쓴다
- 무효 처리는 메모리·Postgres 모두 저장된다
- 동시에 수정·승인·목표 변경을 해도 옛 승인 토큰으로 발송되지 않는다
"""

import asyncio
import threading
from datetime import UTC, datetime, timedelta

import pytest

from app.approval import service
from app.approval.store import InMemoryStore
from app.graph import notice_graph
from app.main import app
from app.personal.service import set_pass_preference
from app.schemas import DraftStatus, Notice
from tests.test_flow import CLOSURE, client, drafts, notice, user  # noqa: F401  (fixture 재사용)

PREF = "/api/passes/pass-a/preference"
TRANSFER = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


@pytest.fixture(autouse=True)
def _real_approval_clock():
    service.set_approval_clock(None)
    yield
    service.set_approval_clock(None)


def _advance(created_at: str | datetime, hours: float) -> datetime:
    at = created_at if isinstance(created_at, datetime) else datetime.fromisoformat(created_at)
    later = at.astimezone(UTC) + timedelta(hours=hours)
    service.set_approval_clock(lambda: later)
    return later


def _backdate(s, draft, hours: float):
    """실제 시계로 만료를 만든다: 고친 버전의 created_at이 '지금'이 되는 상황을 그대로 본다."""
    with s.lock:
        d = s.get_draft(draft.draft_id)
        d.created_at -= timedelta(hours=hours)
        if getattr(d, "verified_at", None) is not None:
            d.verified_at -= timedelta(hours=hours)
        s.save_draft(d)
    return d


@pytest.fixture(params=["memory", "postgres"])
def store(request):
    """같은 규칙을 두 저장소에서 확인한다 (Postgres는 TEST_DATABASE_URL이 있을 때)."""
    if request.param == "memory":
        s = InMemoryStore()
    else:
        s = request.getfixturevalue("new_pg_store")("s-reverify-guards")
    with s.lock:
        s.save_pass(user("pass-a"))
    return s


def _run_notice(s, notice_id: str = "notice-guard", body: str = CLOSURE):
    with s.lock:
        case_id = s.accept_notice(
            Notice(
                notice_id=notice_id,
                business_id="biz-a-yeonnam",
                channel="manual",
                received_at=datetime.now(UTC),
                body=body,
                source_trust="official",
            ),
            "pass-a",
        )
    asyncio.run(notice_graph.run(s, case_id, notice_id, "pass-a", 0))
    return s.get_case(case_id)


def _business(s, case):
    return next(d for d in s.drafts_of(case) if d.route.value == "business")


def _code(fn, *args, **kw) -> service.DraftError:
    with pytest.raises(service.DraftError) as e:
        fn(*args, **kw)
    return e.value


# ---------- 만료 ----------


def test_edit_after_expiry_does_not_restart_the_24h(store):
    d = _backdate(store, _business(store, _run_notice(store)), 25)
    new = service.edit(store, d.draft_id, d.body + "\n확인 부탁드립니다.")
    assert _code(service.approve, store, new.draft_id, allow_incomplete=True).code == (
        "approval_expired"
    )
    assert store.list_outbox() == []
    # 재검증을 거치면 그때부터 새 24시간
    ok = service.reverify(store, new.draft_id, allow_incomplete=True)
    assert ok.body == new.body
    service.approve(store, ok.draft_id, allow_incomplete=True)
    assert [o.draft_id for o in store.list_outbox()] == [ok.draft_id]


def test_edit_before_expiry_keeps_the_original_deadline(store):
    d = _business(store, _run_notice(store))
    _advance(d.created_at, 23)
    new = service.edit(store, d.draft_id, d.body + "\n확인 부탁드립니다.")
    assert service.approval_expires_at(new) == service.approval_expires_at(d)
    _advance(d.created_at, 24.1)
    assert _code(service.approve, store, new.draft_id, allow_incomplete=True).code == (
        "approval_expired"
    )


def test_fill_info_after_expiry_needs_reverify(store):
    d = _business(store, _run_notice(store))
    with store.lock:
        d.missing_info = ["카드 승인번호"]
        store.save_draft(d)
    d = _backdate(store, d, 25)
    new = service.fill_info(store, d.draft_id, [("카드 승인번호", "12345678")])
    assert new.missing_info == []
    assert _code(service.approve, store, new.draft_id, allow_incomplete=True).code == (
        "approval_expired"
    )
    assert service.reverify(store, new.draft_id, allow_incomplete=True).provided_info


def test_reverified_edit_is_still_checked_as_an_edit(client):  # noqa: F811
    """재검증한 뒤에도 원래 본문과 대조하고, 두 번째 만료 뒤에도 다시 복구된다."""
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    edited = client.put(
        f"/api/drafts/{d['draft_id']}", json={"body": d["body"] + "\n확인 부탁드립니다."}
    ).json()
    later = _advance(d["created_at"], 25)
    first = client.post(f"/api/drafts/{edited['draft_id']}/reverify")
    assert first.status_code == 201, first.text
    assert first.json()["origin"] == "user_edit"
    _advance(later, 25)
    second = client.post(f"/api/drafts/{first.json()['draft_id']}/reverify")
    assert second.status_code == 201, second.text
    assert client.post(f"/api/drafts/{second.json()['draft_id']}/approve").status_code == 200


def test_reverify_accepts_amounts_the_writer_may_use(client):  # noqa: F811
    """요청서 작성 AI는 계약 금액·결제 금액도 쓸 수 있다. 서버 확정 값이라 막지 않는다."""
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    saved = app.state.store.drafts[d["draft_id"]]
    price = app.state.store.passes["pass-a"].contract.price
    saved.body += f"\n계약 금액은 {price:,}원입니다."
    later = _advance(d["created_at"], 25)
    ok = client.post(f"/api/drafts/{d['draft_id']}/reverify")
    assert ok.status_code == 201, ok.text
    # 어디에도 없는 금액은 계속 막는다
    app.state.store.drafts[ok.json()["draft_id"]].body += "\n위약금 123,456원도 청구합니다."
    _advance(later, 25)
    bad = client.post(f"/api/drafts/{ok.json()['draft_id']}/reverify")
    assert bad.status_code == 409 and bad.json()["error"] == "incomplete"
    assert any("123,456원" in x for x in bad.json()["info_issues"])


# ---------- 목표 변경 ----------


def test_goal_change_invalidates_pending_drafts_at_once(store):
    case = _run_notice(store)
    ids = list(case.draft_ids)
    set_pass_preference(store, "pass-a", {"goal": "continue_using"})
    assert {store.get_draft(i).status for i in ids} == {DraftStatus.INVALIDATED}
    err = _code(service.approve, store, ids[0], allow_incomplete=True)
    assert err.code == "stale" and any("목표" in x for x in err.extra["reverify_issues"])
    assert store.list_outbox() == []


def test_goal_change_saved_elsewhere_is_caught_at_approval_and_persisted(store):
    """선호 문서만 바뀌어도(다른 저장 경로) 승인·수정·재검증에서 잡고 무효를 저장한다."""
    case = _run_notice(store)
    first, second = case.draft_ids
    with store.lock:
        store.put_doc(
            "pass_pref",
            "pass-a",
            {"goal": "want_to_end", "confirmed_at": "2026-12-22T09:00:00+09:00"},
        )
    assert _code(service.approve, store, first, allow_incomplete=True).code == "stale"
    assert store.get_draft(first).status is DraftStatus.INVALIDATED  # 되돌려지지 않는다
    _advance(store.get_draft(second).created_at, 25)
    assert _code(service.reverify, store, second, allow_incomplete=True).code == "stale"
    assert store.get_draft(second).status is DraftStatus.INVALIDATED
    assert store.list_outbox() == []


def test_edit_cannot_carry_a_draft_over_a_goal_change(store):
    d = _business(store, _run_notice(store))
    with store.lock:
        store.put_doc(
            "pass_pref",
            "pass-a",
            {"goal": "want_to_end", "confirmed_at": "2026-12-22T09:00:00+09:00"},
        )
    assert _code(service.edit, store, d.draft_id, d.body + "\n추가").code == "stale"


@pytest.mark.parametrize(
    "change", [{"reminder": "d3"}, {"tone": "warm"}, {"goal": "continue_using"}]
)
def test_reminder_tone_or_same_goal_does_not_invalidate(store, change):
    set_pass_preference(store, "pass-a", {"goal": "continue_using"})
    d = _business(store, _run_notice(store))
    set_pass_preference(store, "pass-a", change)
    assert store.get_draft(d.draft_id).status is DraftStatus.PENDING_APPROVAL
    _advance(d.created_at, 25)
    new = service.reverify(store, d.draft_id, allow_incomplete=True)
    service.approve(store, new.draft_id, allow_incomplete=True)
    assert len(store.list_outbox()) == 1


def test_goal_change_during_processing_is_not_hidden(store, monkeypatch):
    """판단은 옛 목표로 했는데 저장할 때 새 목표로 검증한 것처럼 적으면 안 된다."""
    set_pass_preference(store, "pass-a", {"goal": "want_to_end"})
    real = notice_graph.write

    async def slow_write(writer, inp):
        out = await real(writer, inp)
        set_pass_preference(store, "pass-a", {"goal": "continue_using"})
        return out

    monkeypatch.setattr(notice_graph, "write", slow_write)
    case = _run_notice(store, body=TRANSFER)
    assert case.draft_ids
    err = _code(service.approve, store, case.draft_ids[0], allow_incomplete=True)
    assert err.code == "stale"


def test_same_notice_can_be_judged_again_after_goal_change(store):
    """무효만 되고 새 요청서를 만들 길이 없으면 안 된다: 같은 공지를 다시 받아 준비한다."""
    old = _run_notice(store)
    assert _run_notice(store, "notice-dup").reasons == ["duplicate_notice"]
    set_pass_preference(store, "pass-a", {"goal": "want_to_end"})
    new = _run_notice(store, "notice-again")
    assert new.decision.value == "ACTION" and new.draft_ids
    d = _business(store, new)
    service.approve(store, d.draft_id, allow_incomplete=True)
    assert [o.draft_id for o in store.list_outbox()] == [d.draft_id]
    assert _code(service.approve, store, old.draft_ids[0], allow_incomplete=True).code == "stale"
    # 새로 만든 뒤에는 다시 중복이다
    assert _run_notice(store, "notice-dup2").reasons == ["duplicate_notice"]


def test_same_notice_stays_duplicate_when_something_was_sent(store):
    """한 건이라도 보냈으면 같은 공지로 다시 만들지 않는다 (두 번 보내기 방지)."""
    case = _run_notice(store)
    service.approve(store, case.draft_ids[0], allow_incomplete=True)
    set_pass_preference(store, "pass-a", {"goal": "want_to_end"})
    assert store.get_draft(case.draft_ids[0]).status is DraftStatus.MOCK_SENT
    assert _run_notice(store, "notice-again").reasons == ["duplicate_notice"]


# ---------- 동시 요청 · 옛 토큰 ----------


def _race(*jobs) -> list:
    """jobs를 동시에 시작해 결과(값 또는 DraftError)를 순서대로 돌려준다."""
    gate, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def go(i, job):
        gate.wait()
        try:
            out[i] = job()
        except service.DraftError as e:
            out[i] = e

    threads = [threading.Thread(target=go, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not any(t.is_alive() for t in threads)
    return out


@pytest.fixture(params=["memory", "postgres"])
def two_workers(request):
    """같은 세션을 보는 두 워커. 메모리는 한 저장소, Postgres는 객체를 따로 만든다."""
    if request.param == "memory":
        s = InMemoryStore()
        pair = (s, s)
    else:
        make = request.getfixturevalue("new_pg_store")
        pair = (make("s-reverify-race"), make("s-reverify-race"))
    with pair[0].lock:
        pair[0].save_pass(user("pass-a"))
    return pair


@pytest.mark.parametrize("round_no", range(5))
def test_edit_and_approve_race_sends_at_most_the_old_or_new_once(two_workers, round_no):
    a, b = two_workers
    d = _business(a, _run_notice(a))
    edited, approved = _race(
        lambda: service.edit(a, d.draft_id, d.body + "\n추가"),
        lambda: service.approve(b, d.draft_id, allow_incomplete=True),
    )
    if isinstance(approved, service.DraftError):  # 수정이 먼저: 옛 토큰은 못 쓴다
        assert approved.code == "stale" and a.list_outbox() == []
        assert approved.extra["new_draft_id"] == edited.draft_id
    else:  # 승인이 먼저: 고칠 수 없다
        assert isinstance(edited, service.DraftError) and edited.code == "not_editable"
        assert [o.draft_id for o in a.list_outbox()] == [d.draft_id]


@pytest.mark.parametrize("round_no", range(5))
def test_goal_change_and_approve_race(two_workers, round_no):
    a, b = two_workers
    d = _business(a, _run_notice(a))
    _, approved = _race(
        lambda: set_pass_preference(a, "pass-a", {"goal": "want_to_end"}),
        lambda: service.approve(b, d.draft_id, allow_incomplete=True),
    )
    status = b.get_draft(d.draft_id).status
    if isinstance(approved, service.DraftError):
        assert approved.code == "stale" and status is DraftStatus.INVALIDATED
        assert a.list_outbox() == []
    else:
        assert status is DraftStatus.MOCK_SENT and len(a.list_outbox()) == 1


def test_double_reverify_makes_one_new_version(two_workers):
    a, b = two_workers
    d = _business(a, _run_notice(a))
    _advance(d.created_at, 25)
    results = _race(
        lambda: service.reverify(a, d.draft_id, allow_incomplete=True),
        lambda: service.reverify(b, d.draft_id, allow_incomplete=True),
    )
    made = [r for r in results if not isinstance(r, service.DraftError)]
    lost = [r for r in results if isinstance(r, service.DraftError)]
    assert len(made) == 1 and [e.code for e in lost] == ["stale"]
    assert lost[0].extra["new_draft_id"] == made[0].draft_id


def test_every_old_token_in_the_chain_is_dead(store):
    d = _business(store, _run_notice(store))
    edited = service.edit(store, d.draft_id, d.body + "\n추가")
    _advance(d.created_at, 25)
    fresh = service.reverify(store, edited.draft_id, allow_incomplete=True)
    for old in (d.draft_id, edited.draft_id):
        for fn in (service.approve, service.reverify):
            assert _code(fn, store, old, allow_incomplete=True).code == "stale"
    assert store.list_outbox() == []
    service.approve(store, fresh.draft_id, allow_incomplete=True)
    assert len(store.list_outbox()) == 1


# ---------- 보낸 뒤 다시 요청서 준비 ----------


def test_re_request_draft_can_be_approved_but_edits_are_still_checked(client):  # noqa: F811
    """서버가 넣은 오늘 날짜 때문에 막히면 안 된다. 사용자가 고친 금액은 계속 막는다."""
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    ds = drafts(client, case["case_id"])
    assert client.post(f"/api/drafts/{ds['business']['draft_id']}/approve").status_code == 200
    # 보낸 뒤 목표를 정했어도, 사용자가 다시 준비한 초안은 지금 목표 기준이다
    client.put(PREF, json={"goal": "want_to_end"})
    new = client.post(f"/api/cases/{case['case_id']}/re-request").json()
    changed = new["body"] + "\n추가로 999,999원도 주세요."
    bad = client.put(f"/api/drafts/{new['draft_id']}", json={"body": changed}).json()
    r = client.post(f"/api/drafts/{bad['draft_id']}/approve")
    assert r.status_code == 409 and any("999,999원" in x for x in r.json()["info_issues"])
    good = client.put(f"/api/drafts/{bad['draft_id']}", json={"body": new["body"]}).json()
    assert client.post(f"/api/drafts/{good['draft_id']}/approve").status_code == 200
    assert len(client.get("/api/outbox").json()) == 2


def test_untouched_re_request_draft_can_be_approved(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["business"]
    client.post(f"/api/drafts/{d['draft_id']}/approve")
    new = client.post(f"/api/cases/{case['case_id']}/re-request").json()
    r = client.post(f"/api/drafts/{new['draft_id']}/approve")
    assert r.status_code == 200, r.text

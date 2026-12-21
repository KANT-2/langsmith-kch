"""거절한 추천 7일 쿨다운 (S.memory) — 거절 → declined_until, 7일 안 SILENT, 지나면 허용."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.approval.store import InMemoryStore
from app.main import app
from app.passes.cooldown import active_decline, list_declines, record_decline
from app.schemas import CooldownCondition, DeclineSource, NoticeType, Route
from app.schemas.cooldown import condition_from_notice_type, declined_until
from tests.test_flow import drafts, notice, user

KST = ZoneInfo("Asia/Seoul")
REJECTED_AT = datetime(2026, 12, 15, 9, 0, tzinfo=KST)
UNTIL = datetime(2026, 12, 22, 9, 0, tzinfo=KST)
OTHER_BODY = "안녕하세요 A필라테스 연남점입니다. 부득이하게 12월 20일부로 운영을 종료합니다."
LATER_BODY = "안녕하세요 A필라테스 연남점입니다. 12월 28일부로 운영을 종료하게 되었습니다."


# ── 순수 규칙 ─────────────────────────────────────────────────────


def test_declined_until_is_seven_days_later():
    assert declined_until(REJECTED_AT) == UNTIL
    assert UNTIL - REJECTED_AT == timedelta(days=7)


def test_condition_from_notice_type():
    assert condition_from_notice_type(NoticeType.CLOSURE) is CooldownCondition.CLOSURE
    assert condition_from_notice_type(NoticeType.TRANSFER) is CooldownCondition.TRANSFER
    assert condition_from_notice_type(NoticeType.SUSPENSION) is CooldownCondition.SUSPENSION
    assert condition_from_notice_type(NoticeType.OTHER) is None
    assert condition_from_notice_type(None) is None


def _store() -> InMemoryStore:
    s = InMemoryStore()
    s.save_pass(user("pass-a"))
    s.save_pass(user("pass-b"))
    return s


def test_active_decline_boundary_and_scope():
    s = _store()
    d = record_decline(s, "pass-a", CooldownCondition.CLOSURE, at=REJECTED_AT, route=Route.BUSINESS)
    assert d.declined_until == UNTIL and d.source is DeclineSource.USER
    before = UNTIL - timedelta(seconds=1)
    assert active_decline(s, "pass-a", CooldownCondition.CLOSURE, before) is not None
    assert active_decline(s, "pass-a", CooldownCondition.CLOSURE, UNTIL) is None  # 7일 지나면 허용
    assert active_decline(s, "pass-a", CooldownCondition.TRANSFER, before) is None  # 다른 조건
    assert active_decline(s, "pass-b", CooldownCondition.CLOSURE, before) is None  # 다른 이용권


def test_any_condition_blocks_every_condition_and_later_decline_extends_until():
    s = _store()
    record_decline(s, "pass-a", CooldownCondition.ANY, at=REJECTED_AT)
    assert active_decline(s, "pass-a", CooldownCondition.TRANSFER, REJECTED_AT) is not None
    # 더 이른 시각의 거절은 기존(더 늦게까지 막는) 기록을 줄이지 않는다
    kept = record_decline(s, "pass-a", CooldownCondition.ANY, at=REJECTED_AT - timedelta(days=3))
    assert kept.declined_until == UNTIL
    # 늦은 거절은 연장한다
    later = record_decline(s, "pass-a", CooldownCondition.ANY, at=REJECTED_AT + timedelta(days=2))
    assert later.declined_until == UNTIL + timedelta(days=2)
    assert len(list_declines(s, "pass-a")) == 1


def test_decline_doc_is_per_condition():
    s = _store()
    record_decline(s, "pass-a", CooldownCondition.CLOSURE, at=REJECTED_AT)
    record_decline(s, "pass-a", CooldownCondition.TRANSFER, at=REJECTED_AT)
    assert {d.condition for d in list_declines(s, "pass-a")} == {
        CooldownCondition.CLOSURE,
        CooldownCondition.TRANSFER,
    }


# ── API: 요청서 거절 → 쿨다운 ────────────────────────────────────


def _reject(client, draft_id: str, at: str):
    r = client.post(f"/api/drafts/{draft_id}/reject", json={"at": at})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def set_day():
    """판단 기준 날짜(app.state.status_as_of)를 시험용으로 고정하고 끝나면 되돌린다."""

    def setter(day: date) -> None:
        app.state.status_as_of = day

    yield setter
    app.state.status_as_of = None


def _notice_on(client, set_day, day: date, body: str) -> dict:
    set_day(day)
    return notice(client, body=body)["case"]


def test_reject_draft_records_declined_until_seven_days(client):
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["business"]
    out = _reject(client, d["draft_id"], "2026-12-15T09:00:00+09:00")
    assert out["status"] == "rejected"

    decls = client.get("/api/passes/pass-a/declines").json()
    assert len(decls) == 1
    decl = decls[0]
    assert decl["condition"] == "closure" and decl["route"] == "business"
    assert decl["source"] == "draft_reject"
    assert decl["declined_at"] == "2026-12-15T09:00:00+09:00"
    assert decl["declined_until"] == "2026-12-22T09:00:00+09:00"
    # 다른 이용권에는 기록되지 않는다
    assert client.get("/api/passes/pass-b/declines").json() == []
    assert client.get("/api/passes/nope/declines").status_code == 404


def test_reject_without_body_uses_now_and_sets_seven_days(client):
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["business"]
    r = client.post(f"/api/drafts/{d['draft_id']}/reject")
    assert r.status_code == 200
    [decl] = client.get("/api/passes/pass-a/declines").json()
    at = datetime.fromisoformat(decl["declined_at"])
    until = datetime.fromisoformat(decl["declined_until"])
    assert until - at == timedelta(days=7)


def test_same_condition_within_seven_days_is_silent_then_allowed_after(client, set_day):
    first = notice(client)["case"]
    for d in drafts(client, first["case_id"]).values():
        _reject(client, d["draft_id"], "2026-12-15T09:00:00+09:00")
    # 거절한 사건은 알림함에서 빠진다
    codes = [i["code"] for i in client.get("/api/notifications").json()["items"]]
    assert "N20" not in codes

    # 7일 이내(12/21): 같은 이용권·같은 조건(운영 종료) 공지 → SILENT, 요청서·알림 없음
    blocked = _notice_on(client, set_day, date(2026, 12, 21), OTHER_BODY)
    assert (blocked["decision"], blocked["reasons"]) == ("SILENT", ["recommend_declined"])
    assert blocked["draft_ids"] == [] and blocked["checklist"] == []
    assert core_labels(client) == []
    items = client.get("/api/notifications").json()["items"]
    assert [i for i in items if i["target"].get("case_id") == blocked["case_id"]] == []

    # 7일이 지난 뒤(12/22): 다시 허용 → ACTION + 요청서
    allowed = _notice_on(client, set_day, date(2026, 12, 22), LATER_BODY)
    assert allowed["decision"] == "ACTION"
    assert set(drafts(client, allowed["case_id"])) == {"card_company", "business"}


def core_labels(client) -> list[str]:
    """알림함에서 일반 확인(HOLD)·위험(N20)만 본다 (차용 알림 제외)."""
    items = client.get("/api/notifications").json()["items"]
    return [i["code"] for i in items if i["code"] in ("N20", "HOLD")]


def test_new_risk_with_other_condition_is_not_blocked(client, set_day):
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["business"]
    _reject(client, d["draft_id"], "2026-12-15T09:00:00+09:00")
    # 조건이 다르면(승계 공지) 쿨다운이 막지 않는다 — 판단 기준 날짜를 7일 안으로 두고 확인
    # closure 조건 기록만 있으므로 transfer 조건은 active_decline이 None 이어야 한다
    assert (
        active_decline(app.state.store, "pass-a", CooldownCondition.TRANSFER, REJECTED_AT) is None
    )
    body = "안녕하세요 A필라테스 연남점입니다. 다른 업체로 회원권이 승계될 예정입니다."
    set_day(date(2026, 12, 16))
    transfer = notice(client, body=body)["case"]
    assert transfer["reasons"] != ["recommend_declined"]


def test_direct_recommendation_decline_blocks_closure_notice(client, set_day):
    r = client.post(
        "/api/passes/pass-a/declines",
        json={"condition": "closure", "at": "2026-12-15T09:00:00+09:00"},
    )
    assert r.status_code == 200, r.text
    decl = r.json()
    assert decl["source"] == "user" and decl["declined_until"] == "2026-12-22T09:00:00+09:00"
    assert (
        client.post("/api/passes/nope/declines", json={"condition": "closure"}).status_code == 404
    )

    blocked = _notice_on(client, set_day, date(2026, 12, 16), OTHER_BODY)
    assert (blocked["decision"], blocked["reasons"]) == ("SILENT", ["recommend_declined"])
    allowed = _notice_on(client, set_day, date(2026, 12, 22), LATER_BODY)
    assert allowed["decision"] == "ACTION"


def test_any_condition_decline_blocks_any_notice_and_bad_body_422(client, set_day):
    r = client.post(
        "/api/passes/pass-a/declines", json={"condition": "*", "at": "2026-12-15T09:00:00+09:00"}
    )
    assert r.status_code == 200
    blocked = _notice_on(client, set_day, date(2026, 12, 16), OTHER_BODY)
    assert (blocked["decision"], blocked["reasons"]) == ("SILENT", ["recommend_declined"])
    assert "12/22" in blocked["summary"]
    bad = client.post("/api/passes/pass-a/declines", json={"condition": "rumor"})
    assert bad.status_code == 422


def test_other_pass_is_not_blocked_by_first_pass_decline(client, set_day):
    r = client.post(
        "/api/passes/pass-a/declines",
        json={"condition": "closure", "at": "2026-12-15T09:00:00+09:00"},
    )
    assert r.status_code == 200
    set_day(date(2026, 12, 16))
    b = notice(client, pass_id="pass-b", body=OTHER_BODY)["case"]
    assert b["decision"] == "ACTION" and b["draft_ids"]


@pytest.mark.parametrize(
    "bad", [{"condition": "closure", "typo": 1}, {"condition": "closure", "at": "2026-12-15"}]
)
def test_decline_body_validation(client, bad):
    r = client.post("/api/passes/pass-a/declines", json=bad)
    assert r.status_code == 422

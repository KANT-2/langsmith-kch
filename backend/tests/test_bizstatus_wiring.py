"""사업자 상태 조회 ↔ 공지 그래프 · /api/bizstatus/scan 연결."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Event

import pytest

from app.bizstatus import FakeStatusProvider, judge_with_bizstatus
from app.bizstatus.judge import CombinedVerdict
from app.bizstatus.lookup import BizStatus, StatusLookup
from app.graph.classify import ClassifiedBy
from app.main import app
from app.schemas import Decision, NoticeClassification, NoticeType, ReasonCode
from tests.test_flow import drafts, notice

ACTIVE = "000-00-00001"
CLOSED = "000-00-00002"
SUSPENDED = "000-00-00003"
FAILING = "000-00-00009"

BODY = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."


def _classifier(end_on: date | None):
    """규칙 분류기 대신 종료일(effective_on)이 있는 분류를 돌려준다."""

    async def classify(text: str):
        cls = NoticeClassification(
            notice_type=NoticeType.CLOSURE,
            effective_on=end_on,
            is_official=True,
            evidence_quote=text[:80],
        )
        return cls, ClassifiedBy.RULES

    return classify


@pytest.fixture
def status(monkeypatch):
    """상태 조회기·기준일·분류기를 테스트마다 바꾸고 끝나면 되돌린다."""

    def setup(*, provider=None, today: date | None = None, end_on: date | None = None):
        monkeypatch.setattr(
            app.state, "status_provider", provider or FakeStatusProvider(), raising=False
        )
        monkeypatch.setattr(app.state, "status_as_of", today, raising=False)
        monkeypatch.setattr(app.state, "classifier", _classifier(end_on), raising=False)

    return setup


def _set_biz_no(store, pass_id: str, no: str) -> None:
    store.get_pass(pass_id).business.biz_reg_no = no


# ── 판정 합치기 규칙 (LLM 없음) ─────────────────────────────────────


def _lookup(status: BizStatus | None, *, ok=True, closed_on=None) -> StatusLookup:
    return StatusLookup(
        biz_reg_no="0000000001",
        ok=ok,
        status=status if ok else None,
        closed_on=closed_on,
        source="fake",
        error=None if ok else "조회 실패",
    )


def test_combined_keeps_notice_action_when_business_still_active_before_end():
    c = judge_with_bizstatus(
        Decision.ACTION, date(2026, 12, 15), _lookup(BizStatus.ACTIVE), date(2026, 12, 14)
    )
    assert isinstance(c, CombinedVerdict)
    assert c.decision is Decision.ACTION and c.overridden is False


def test_combined_holds_when_end_date_passed_and_still_active():
    c = judge_with_bizstatus(
        Decision.ACTION, date(2026, 12, 15), _lookup(BizStatus.ACTIVE), date(2026, 12, 18)
    )
    assert c.decision is Decision.HOLD
    assert c.reason is ReasonCode.STATUS_CONFLICT and c.overridden


def test_combined_does_not_silence_notice_for_active_business_without_end_date():
    c = judge_with_bizstatus(Decision.ACTION, None, _lookup(BizStatus.ACTIVE), date(2026, 12, 18))
    assert c.decision is Decision.ACTION and c.overridden is False


def test_combined_keeps_notice_action_when_status_also_says_closed():
    c = judge_with_bizstatus(
        Decision.ACTION,
        date(2026, 12, 15),
        _lookup(BizStatus.CLOSED, closed_on=date(2026, 12, 10)),
        date(2026, 12, 18),
    )
    assert c.decision is Decision.ACTION and c.overridden is False


def test_combined_raises_hold_to_action_for_silent_closure():
    c = judge_with_bizstatus(
        Decision.HOLD,
        None,
        _lookup(BizStatus.CLOSED, closed_on=date(2026, 12, 10)),
        date(2026, 12, 18),
    )
    assert c.decision is Decision.ACTION
    assert c.reason is ReasonCode.STATUS_CLOSED_NO_NOTICE and c.overridden


def test_combined_lookup_failure_holds():
    c = judge_with_bizstatus(
        Decision.ACTION, date(2026, 12, 15), _lookup(None, ok=False), date(2026, 12, 18)
    )
    assert c.decision is Decision.HOLD and c.reason is ReasonCode.EXECUTION_FAILED


# ── 공지 그래프 연결 ───────────────────────────────────────────────


def test_graph_holds_on_status_conflict_after_end_date(client, status):
    _set_biz_no(app.state.store, "pass-a", ACTIVE)
    status(today=date(2026, 12, 18), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["status_conflict"])
    assert case["draft_ids"] == [] and case["checklist"]
    assert draft_items(client, case["case_id"]) == []


def test_graph_keeps_action_when_active_before_end_date(client, status):
    _set_biz_no(app.state.store, "pass-a", ACTIVE)
    status(today=date(2026, 12, 14), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2


def test_graph_keeps_action_when_status_closed_agrees(client, status):
    _set_biz_no(app.state.store, "pass-a", CLOSED)
    status(today=date(2026, 12, 18), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert case["decision"] == "ACTION"
    assert "closure_with_remaining" in case["reasons"]
    assert len(case["draft_ids"]) == 2


def test_graph_holds_when_status_suspended_on_closure_notice(client, status):
    _set_biz_no(app.state.store, "pass-a", SUSPENDED)
    status(today=date(2026, 12, 18), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["status_conflict"])


def test_graph_holds_when_lookup_fails(client, status):
    _set_biz_no(app.state.store, "pass-a", FAILING)
    status(today=date(2026, 12, 18), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["execution_failed"])


def test_graph_without_biz_reg_no_skips_lookup(client, status):
    status(today=date(2026, 12, 18), end_on=date(2026, 12, 15))
    case = notice(client, body=BODY)["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2


def test_graph_without_end_date_keeps_action_even_if_active(client, status):
    """종료일을 못 읽은 규칙 분류에서도 '정상 영업'만으로 종료 공지를 SILENT로 낮추지 않는다."""
    _set_biz_no(app.state.store, "pass-a", ACTIVE)
    status(today=date(2026, 12, 18), end_on=None)
    case = notice(client, body=BODY)["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2


def draft_items(client, case_id: str) -> list[dict]:
    return list(drafts(client, case_id).values())


# ── /api/bizstatus/scan ────────────────────────────────────────────


def _scan(client, **body) -> dict:
    r = client.post("/api/bizstatus/scan", json={"as_of": "2026-12-18", **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_scan_creates_action_case_for_silent_closure(client, status):
    status()
    _set_biz_no(app.state.store, "pass-a", CLOSED)
    _set_biz_no(app.state.store, "pass-b", ACTIVE)
    out = _scan(client)
    assert (out["as_of"], out["checked"], out["created"]) == ("2026-12-18", 2, 1)
    by_pass = {r["pass_id"]: r for r in out["results"]}
    a, b = by_pass["pass-a"], by_pass["pass-b"]
    assert (a["decision"], a["reason"], a["created"]) == (
        "ACTION",
        "status_closed_no_notice",
        True,
    )
    assert a["case_id"]
    assert (b["decision"], b["reason"], b["case_id"], b["created"]) == (
        "SILENT",
        "no_impact",
        None,
        False,
    )
    case = client.get(f"/api/cases/{a['case_id']}").json()
    assert case["decision"] == "ACTION" and case["reasons"] == ["status_closed_no_notice"]
    assert "먼저 알려" in case["summary"]
    n = app.state.store.get_notice(case["notice_id"])
    assert n.channel == "status_lookup"
    inbox = client.get("/api/notifications").json()["items"]
    assert [(i["code"], i["kind"]) for i in inbox] == [("N20", "action")]
    assert inbox[0]["target"]["case_id"] == a["case_id"]


def test_scan_does_not_duplicate_same_status(client, status):
    status()
    _set_biz_no(app.state.store, "pass-a", CLOSED)
    first = _scan(client)
    second = _scan(client)
    assert first["created"] == 1 and second["created"] == 0
    assert first["results"][0]["case_id"] == second["results"][0]["case_id"]
    assert len(client.get("/api/cases?pass_id=pass-a").json()) == 1


def test_scan_suspension_creates_hold_with_checklist(client, status):
    status()
    _set_biz_no(app.state.store, "pass-a", SUSPENDED)
    out = _scan(client)
    item = out["results"][0]
    assert (item["decision"], item["reason"]) == ("HOLD", "impact_unknown")
    case = client.get(f"/api/cases/{item['case_id']}").json()
    assert case["decision"] == "HOLD" and case["checklist"]
    inbox = client.get("/api/notifications").json()["items"]
    assert [(i["code"], i["kind"]) for i in inbox] == [("HOLD", "confirm")]


def test_scan_lookup_failure_holds(client, status):
    status()
    _set_biz_no(app.state.store, "pass-a", FAILING)
    item = _scan(client)["results"][0]
    assert (item["decision"], item["reason"]) == ("HOLD", "execution_failed")


def test_scan_unknown_pass_404_and_pass_filter(client, status):
    status()
    _set_biz_no(app.state.store, "pass-a", CLOSED)
    _set_biz_no(app.state.store, "pass-b", ACTIVE)
    r = client.post("/api/bizstatus/scan", json={"pass_id": "nope"})
    assert r.status_code == 404
    out = _scan(client, pass_id="pass-b")
    assert (out["checked"], out["created"]) == (1, 0)
    assert out["results"][0]["pass_id"] == "pass-b"


def test_scan_skips_passes_without_biz_reg_no(client, status):
    status()
    out = _scan(client)
    assert out["checked"] == 0 and out["results"] == []


def test_scan_discards_lookup_after_business_changes(client, status):
    store = app.state.store
    _set_biz_no(store, "pass-a", CLOSED)

    class ChangingProvider:
        def lookup(self, no):
            _set_biz_no(store, "pass-a", ACTIVE)
            return FakeStatusProvider().lookup(no)

    status(provider=ChangingProvider())
    out = _scan(client, pass_id="pass-a")
    assert out["created"] == 0
    assert out["results"][0]["decision"] == "SILENT"
    assert client.get("/api/notifications").json()["items"] == []


def test_scan_older_result_cannot_override_newer_result(client, status):
    from app.bizstatus.scan import scan_business_status

    store = app.state.store
    _set_biz_no(store, "pass-a", CLOSED)
    started, release = Event(), Event()

    class SlowProvider:
        def lookup(self, no):
            started.set()
            assert release.wait(5)
            return _lookup(BizStatus.CLOSED)

    class NewProvider:
        def lookup(self, no):
            return _lookup(BizStatus.ACTIVE)

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(scan_business_status, store, SlowProvider(), pass_id="pass-a")
        try:
            assert started.wait(5)
            latest = scan_business_status(store, NewProvider(), pass_id="pass-a")
            assert latest["created"] == 0
        finally:
            release.set()
        assert old.result(timeout=5)["created"] == 0
    assert client.get("/api/notifications").json()["items"] == []

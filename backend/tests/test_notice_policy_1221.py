"""12/21 PM 판단 정책 3건의 반례 시험 (오래된 공지 · 이용 기한 단축 · 공유 문자).

기존 평가 93건·필수 안전성 38건의 기대값은 건드리지 않고, 정책이 새로 막거나 새로 잡는
경우만 여기서 확인한다. 모든 데이터는 가상이다.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.graph.classify import expiry_shortened, explicit_dates, shortened_until
from app.main import app
from tests.test_flow import CLOSURE, drafts, notice, user

# 날짜는 시험을 돌리는 날 기준으로 만든다 (연도를 넘겨도 같은 뜻이 되게)
TODAY = date.today()
SOON = TODAY + timedelta(days=10)
LATER = TODAY + timedelta(days=30)
PAST = TODAY - timedelta(days=20)
EXPIRY = (
    "A필라테스 연남점입니다. 내부 사정으로 이용권 유효기간이 "
    f"{SOON.month}월 {SOON.day}일로 단축됩니다."
)


@pytest.fixture
def client():
    store = InMemoryStore()
    for p in (
        user("pass-a"),
        user("pass-b"),
        user("pass-late", contract__signed_on="2099-01-01"),
        user("pass-exp", contract__expires_on=LATER.isoformat()),
        user("pass-x", contract__total_sessions=None),
    ):
        store.passes[p.pass_id] = p
    app.dependency_overrides[get_store] = lambda: store
    app.state.store, app.state.step_delay = store, 0
    app.state.allow_incomplete = True
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_store, None)
        app.state.status_as_of = None


def approve(c: TestClient, draft_id: str) -> int:
    return c.post(f"/api/drafts/{draft_id}/approve").status_code


# ── 정책 1: 오래된 공지 ──────────────────────────────────────────────


def test_notice_dated_before_contract_holds_without_drafts(client):
    body = "A필라테스 연남점입니다. 2024년 3월 1일부로 운영을 종료합니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert "agreement_unconfirmed" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}


def test_old_notice_does_not_invalidate_pending_drafts(client):
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    body = "A필라테스 연남점입니다. 2024년 3월 1일부로 운영을 종료합니다."
    stale = notice(client, body=body)["case"]
    assert stale["decision"] == "HOLD"
    assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "pending_approval"
    assert approve(client, old["draft_id"]) == 200


def test_notice_received_before_contract_signed_holds(client):
    case = notice(client, pass_id="pass-late")["case"]
    assert case["decision"] == "HOLD"
    assert "agreement_unconfirmed" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}


def test_notice_older_than_validity_window_holds_impact_unknown(client):
    # 판단 기준 날짜를 1년 뒤로 두면, 오늘 받은 공지는 180일을 넘긴 오래된 공지가 된다
    app.state.status_as_of = date(date.today().year + 1, 12, 31)
    case = notice(client)["case"]
    assert case["decision"] == "HOLD"
    assert "impact_unknown" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}


def test_recent_notice_still_reaches_action(client):
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"


# ── 정책 2: 공식 유효기간 단축 ───────────────────────────────────────


def test_expiry_shortening_with_remaining_sessions_is_action(client):
    case = notice(client, body=EXPIRY)["case"]
    assert case["decision"] == "ACTION", (case["reasons"], case["summary"])
    assert "expiry_shortened" in case["reasons"]
    got = drafts(client, case["case_id"])
    assert set(got) == {"business"}
    assert "기한" in got["business"]["title"]
    # 화면·요청서 날짜는 '12월 31일' 꼴이고, 공지에 없는 연도를 덧붙이지 않는다
    words = f"{SOON.month}월 {SOON.day}일까지"
    assert words in case["summary"]
    assert SOON.isoformat() not in case["summary"]


def test_already_passed_month_day_is_not_moved_to_next_year(client):
    # QA-P1-16: 12월 21일에 받은 '12월 1일로 단축'을 다음 해 12월 1일로 읽지 않는다
    body = f"A필라테스 연남점입니다. 이용권 유효기간이 {PAST.month}월 {PAST.day}일로 단축됩니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert "impact_unknown" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}
    assert str(PAST.year + 1) not in case["summary"]


def test_expiry_shortening_without_date_holds(client):
    body = (
        "A필라테스 연남점입니다. 이용권 유효기간이 단축될 예정입니다. "
        "자세한 날짜는 추후 안내드립니다."
    )
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert "impact_unknown" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}


def test_expiry_shortening_without_known_sessions_holds(client):
    case = notice(client, body=EXPIRY, pass_id="pass-x")["case"]
    assert case["decision"] == "HOLD"
    assert drafts(client, case["case_id"]) == {}


def test_expiry_not_earlier_than_current_is_silent(client):
    body = (
        "A필라테스 연남점입니다. 이용권 유효기간이 "
        f"{LATER.year}년 {LATER.month}월 {LATER.day}일로 단축됩니다."
    )
    case = notice(client, body=body, pass_id="pass-exp")["case"]
    assert case["decision"] == "SILENT"
    assert "no_impact" in case["reasons"]


@pytest.mark.parametrize(
    "body",
    [
        "이용권 유효기간 단축은 없습니다. 기존대로 이용하시면 됩니다.",
        "이용 기간이 줄어들지 않습니다.",
        "12월 31일까지 이벤트를 진행합니다.",
    ],
)
def test_expiry_negation_or_unrelated_is_not_shortening(body):
    assert not expiry_shortened(body)


def test_shortened_until_reads_full_and_month_day_dates():
    received = date(2026, 12, 21)
    assert shortened_until("유효기간이 2027년 1월 10일로 단축됩니다", received) == date(2027, 1, 10)
    assert shortened_until("이용 기한이 12월 31일로 앞당겨집니다", received) == date(2026, 12, 31)
    assert shortened_until("이용 기한이 1월 5일로 앞당겨집니다", received) == date(2027, 1, 5)
    assert shortened_until("유효기간이 단축됩니다", received) is None
    # 이미 지난 월·일은 다음 해로 넘기지 않는다 (판정은 그래프가 HOLD로)
    assert shortened_until("유효기간이 12월 1일로 단축됩니다", received) == date(2026, 12, 1)


@pytest.mark.parametrize(
    ("body", "want"),
    [
        ("25.12.01부로 운영을 종료합니다", date(2025, 12, 1)),
        ("25-12-01부로 운영을 종료합니다", date(2025, 12, 1)),
        ("25년 12월 1일부로 운영을 종료합니다", date(2025, 12, 1)),
        ("2025.12.01부로 운영을 종료합니다", date(2025, 12, 1)),
    ],
)
def test_explicit_dates_reads_two_and_four_digit_years(body, want):
    assert explicit_dates(body) == [want]


@pytest.mark.parametrize(
    "body", ["남은 금액 1,920,000원", "버전 1.5.0 안내", "12월 15일부로 운영을 종료합니다"]
)
def test_explicit_dates_ignores_amounts_versions_and_month_day(body):
    assert explicit_dates(body) == []


def test_two_digit_year_notice_before_contract_holds(client):
    # QA-P2-20
    body = "A필라테스 연남점은 25.12.01부로 운영을 종료합니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert "agreement_unconfirmed" in case["reasons"]
    assert drafts(client, case["case_id"]) == {}


# ── 정책 3: 공유 문자 ───────────────────────────────────────────────


def test_sms_with_different_content_does_not_replace_official_case(client):
    first = notice(client)
    old = drafts(client, first["case_id"])
    body = "A필라테스 연남점 회원님들, 폐업이 12월 31일로 미뤄졌대요."
    sms = notice(client, body=body, source_trust="sms")["case"]
    assert sms["decision"] == "HOLD"
    assert "evidence_conflict" in sms["reasons"]
    assert drafts(client, sms["case_id"]) == {}
    for d in old.values():
        assert approve(client, d["draft_id"]) == 200


def test_sms_correction_of_official_notice_holds_without_invalidation(client):
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    fix = notice(
        client,
        body="연남점은 폐업하지 않는다고 합니다.",
        source_trust="sms",
        corrects_notice_id=first["notice_id"],
    )["case"]
    assert fix["decision"] == "HOLD"
    assert {"evidence_conflict", "correction_received"} <= set(fix["reasons"])
    assert approve(client, old["draft_id"]) == 200


def test_official_correction_still_invalidates_pending_drafts(client):
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    fix = notice(
        client,
        body="연남점은 폐업하지 않습니다. 정상 운영합니다.",
        corrects_notice_id=first["notice_id"],
    )["case"]
    assert fix["decision"] == "HOLD"
    assert approve(client, old["draft_id"]) == 409


def test_sms_on_other_pass_is_not_blocked_by_official_on_first(client):
    notice(client)
    case = notice(client, pass_id="pass-b", source_trust="sms")["case"]
    assert case["decision"] == "ACTION"


def test_closure_fixture_text_unchanged():
    assert "12월 15일부로" in CLOSURE

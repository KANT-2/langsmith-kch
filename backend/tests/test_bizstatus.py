"""사업자 상태 조회 — 열쇠 없이 도는 테스트 (가짜 명부 · 가짜 국세청 응답 · 가짜 LangSmith)."""

from datetime import date
from unittest.mock import MagicMock

import pytest
from langsmith.run_helpers import tracing_context

from app.bizstatus import (
    BizStatus,
    FakeStatusProvider,
    NtsStatusProvider,
    get_provider,
    lookup_business_status,
    run_status_check,
)
from app.bizstatus.lookup import parse_nts
from app.config import get_settings

CLOSED = "000-00-00002"  # 공지 없이 폐업한 가상 업체
ACTIVE = "000-00-00001"  # 정상 영업 중인 가상 업체
SUSPENDED = "000-00-00003"
FAILING = "000-00-00009"  # 조회 서버가 응답하지 않는 상황
TODAY = date(2026, 12, 18)


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    """열쇠가 하나도 없는 상태로 돌린다."""
    for k in ("NTS_SERVICE_KEY", "LANGSMITH_API_KEY", "LANGSMITH_TRACING", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(get_settings(), "nts_service_key", "")


def check(no, notice_end_on=None, as_of=TODAY):
    return run_status_check(no, as_of=as_of, notice_end_on=notice_end_on)["verdict"]


# 성공 기준 1~3
def test_closed_without_notice_alerts_first():
    v = check(CLOSED)
    assert v["decision"] == "ACTION"
    assert v["reason"] == "status_closed_no_notice"
    assert "먼저 알려" in v["message"]


def test_active_business_stays_silent():
    v = check(ACTIVE)
    assert v["decision"] == "SILENT"
    assert v["reason"] == "no_impact"


def test_lookup_failure_goes_to_hold():
    v = check(FAILING)
    assert v["decision"] == "HOLD"
    assert v["reason"] == "execution_failed"


# 성공 기준 4: 열쇠가 없으면 가짜 명부를 쓴다
def test_no_key_uses_fake_registry():
    assert isinstance(get_provider(), FakeStatusProvider)
    assert run_status_check(ACTIVE, as_of=TODAY)["lookup"]["source"] == "fake"


def test_key_switches_to_nts(monkeypatch):
    monkeypatch.setattr(get_settings(), "nts_service_key", "dummy")
    assert isinstance(get_provider(), NtsStatusProvider)


# 공지가 있을 때: 종료일 전 '계속'은 정상, 종료일 뒤 '계속'은 HOLD
def test_active_before_end_date_follows_notice():
    v = check(ACTIVE, notice_end_on=date(2026, 12, 15), as_of=date(2026, 12, 14))
    assert v["decision"] is None


def test_active_after_end_date_is_conflict():
    v = check(ACTIVE, notice_end_on=date(2026, 12, 15), as_of=date(2026, 12, 18))
    assert v["decision"] == "HOLD"
    assert v["reason"] == "status_conflict"


def test_closed_with_notice_agrees():
    assert check(CLOSED, notice_end_on=date(2026, 12, 15))["decision"] is None


def test_suspended_and_unknown_numbers_hold():
    assert check(SUSPENDED)["decision"] == "HOLD"
    v = check("000-00-00077")  # 명부에 없는 번호
    assert v["decision"] == "HOLD" and v["reason"] == "impact_unknown"
    assert check("12345")["decision"] == "HOLD"  # 자리수 틀림


# 국세청 응답 해석 (네트워크 없이 공개 문서 모양으로)
def test_parse_nts_closed():
    body = {
        "status_code": "OK",
        "data": [{"b_no": "0000000002", "b_stt": "폐업자", "b_stt_cd": "03", "end_dt": "20261210"}],
    }
    r = parse_nts("0000000002", body)
    assert r.status is BizStatus.CLOSED and r.closed_on == date(2026, 12, 10)


def test_parse_nts_unregistered():
    body = {
        "status_code": "OK",
        "data": [{"b_no": "0000000077", "b_stt_cd": "", "tax_type": "국세청에 등록되지 않은 번호"}],
    }
    assert parse_nts("0000000077", body).status is BizStatus.UNREGISTERED


def test_nts_network_error_becomes_hold(monkeypatch):
    p = NtsStatusProvider("secret-key")

    def boom(_no):
        raise TimeoutError("https://x?serviceKey=secret-key")

    monkeypatch.setattr(p, "_post", boom)
    out = run_status_check(ACTIVE, as_of=TODAY, provider=p)
    assert out["verdict"]["decision"] == "HOLD"
    assert "secret-key" not in str(out)  # 열쇠가 기록에 새지 않음


# 성공 기준 5: 한 번 실행하면 LangSmith에 Run 1건 (가짜 클라이언트로 확인)
def test_one_run_is_traced():
    client = MagicMock()
    with tracing_context(enabled=True, client=client, project_name="test"):
        run_status_check(CLOSED, as_of=TODAY)
    names = [c.kwargs.get("name") for c in client.create_run.call_args_list]
    assert names == ["사업자 상태 조회"]


def test_langchain_tool_wrapper():
    out = lookup_business_status.invoke({"biz_reg_no": CLOSED, "as_of": "2026-12-18"})
    assert out["verdict"]["decision"] == "ACTION"

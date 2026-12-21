"""#20 Personal을 공지 경로에 판단 보조로 연결 (나경 QA 12/18 P0, 사용자 결정 12/18).

실제 HTTP 경로(POST /api/notices → 그래프)에서 Personal(decide_notice)이 불리는지, 낮추면 따르고
올리지는 않는지, 실패·근거 미검증은 기록만 하는지 확인한다. 모델은 구조화 출력 대역(키 없음).
"""

import pytest

from app.graph import personal_step
from app.main import app
from tests.test_flow import CLOSURE, drafts, notice
from tests.test_personal_checklist import ScriptedModel, candidate


def _records(client, case_id: str) -> list[str]:
    return [r["message"] for r in client.get(f"/api/records?case_id={case_id}").json()]


@pytest.fixture
def model():
    def use(*outputs):
        m = ScriptedModel(*outputs)
        app.state.personal_model = m
        return m

    yield use
    app.state.personal_model = None


def test_without_model_personal_falls_back_to_deterministic_policy(client):
    app.state.personal_model = None
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"
    assert any("Personal 결정형 폴백" in m for m in _records(client, case["case_id"]))


def test_personal_is_called_on_the_http_path_and_action_stays(client, model):
    m = model(candidate("closure", "운영을 종료합니다"))
    case = notice(client)["case"]
    assert m.calls == 1  # 실제 공지 경로에서 Personal 분류가 한 번 불림
    assert case["decision"] == "ACTION" and case["draft_ids"]
    assert any(x.startswith("Personal: ACTION") for x in _records(client, case["case_id"]))


def test_personal_hold_downgrades_and_no_drafts(client, model):
    model(candidate("uncertain", "운영을 종료합니다"))
    case = notice(client)["case"]
    assert case["decision"] == "HOLD"
    assert case["reasons"] == ["impact_unknown"]
    assert case["draft_ids"] == [] and "Personal" in case["summary"]
    assert client.get("/api/outbox").json() == []


def test_personal_failure_is_recorded_and_promotes_to_hold(client, model):
    model(TimeoutError("model timeout"))
    case = notice(client)["case"]
    assert case["decision"] == "HOLD" and case["reasons"] == ["execution_failed"]
    assert case["draft_ids"] == [] and client.get("/api/outbox").json() == []
    msgs = _records(client, case["case_id"])
    assert any("Personal" in x and "HOLD 승격" in x for x in msgs)


def test_personal_never_upgrades_a_silent_or_hold(client, model):
    m = model(candidate("closure", "운영을 종료합니다"))
    body = "A필라테스 연남점 하루 휴업합니다. 기존 예약과 이용 기한에 영향 없습니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "SILENT" and m.calls == 0  # ACTION 길목 전이라 부르지 않음


@pytest.mark.parametrize(
    ("plan", "follow", "decision", "reason"),
    [
        ({"decision": "ACTION", "reason": "closure_with_remaining"}, False, None, None),
        ({"decision": "HOLD", "reason": "citation_not_verified"}, False, None, None),
        ({"decision": "HOLD", "reason": "execution_failed"}, True, "HOLD", "execution_failed"),
        ({"decision": "HOLD", "reason": "impact_unknown"}, True, "HOLD", "impact_unknown"),
        ({"decision": "SILENT", "reason": "no_remaining_sessions"}, True, "SILENT", None),
        # 공용 이유가 아닌 SILENT는 HOLD로 (잘못된 SILENT 방지)
        ({"decision": "SILENT", "reason": "made_up_reason"}, True, "HOLD", None),
    ],
)
def test_to_verdict(plan, follow, decision, reason):
    v = personal_step.to_verdict({"plan": plan, "failure": None})
    assert v.follow is follow
    if decision:
        assert v.decision.value == decision
    if reason:
        assert [r.value for r in v.reasons] == [reason]


def test_failure_never_follows_as_action():
    v = personal_step.to_verdict(
        {"plan": {"decision": "HOLD", "reason": "impact_unknown"}, "failure": "TimeoutError"}
    )
    assert v.follow is True and v.decision.value == "HOLD"
    assert [r.value for r in v.reasons] == ["execution_failed"]


def test_input_is_server_verified():
    from tests.test_flow import user

    inp = personal_step.build_input(
        p=user("pass-a"),
        notice_body=CLOSURE,
        notice_type="closure",
        remaining_sessions=32,
        impact_confirmed=True,
        correction=False,
        previous_artifact=False,
    )
    assert inp.verified_related is True and inp.remaining_sessions == 32
    assert inp.evidence_gate == "inform" and inp.owner_id == inp.authorized_owner_id


def test_drafts_unchanged_when_personal_agrees(client, model):
    app.state.allow_incomplete = False
    model(candidate("closure", "운영을 종료합니다"))
    case = notice(client)["case"]
    assert set(drafts(client, case["case_id"])) == {"card_company", "business"}

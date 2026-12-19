"""차용 판단 설명 — Deep Agents 실행 경로 (판단은 바뀌지 않는다)."""

import pytest
from langchain_core.messages import AIMessage
from test_personal_checklist import USAGE, _budget_model

from app.main import app
from tests.test_loans_api import D3, _loan, _pref, _tick


def _policy_call():
    return AIMessage(
        content="",
        tool_calls=[{"name": "check_personal_policy", "args": {}, "id": "policy"}],
        usage_metadata=USAGE,
    )


def _ai(text):
    return AIMessage(content=text, usage_metadata=USAGE)


@pytest.fixture
def model():
    def use(responses):
        app.state.personal_model = _budget_model(responses)

    yield use
    app.state.personal_model = None


def _case(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3", "warm")
    return _tick(client, D3)[0]["case"]["case_id"]


def test_no_model_not_run(client):
    app.state.personal_model = None
    r = client.post(f"/api/loan-cases/{_case(client)}/explain")
    assert r.status_code == 200 and r.json()["status"] == "not_run"


def test_deep_agents_explains_and_is_cached(client, model):
    cid = _case(client)
    model([_policy_call(), _ai("3일 전 알림을 켜 두셔서 다정한 말투 문구를 준비했어요.")])
    got = client.post(f"/api/loan-cases/{cid}/explain").json()
    assert got["status"] == "ok" and got["engine"] == "deep_agents" and "3일" in got["text"]
    model([])  # 다시 불러도 모델을 쓰지 않는다
    assert client.post(f"/api/loan-cases/{cid}/explain").json() == got
    case = client.get("/api/loan-cases").json()[0]
    assert case["case"]["decision"] == "ACTION" and case["meta"]["explanation"] == got


def test_contradicting_explanation_dropped_decision_kept(client, model):
    cid = _case(client)
    model([_ai("이건 SILENT라서 아무것도 안 해도 돼요.")])
    got = client.post(f"/api/loan-cases/{cid}/explain").json()
    assert got["status"] == "dropped"
    case = client.get("/api/loan-cases").json()[0]
    assert case["case"]["decision"] == "ACTION" and case["case"]["artifact_ids"]


def test_repayment_case_not_explained(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    got = client.post(
        f"/api/loans/{loan_id}/repayments",
        json={"amount": 300_000, "on": "2027-01-10", "evidence_ref": "bank:1"},
    ).json()
    cid = got["case"]["case"]["case_id"]
    assert client.post(f"/api/loan-cases/{cid}/explain").json()["status"] == "unavailable"
    assert client.post("/api/loan-cases/nope/explain").status_code == 404

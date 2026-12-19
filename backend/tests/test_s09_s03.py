"""S09 휴업 A/B/C와 S03 승계 정정 — PM 기대값 v1.4 (docs/pm/expected_cases_v1_4.json).

공지 본문은 data/events/s09_*_suspension.json·S03 시나리오와 같은 문장.
S09-A SILENT / S09-B ACTION (남은 횟수 유지 확인 1건) / S09-C HOLD,
S03 정정(승계) ACTION: 승계 확인 요청서 1건, 옛 요청서는 무효.
근거는 내 계약서 조항(c9 휴업, c3 양도·승계)이고 승인 직전에 계약서 원문과 다시 대조한다.
"""

import pytest

from app.graph.classify import SuspensionImpact, suspension_changes, suspension_impact
from app.main import app
from tests.test_flow import CLOSURE, CORRECTION, drafts, notice, user

S09_A = "A필라테스 연남점 공지: 하루 휴업합니다. 기존 예약과 이용 기한에 영향 없습니다."
S09_B = "A필라테스 연남점 공지: 장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다."
S09_C = (
    "A필라테스 연남점 공지: 휴업합니다. "
    "기존 예약과 이용 기한에 영향이 있는지는 아직 정해지지 않았습니다."
)


@pytest.mark.parametrize(
    ("body", "impact"),
    [
        (S09_A, SuspensionImpact.NONE),
        (S09_B, SuspensionImpact.AFFECTED),
        (S09_C, SuspensionImpact.UNKNOWN),
        ("인테리어 공사로 2주간 휴업합니다.", SuspensionImpact.UNSTATED),
        # 영향 낱말 뒤에 부정·불확실 말이 붙으면 확정이 아니다
        ("휴업합니다. 예약 취소는 없습니다.", SuspensionImpact.UNSTATED),
        ("휴업합니다. 예약 취소 여부는 미정입니다.", SuspensionImpact.UNKNOWN),
        # 가능성·질문은 확정이 아니지만 SILENT로 넘기지 않고 묻는다
        ("휴업합니다. 이용 기한이 단축될 수 있습니다.", SuspensionImpact.UNKNOWN),
        ("휴업합니다. 예약이 취소되나요?", SuspensionImpact.UNKNOWN),
        # 한 문장 안에서 일부만 바뀌어도 확정 영향
        ("휴업합니다. 예약은 모두 취소되고 기한은 그대로입니다.", SuspensionImpact.AFFECTED),
        ("휴업합니다. 예약과 이용 기한은 그대로 유지됩니다.", SuspensionImpact.NONE),
    ],
)
def test_suspension_impact(body, impact):
    assert suspension_impact(body) == impact


@pytest.mark.parametrize(
    ("body", "changes"),
    [
        (S09_B, ["예약 취소", "이용 기한 단축"]),
        ("휴업합니다. 기존 예약은 모두 취소됩니다.", ["예약 취소"]),
        ("휴업합니다. 이용 기간이 단축됩니다. 예약 취소 여부는 미정입니다.", ["이용 기한 단축"]),
        (S09_C, []),
    ],
)
def test_suspension_changes_only_confirmed(body, changes):
    assert suspension_changes(body) == changes


def test_s09_b_partial_notice_writes_only_confirmed_change(client):
    """예약 취소만 확정된 공지 → 요청서에 기한 단축을 쓰지 않는다 (PM 12/18)."""
    app.state.allow_incomplete = False
    case = notice(client, body="A필라테스 연남점 공지: 휴업합니다. 기존 예약은 모두 취소됩니다.")[
        "case"
    ]
    assert case["decision"] == "ACTION" and "예약 취소" in case["summary"]
    d = drafts(client, case["case_id"])["business"]
    assert "예약 취소" in d["body"] and "기한" not in d["body"]
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200


def test_s09_a_no_impact_is_silent(client):
    case = notice(client, body=S09_A)["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["short_suspension_no_impact"])
    assert case["draft_ids"] == []


def test_s09_c_unknown_impact_is_hold_with_questions(client):
    case = notice(client, body=S09_C)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["impact_unknown"])
    assert case["draft_ids"] == []
    assert any("예약" in x for x in case["checklist"])
    assert any("이용 기한" in x for x in case["checklist"])


def test_s09_b_affected_is_action_with_one_sessions_kept_request(client):
    app.state.allow_incomplete = False  # 배포 설정: 근거가 원문과 맞아야 승인
    case = notice(client, body=S09_B)["case"]
    assert case["decision"] == "ACTION", case
    assert case["reasons"] == ["suspension_affects_agreement"]
    assert case["routes"] == ["business"]
    assert "운영 종료" not in case["summary"] and "휴업" in case["summary"]
    # 카드사 요청서는 만들지 않고 이유를 남긴다
    assert {e["route"] for e in case["excluded_routes"]} == {"card_company"}
    assert any("7일 전까지" in x for x in case["checklist"])

    ds = drafts(client, case["case_id"])
    assert set(ds) == {"business"}
    d = ds["business"]
    assert "횟수" in d["title"] and "해지" not in d["title"]
    assert "환급" not in d["body"]  # 남은 횟수 유지 확인이지 환급 요청이 아님
    assert "예약 취소" in d["body"] and "이용 기한 단축" in d["body"]  # 공지에 둘 다 확정
    assert [(c["source_id"], c["article"]) for c in d["citations"]] == [("contract:pass-a", "c9")]
    assert d["missing_info"] == []
    assert d["evidence"][0]["label"] == "휴업 공지"

    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 200, r.text
    assert [o["draft_id"] for o in client.get("/api/outbox").json()] == [d["draft_id"]]


def test_unstated_suspension_with_expiry_is_hold(client):
    """이용 기한이 있는 이용권이면 '언급 없음'도 SILENT로 단정하지 않는다."""
    store = app.state.store
    store.passes["pass-e"] = user("pass-e", contract__expires_on="2027-03-31")
    case = notice(client, body="인테리어 공사로 2주간 휴업합니다.", pass_id="pass-e")["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["impact_unknown"])
    # 영향 없다고 적혀 있으면 기한이 있어도 SILENT
    store.passes["pass-f"] = user("pass-f", contract__expires_on="2027-03-31")
    case = notice(client, body=S09_A, pass_id="pass-f")["case"]
    assert case["decision"] == "SILENT"


def test_s03_succession_correction_makes_one_confirmation_request(client):
    app.state.allow_incomplete = False
    first = notice(client, body=CLOSURE)
    old = drafts(client, first["case"]["case_id"])
    assert set(old) == {"card_company", "business"}

    fix = notice(client, body=CORRECTION, corrects_notice_id=first["notice_id"])["case"]
    assert fix["decision"] == "ACTION"
    assert fix["reasons"] == ["succession_notice", "correction_received"]
    assert fix["routes"] == ["successor"]
    assert fix["supersedes_case_id"] == first["case"]["case_id"]
    assert "운영 종료" not in fix["summary"] and "승계" in fix["summary"]
    assert {e["route"] for e in fix["excluded_routes"]} == {"card_company", "business"}
    assert any("14일 전까지" in x for x in fix["checklist"])
    # 승계 조건이 확인되기 전에는 계속 이용할 수 있다고 단정하지 않는다 (PM 12/18)
    said = [fix["summary"], *fix["checklist"], *(e["reason"] for e in fix["excluded_routes"])]
    assert not any("이용할 수 있어" in x or "이용 가능" in x for x in said)
    assert any("아직 확인되지" in x for x in fix["checklist"])

    ds = drafts(client, fix["case_id"])
    assert set(ds) == {"successor"}
    d = ds["successor"]
    assert [(c["source_id"], c["article"]) for c in d["citations"]] == [("contract:pass-a", "c3")]
    assert d["missing_info"] == [] and d["evidence"][0]["label"] == "승계 공지"
    # 정정 뒤 요청서에 이전 운영 종료 내용이 남지 않는다 (PM 12/18)
    shown = " ".join([d["title"], d["body"], *(e["label"] for e in d["evidence"])])
    assert "운영 종료" not in shown and "지급 거절" not in shown

    # 옛 종료 요청서는 무효, 새 승계 확인 요청서만 보낼 수 있다
    for o in old.values():
        r = client.post(f"/api/drafts/{o['draft_id']}/approve")
        assert r.status_code == 409 and r.json()["error"] == "stale"
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 200, r.text
    assert [o["draft_id"] for o in client.get("/api/outbox").json()] == [d["draft_id"]]


def test_transfer_without_contract_clause_is_hold(client):
    app.state.store.passes["pass-n"] = user(
        "pass-n", contract__clauses=[{"clause_id": "c1", "title": "환불", "text": "환불 규정"}]
    )
    case = notice(client, body=CORRECTION, pass_id="pass-n")["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["citation_not_verified"])
    assert case["draft_ids"] == [] and "계약서" in case["checklist"][0]


def test_contract_citation_is_rechecked_at_approval(client):
    """요청서 저장 뒤 인용 문장이 계약서와 달라지면 승인 409 (발송 0건)."""
    app.state.allow_incomplete = False
    d = drafts(client, notice(client, body=S09_B)["case"]["case_id"])["business"]
    stored = app.state.store.drafts[d["draft_id"]]
    stored.citations[0].quote = stored.citations[0].quote.replace("유지", "소멸")
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert any("quote_not_in_source" in i for i in r.json()["citation_issues"])
    assert client.get("/api/outbox").json() == []


def test_affected_suspension_invalidates_pending_closure_drafts(client):
    """영향이 확정된 휴업은 관련 공지다: 앞선 대기 요청서를 무효로 하고 새로 판단한다."""
    first = notice(client, body=CLOSURE)
    old = drafts(client, first["case"]["case_id"])["business"]
    nxt = notice(client, body=S09_B)["case"]
    assert nxt["decision"] == "ACTION" and nxt["supersedes_case_id"] == first["case"]["case_id"]
    r = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "stale"

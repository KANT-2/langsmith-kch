"""알림함 G3 최소 (N20 · N36 · N37 + 확인 요청). 사건·판단 기록에서 만든다."""

from tests.test_flow import drafts, notice
from tests.test_loans_api import D0, D3, _loan, _pref, _tick


def _inbox(client):
    r = client.get("/api/notifications")
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_state(client):
    assert _inbox(client) == {"items": [], "unread": 0}


def test_closure_n20_and_read_badge(client):
    case = notice(client)["case"]
    got = _inbox(client)
    assert [(i["code"], i["kind"]) for i in got["items"]] == [("N20", "action")]
    assert got["unread"] == 1
    item = got["items"][0]
    assert item["target"] == {"type": "case", "case_id": case["case_id"], "pass_id": "pass-a"}
    r = client.post(f"/api/notifications/{item['notification_id']}/read")
    assert r.status_code == 200
    assert _inbox(client)["unread"] == 0 and _inbox(client)["items"][0]["read"] is True
    assert client.post("/api/notifications/ntf-none/read").status_code == 404


def test_silent_makes_no_notification(client):
    notice(client, pass_id="pass-d")  # 다 쓴 이용권 → SILENT
    assert _inbox(client)["items"] == []


def test_rejected_all_drafts_hides_n20(client):
    case = notice(client)["case"]
    for d in drafts(client, case["case_id"]).values():
        client.post(f"/api/drafts/{d['draft_id']}/reject")
    assert _inbox(client)["items"] == []


def test_correction_keeps_only_latest(client):
    first = notice(client)
    second = notice(
        client,
        body="정정합니다. 운영 종료는 취소되었습니다.",
        corrects_notice_id=first["notice_id"],
    )
    items = _inbox(client)["items"]
    ids = [i["target"]["case_id"] for i in items]
    # 옛 사건은 빠지고 새 정정 사건만 남는다 (N23 공지 정정 + N26 요청서 무효화)
    assert first["case_id"] not in ids
    assert all(cid == second["case_id"] for cid in ids)
    assert sorted(i["code"] for i in items) == ["N23", "N26"]


def test_n36_then_n37_and_off_and_completion(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    _tick(client, D3)
    assert [i["code"] for i in _inbox(client)["items"]] == ["N36"]
    _pref(client, loan_id, "off")
    assert _inbox(client)["items"] == []  # 끄면 바로 빠짐
    _pref(client, loan_id, "d0")
    _tick(client, D0)
    assert [i["code"] for i in _inbox(client)["items"]] == ["N37", "N36"]


def test_d3_only_has_no_d0_notification(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    _tick(client, D0)  # D-3만 설정 → D0는 SILENT
    assert _inbox(client)["items"] == []


def test_declined_reminder_hidden_and_due_change_refreshes(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    art = _tick(client, D3)[0]["case"]["artifact_ids"][0]
    client.post(f"/api/loan-artifacts/{art}/decline")
    assert _inbox(client)["items"] == []
    loan2 = _loan(client)["loan"]["loan_id"]
    _pref(client, loan2, "d3")
    _tick(client, D3, replay_id="r2")
    assert len(_inbox(client)["items"]) == 1
    client.patch(
        f"/api/loans/{loan2}/terms", json={"expected_terms_version": 1, "due_on": "2027-02-10"}
    )
    assert _inbox(client)["items"] == []  # 상환일이 바뀌면 옛 알림은 빠짐
    _tick(client, "2027-02-07T09:00:00+09:00")
    assert [i["code"] for i in _inbox(client)["items"]] == ["N36"]


def test_paid_claim_hold_is_confirm_only(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    client.post(f"/api/loans/{loan_id}/responses", json={"choice": "paid_claim"})
    got = _inbox(client)["items"]
    assert [(i["code"], i["kind"]) for i in got] == [("N24", "confirm")]

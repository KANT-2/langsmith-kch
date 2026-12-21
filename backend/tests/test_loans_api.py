"""차용 API (S10–S15) — docs/pm/expected_cases_v1_4.json 기대값 기준. 상대 B는 모의 입력."""

import pytest

FULL = {
    "principal": 1_000_000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "fixture-explicit-no-interest",
    "funded": True,
}
D3 = "2027-01-22T09:00:00+09:00"
D0 = "2027-01-25T09:00:00+09:00"
D7 = "2027-01-18T09:00:00+09:00"


def _loan(client, **kw):
    r = client.post("/api/loans", json={**FULL, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _reason(row):
    return row["case"]["decision"], row["case"]["reasons"][0]


def _tick(client, as_of, replay_id=None):
    r = client.post("/api/loans/deadline-tick", json={"as_of": as_of, "replay_id": replay_id})
    assert r.status_code == 200, r.text
    return r.json()


def _pref(client, loan_id, reminder, tone=None):
    r = client.put(f"/api/loans/{loan_id}/preference", json={"reminder": reminder, "tone": tone})
    assert r.status_code == 200, r.text


# ---- S10 · S12 조건 ----
def test_s10_missing_terms_hold_and_pending(client):
    got = client.post("/api/loans", json={"principal": 1_000_000}).json()
    assert _reason(got["case"]) == ("HOLD", "missing_terms")
    assert got["loan"]["status"] == "pending_review" and got["case"]["case"]["checklist"]
    assert got["case"]["case"]["artifact_ids"] == []
    assert client.get("/api/loan-outbox").json() == []


def test_s10_unknown_funding_is_not_assumed(client):
    got = _loan(client, funded=None)
    assert _reason(got["case"]) == ("HOLD", "missing_terms")
    assert got["loan"]["status"] == "pending_review"


def test_s12_interest_unknown_hold(client):
    got = _loan(client, interest_kind="unknown", interest_basis=None)
    assert _reason(got["case"]) == ("HOLD", "interest_unknown")
    assert got["balance"] == 1_000_000  # 잔액은 원금 그대로, 추정 없음


def test_fill_missing_terms_activates(client):
    got = client.post("/api/loans", json={"principal": 1_000_000}).json()
    loan_id = got["loan"]["loan_id"]
    r = client.patch(
        f"/api/loans/{loan_id}/terms",
        json={**{k: v for k, v in FULL.items() if k != "principal"}, "expected_terms_version": 1},
    )
    assert r.status_code == 200, r.text
    assert r.json()["loan"]["status"] == "active"
    assert _reason(r.json()["case"]) == ("ACTION", "new_agreement_candidate")


def test_terms_version_conflict_409(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    r = client.patch(
        f"/api/loans/{loan_id}/terms", json={"expected_terms_version": 9, "due_on": "2027-02-10"}
    )
    assert r.status_code == 409 and r.json()["error"] == "stale"


# ---- S14 기한 ----
@pytest.mark.parametrize(
    ("reminder", "tone", "as_of", "expected"),
    [
        ("d3", "warm", D3, ("ACTION", "deadline_reminder_due")),  # S14-A1
        ("d3", "plain", D3, ("ACTION", "deadline_reminder_due")),  # S14-A2
        ("d3", "coordinating", D3, ("ACTION", "deadline_reminder_due")),  # S14-A3
        ("off", None, D3, ("SILENT", "reminder_off")),  # S14-B1 (D0 시점만 생성)
        ("d0", None, D0, ("ACTION", "deadline_reminder_due")),  # S14-E3
        ("d3", None, D0, ("SILENT", "not_deadline_yet")),  # S14-E1
    ],
)
def test_s14_deadline_decisions(client, reminder, tone, as_of, expected):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, reminder, tone)
    rows = _tick(client, as_of)
    if reminder == "off" and as_of == D3:
        # 끄면 D-3 기한 이벤트는 없고, 조용한 이유만 SILENT로 남는다. D0 이벤트도 reminder_off
        assert [_reason(r) for r in rows] == [expected]
        rows = _tick(client, D0)
    assert [_reason(r) for r in rows] == [expected]
    arts = rows[0]["case"]["artifact_ids"]
    assert (len(arts) == 1) == (expected[0] == "ACTION")
    if arts:
        meta = rows[0]["meta"]
        assert len(meta["options"]) == 3 and meta["tone_reason"]
        art = client.get(f"/api/loan-artifacts/{arts[0]}").json()
        assert "700,000" not in art["body"] and "1,000,000원" in art["body"]


def test_s14_b4_unset_preference_silent(client):
    _loan(client)
    # 미설정이면 D-3 알림 시점 없음. 왜 조용한지는 SILENT로 남는다 (카드·초안 0)
    rows = _tick(client, D3)
    assert [_reason(r) for r in rows] == [("SILENT", "reminder_off")]
    assert rows[0]["case"]["artifact_ids"] == []
    assert _tick(client, D3) == []  # 같은 날 같은 이유는 한 번만 기록
    assert [_reason(r) for r in _tick(client, D0)] == [("SILENT", "reminder_off")]


def test_s14_b2_d7_no_event(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    assert [_reason(r) for r in _tick(client, D7)] == [("SILENT", "not_deadline_yet")]
    assert _tick(client, D7) == []  # 같은 날 같은 이유는 한 번만 기록


def test_same_tick_once_and_replay_separate(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    assert len(_tick(client, D3)) == 1
    # 같은 키의 기한 이벤트는 한 번만. 다시 점검하면 중복이라 조용한 이유만 남고, 그것도 한 번만
    assert [_reason(r) for r in _tick(client, D3)] == [("SILENT", "duplicate_event")]
    assert _tick(client, D3) == []
    assert len(_tick(client, D3, replay_id="S14-A")) == 1  # 재생은 실제 점검과 키가 다름


def test_s14_c1_approve_three_times_outbox_one(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    art = _tick(client, D3)[0]["case"]["artifact_ids"][0]
    outs = [client.post(f"/api/loan-artifacts/{art}/approve") for _ in range(3)]
    assert {o.status_code for o in outs} == {200}
    assert len({o.json()["outbox_id"] for o in outs}) == 1
    assert len(client.get("/api/loan-outbox").json()) == 1


def test_s14_c2_declined_cycle_silent_and_setting_kept(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    art = _tick(client, D3)[0]["case"]["artifact_ids"][0]
    assert client.post(f"/api/loan-artifacts/{art}/decline").status_code == 200
    rows = _tick(client, D3, replay_id="S14-C2")  # 같은 기한 다시 점검
    assert [_reason(r) for r in rows] == [("SILENT", "declined_this_cycle")]
    assert client.get(f"/api/loans/{loan_id}").json()["preference"]["reminder"] == "d3"


def test_s14_d1_planned_response_then_tick_silent(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    r = client.post(f"/api/loans/{loan_id}/responses", json={"choice": "planned"}).json()
    assert _reason(r) == ("SILENT", "already_responded")
    assert [_reason(x) for x in _tick(client, D3)] == [("SILENT", "already_responded")]


def test_s14_d2_paid_claim_hold_balance_kept(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    r = client.post(f"/api/loans/{loan_id}/responses", json={"choice": "paid_claim"}).json()
    assert _reason(r) == ("HOLD", "paid_claim_unverified")
    assert client.get(f"/api/loans/{loan_id}").json()["balance"] == 1_000_000


def test_s14_d3_reschedule_keeps_due_on(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    r = client.post(
        f"/api/loans/{loan_id}/responses",
        json={"choice": "reschedule", "proposed_due_on": "2027-02-25"},
    ).json()
    assert _reason(r) == ("ACTION", "reschedule_requested")
    assert client.get(f"/api/loans/{loan_id}").json()["loan"]["due_on"] == "2027-01-25"


# ---- S15 중복·정정 ----
def test_s15_duplicates_and_late_and_correction(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    url = f"/api/loans/{loan_id}/responses"
    first = {
        "choice": "reschedule",
        "proposed_due_on": "2027-02-25",
        "text": "2월 25일로 미뤄도 될까?",
        "occurred_at": "2027-01-20T10:00:00+09:00",
    }
    assert _reason(client.post(url, json=first).json()) == ("ACTION", "reschedule_requested")
    assert _reason(client.post(url, json=first).json()) == ("SILENT", "duplicate_event")  # A2
    same = {**first, "text": "25일로 미루자", "occurred_at": "2027-01-20T11:00:00+09:00"}
    assert _reason(client.post(url, json=same).json()) == ("SILENT", "semantic_duplicate")  # A1
    late = {
        "choice": "reschedule",
        "proposed_due_on": "2027-03-01",
        "occurred_at": "2027-01-19T10:00:00+09:00",
    }
    assert _reason(client.post(url, json=late).json()) == ("SILENT", "newer_event_exists")  # B2
    prev = client.get(f"/api/loans/{loan_id}").json()["cases"]
    fix = {
        "choice": "reschedule",
        "proposed_due_on": "2027-02-10",
        "occurred_at": "2027-01-21T10:00:00+09:00",
        "corrects_event_id": prev[-2]["case"]["event_id"],
    }
    got = client.post(url, json=fix).json()
    assert _reason(got) == ("ACTION", "correction_received")  # B1
    assert client.get(f"/api/loans/{loan_id}").json()["loan"]["due_on"] == "2027-01-25"


# ---- S12 · S13 상환과 양측 확인 ----
def _repay(client, loan_id, amount, ev):
    r = client.post(
        f"/api/loans/{loan_id}/repayments",
        json={"amount": amount, "on": "2027-01-10", "evidence_ref": ev},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _confirm(client, loan_id, role, snap=None):
    snap = snap or client.get(f"/api/loans/{loan_id}").json()["repayment_snapshot"]
    return client.post(
        f"/api/loans/{loan_id}/confirmations",
        json={"actor_role": role, "target_version": snap["version"], "target_hash": snap["hash"]},
    ).json()


def test_s13_partial_then_complete_with_both_confirmations(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    got = _repay(client, loan_id, 300_000, "bank:1")
    assert _reason(got["case"]) == ("ACTION", "partial_repayment") and got["balance"] == 700_000
    got = _repay(client, loan_id, 700_000, "bank:2")
    assert _reason(got["case"]) == ("HOLD", "waiting_other_confirmation")
    got = _confirm(client, loan_id, "owner")
    assert _reason(got["case"]) == ("HOLD", "waiting_other_confirmation")  # S13-B1
    got = _confirm(client, loan_id, "counterparty")
    assert _reason(got["case"]) == ("ACTION", "fully_repaid")  # S13-A
    assert got["loan"]["status"] == "completed"
    assert _reason(_confirm(client, loan_id, "owner")["case"]) == ("SILENT", "already_completed")
    _pref(client, loan_id, "d3")
    # S13-A-replay: 완료 뒤 기한 알림 없음 (SILENT already_completed, 카드·초안 0)
    rows = _tick(client, D3)
    assert [_reason(r) for r in rows] == [("SILENT", "already_completed")]
    assert rows[0]["case"]["artifact_ids"] == []


def test_s13_stale_hash_does_not_complete(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _repay(client, loan_id, 1_000_000, "bank:1")
    snap = client.get(f"/api/loans/{loan_id}").json()["repayment_snapshot"]
    _confirm(client, loan_id, "owner", {**snap, "hash": "other"})  # S13-hash
    got = _confirm(client, loan_id, "counterparty")
    assert _reason(got["case"]) == ("HOLD", "waiting_other_confirmation")
    assert got["loan"]["status"] == "active"


def test_s13_b3_revoke_after_complete_holds(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    rid = _repay(client, loan_id, 1_000_000, "bank:1")["loan"]["repayments"][0]["repayment_id"]
    _confirm(client, loan_id, "owner")
    assert _confirm(client, loan_id, "counterparty")["loan"]["status"] == "completed"
    got = client.post(f"/api/loans/{loan_id}/repayments/{rid}/revoke").json()
    assert _reason(got["case"]) == ("HOLD", "evidence_conflict")
    assert got["loan"]["status"] == "active" and got["balance"] == 1_000_000
    assert got["loan"]["repayments"][0]["status"] == "reversed"  # 이력 보존


def test_s12_evidence_reuse_conflict(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _repay(client, loan_id, 300_000, "bank:1")
    got = _repay(client, loan_id, 200_000, "bank:1")  # 같은 증빙 두 번
    assert _reason(got["case"]) == ("HOLD", "evidence_conflict")


def test_terms_change_invalidates_pending_reminder(client):
    loan_id = _loan(client)["loan"]["loan_id"]
    _pref(client, loan_id, "d3")
    art = _tick(client, D3)[0]["case"]["artifact_ids"][0]
    r = client.patch(
        f"/api/loans/{loan_id}/terms", json={"expected_terms_version": 1, "due_on": "2027-02-10"}
    )
    assert r.json()["loan"]["terms_version"] == 2
    assert client.get(f"/api/loan-artifacts/{art}").json()["status"] == "invalidated"
    assert client.post(f"/api/loan-artifacts/{art}/approve").status_code == 409

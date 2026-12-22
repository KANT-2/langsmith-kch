"""차용 대화 입력(POST /api/loans/{id}/messages)과 확인된 차용 목표 — 1222.

대화에서는 상환일 변경 요청과 제안 날짜만 사실로 뽑는다. 원장·이자는 바뀌지 않는다.
"""

from tests.test_loans_api import _loan as _created


def _loan(client, **kw):
    return _created(client, **kw)["loan"]


AT = "2027-01-21T09:00:00+09:00"


def _msg(client, loan_id, text, at=AT, **kw):
    r = client.post(f"/api/loans/{loan_id}/messages", json={"text": text, "occurred_at": at, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_reschedule_request_is_action_without_changing_ledger(client):
    loan = _loan(client)
    row = _msg(client, loan["loan_id"], "2월 25일로 상환일을 바꿀 수 있을까?")
    assert row["case"]["decision"] == "ACTION"
    assert row["case"]["reasons"] == ["reschedule_requested"]
    assert row["meta"]["extracted"] == {"intent": "reschedule", "proposed_due_on": "2027-02-25"}
    after = client.get(f"/api/loans/{loan['loan_id']}").json()["loan"]
    assert after["due_on"] == loan["due_on"] and after["terms_version"] == loan["terms_version"]


def test_statement_without_terms_holds_for_missing_terms(client):
    got = client.post("/api/loans", json={"principal": None}).json()["loan"]
    row = _msg(client, got["loan_id"], "다음 달에 갚을게.")
    assert row["case"]["decision"] == "HOLD" and row["case"]["reasons"] == ["missing_terms"]


def test_money_and_no_interest_words_never_become_terms(client):
    """대화 속 '100만원'·'무이자'는 약속 조건으로 쓰지 않는다 (근거 없는 이자 주장 금지)."""
    loan = _loan(client)
    _msg(client, loan["loan_id"], "100만원 빌렸어. 무이자로 1월 25일에 갚을게.")
    after = client.get(f"/api/loans/{loan['loan_id']}").json()["loan"]
    assert after["interest"] == loan["interest"] and after["principal"] == loan["principal"]


def test_same_fact_other_words_is_semantic_duplicate(client):
    loan = _loan(client)
    _msg(client, loan["loan_id"], "2월 25일로 갚는 날짜를 바꿔 줘.")
    row = _msg(
        client, loan["loan_id"], "상환일을 2/25로 조정 부탁해.", at="2027-01-21T10:00:00+09:00"
    )
    assert row["case"]["decision"] == "SILENT" and row["case"]["reasons"] == ["semantic_duplicate"]


def test_same_time_different_facts_is_order_uncertain_hold(client):
    loan = _loan(client)
    _msg(client, loan["loan_id"], "2월 25일로 바꿔 줘.")
    row = _msg(client, loan["loan_id"], "2월 10일로 바꿔 줘.")
    assert row["case"]["decision"] == "HOLD"


def test_correction_revises_the_earlier_card_in_place(client):
    loan = _loan(client)
    first = _msg(client, loan["loan_id"], "2월 25일로 갚는 날짜를 바꿔 줘.")
    fixed = _msg(
        client,
        loan["loan_id"],
        "정정: 2월 10일로 바꾸고 싶어.",
        at="2027-01-21T10:00:00+09:00",
        corrects_event_id=first["meta"]["event_id"],
    )
    assert fixed["case"]["case_id"] == first["case"]["case_id"]  # 새 카드가 아니라 고친 카드
    assert fixed["case"]["reasons"] == ["correction_received"]
    assert fixed["meta"]["extracted"]["proposed_due_on"] == "2027-02-10"
    assert fixed["meta"]["revisions"][0]["reasons"] == ["reschedule_requested"]
    cases = [
        c for c in client.get("/api/loan-cases").json() if c["case"]["loan_id"] == loan["loan_id"]
    ]
    assert sum(c["case"]["case_id"] == first["case"]["case_id"] for c in cases) == 1


def test_unknown_correction_target_is_404(client):
    loan = _loan(client)
    r = client.post(
        f"/api/loans/{loan['loan_id']}/messages",
        json={"text": "정정", "occurred_at": AT, "corrects_event_id": "msg-nope"},
    )
    assert r.status_code == 404


def test_confirmed_goal_drives_recommendation_and_is_kept_when_omitted(client):
    loan = _loan(client)
    lid = loan["loan_id"]
    saved = client.put(f"/api/loans/{lid}/preference", json={"reminder": "d3", "goal": "flexible"})
    assert saved.json()["goal"] == "flexible"
    row = _msg(client, lid, "2월 25일로 상환일을 바꿀 수 있을까?")
    assert row["meta"]["recommendation"] == "review_amendment"
    # 목표를 보내지 않은 변경은 목표를 지우지 않는다
    kept = client.put(f"/api/loans/{lid}/preference", json={"reminder": "off", "tone": "plain"})
    assert kept.json()["goal"] == "flexible" and kept.json()["reminder"] == "off"
    cleared = client.put(f"/api/loans/{lid}/preference", json={"reminder": "off", "goal": None})
    assert cleared.json()["goal"] is None
    row2 = _msg(client, lid, "3월 5일로 상환일을 미뤄도 될까?", at="2027-01-21T11:00:00+09:00")
    assert row2["meta"]["recommendation"] is None  # 목표 없음 → 추천을 지어내지 않음


def test_uncertain_match_holds_agreement_unconfirmed_without_ledger_change(client):
    """S15-B3b: 메시지가 어느 약속의 것인지 매칭이 불확실하면 HOLD agreement_unconfirmed."""
    loan = _loan(client)
    before = client.get(f"/api/loans/{loan['loan_id']}").json()
    r = client.post(
        f"/api/loans/{loan['loan_id']}/messages",
        json={"text": "2월 25일로 바꿔 줘.", "occurred_at": AT, "matching_uncertain": True},
    )
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["case"]["decision"] == "HOLD"
    assert row["case"]["reasons"] == ["agreement_unconfirmed"]
    assert row["case"]["artifact_ids"] == [] and row["case"]["checklist"]
    assert row["meta"]["matching_uncertain"] is True
    after = client.get(f"/api/loans/{loan['loan_id']}").json()
    assert after["loan"] == before["loan"] and after["balance"] == before["balance"]
    assert client.get("/api/loan-outbox").json() == []


def test_invalid_goal_is_rejected(client):
    loan = _loan(client)
    r = client.put(f"/api/loans/{loan['loan_id']}/preference", json={"goal": "continue_using"})
    assert r.status_code == 422

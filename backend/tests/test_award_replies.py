"""P0-05 실제 답변 기반 후속 관리 — 스레드 연결, 금액·기한·조건 추출·비교, 중복·오연결·만료 방어."""

from scripts.p0_repro._common import CLOSURE, client, notice


def _link(c, thread_id="th-1", **target):
    r = c.post("/api/award/gmail/links", json={"thread_id": thread_id, **target})
    return r


def _reply(c, message_id, thread_id, body, **extra):
    return c.post(
        "/api/award/gmail/replies",
        json={"message_id": message_id, "thread_id": thread_id, "body": body, **extra},
    )


def test_link_contract_duplicate_and_wrong_thread_defense():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        r = _link(c, "th-1", case_id=case["case_id"])
        assert r.status_code == 201, r.text
        link = r.json()
        assert link["pass_id"] == "pass-a" and link["case_id"] == case["case_id"]
        assert link["last_status"] == "no_reply"

        # 같은 스레드·같은 대상으로 다시 연결하면 같은 링크(200)
        again = _link(c, "th-1", case_id=case["case_id"])
        assert again.status_code == 200 and again.json()["link_id"] == link["link_id"]
        assert again.json()["duplicate"] is True

        # 같은 스레드를 다른 사건에 연결하려 하면 409
        other = notice(c, "A필라테스 연남점입니다. 12월 20일부로 운영을 종료합니다.")
        assert other["case_id"] != case["case_id"]
        conflict = _link(c, "th-1", case_id=other["case_id"])
        assert conflict.status_code == 409
        assert conflict.json()["error"] == "thread_already_linked"

        # 연결 안 된 스레드는 404
        assert _link(c, "th-unknown", case_id="nope").status_code == 404
        assert _link(c, "th-x").status_code == 422

        links = c.get("/api/award/gmail/links").json()
        assert links["total"] == 1
        thread = c.get("/api/award/gmail/threads/th-1").json()
        assert thread["status"] == "no_reply" and thread["reply_count"] == 0
        assert c.get("/api/award/gmail/threads/th-none").status_code == 404


def test_partial_reply_extracts_amount_and_compares_with_baseline():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        _link(c, "th-1", case_id=case["case_id"])
        r = _reply(
            c,
            "m-1",
            "th-1",
            "확인했습니다. 환불은 30만 원만 입금해 드리겠습니다. "
            "나머지는 다음 주에 다시 연락드릴게요.",
            sender="center@a-pilates.example",
        )
        assert r.status_code == 201, r.text
        rep = r.json()
        assert rep["classification"] == "partial_accept"
        amounts = rep["extracted"]["amounts"]
        assert any(a["value"] == 300_000 for a in amounts)
        assert rep["baseline"]["remaining_amount"] == 1_920_000
        assert rep["comparison"]["amount_difference"] == 300_000 - 1_920_000
        assert rep["suggested_h9_response"] == "partial"
        # 사용자 확인 전에는 아무것도 바꾸지 않는다
        assert rep["applied_to_refund_check"] is False
        assert rep["auto_sent"] is False
        assert rep["prepared_draft_id"] is None
        assert "일부 수락" in rep["suggested_action"] or "일부만" in rep["suggested_action"]

        # 같은 message_id는 다시 분석하지 않는다 (중복 방어)
        dup = _reply(c, "m-1", "th-1", "다른 내용")
        assert dup.status_code == 200 and dup.json()["duplicate"] is True
        assert (
            dup.json()["reply_id"] == rep["reply_id"]
            and dup.json()["classification"] == "partial_accept"
        )
        assert c.get("/api/award/gmail/replies?thread_id=th-1").json()["total"] == 1
        link = c.get("/api/award/gmail/links").json()["links"][0]
        assert link["reply_status"] == "partial_accept"
        assert "300,000원" in link["last_reply"]["summary"]


def test_rejected_accepted_and_deadline_changed_classification():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        _link(c, "th-1", case_id=case["case_id"])
        c.put(
            f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"}
        )

        rej = _reply(c, "m-rej", "th-1", "환불은 불가합니다. 이용약관에 따라 처리됩니다.").json()
        assert rej["classification"] == "rejected"
        assert rej["suggested_h9_response"] is None
        assert rej["signals"] == ["rejected"] or "rejected" in rej["signals"]

        acc = _reply(c, "m-acc", "th-1", "확인했습니다. 192만 원 전액 환불해 드리겠습니다.").json()
        assert acc["classification"] == "accepted"
        assert acc["suggested_h9_response"] == "received"

        changed = _reply(
            c,
            "m-date",
            "th-1",
            "입금은 1월 20일까지 처리해 드리겠습니다. 수수료는 공제하지 않겠습니다.",
        ).json()
        assert changed["classification"] == "deadline_changed"
        assert changed["extracted"]["dates"][0]["date"] == "2027-01-20"
        assert changed["comparison"]["date_changed"] is True
        assert any(x["kind"] == "penalty_or_fee" for x in changed["extracted"]["conditions"])

        review = _reply(c, "m-other", "th-1", "확인했습니다. 담당자가 다시 연락드릴게요.").json()
        assert review["classification"] == "needs_review"


def test_reply_guards_thread_superseded_reauth_and_privacy():
    with client() as (c, store):
        case = notice(c, CLOSURE)
        _link(c, "th-1", case_id=case["case_id"])
        assert _reply(c, "m-1", "th-none", "환불해 드리겠습니다").status_code == 404

        # 개인정보 마스킹 후 저장
        masked = _reply(
            c, "m-pii", "th-1", "010-1234-5678로 연락 주세요. 환불은 불가합니다."
        ).json()
        assert "010-1234-5678" not in masked["body_excerpt"]
        assert "***" in masked["body_excerpt"]

        # 정정 공지로 대체된 사건과 연결된 스레드는 닫힌다
        fix = notice(
            c,
            "연남점은 폐업하지 않습니다. 정상 운영합니다.",
            corrects_notice_id=case["notice_id"],
        )
        stale = _reply(c, "m-stale", "th-1", "환불은 불가합니다.")
        assert stale.status_code == 409 and stale.json()["error"] == "link_stale"
        assert stale.json()["new_case_id"] == fix["case_id"]

        # Google 연결이 만료돼 재인증이 필요하면 답변 접수를 막는다
        with store.lock:
            store.put_doc(
                "connector_token",
                "google",
                {
                    "expires_at": "2020-01-01T00:00:00+00:00",
                    "has_refresh_token": False,
                    "scopes": [],
                    "connected_at": "2019-12-01T00:00:00+00:00",
                    "token_masked": "abcd…wxyz",
                },
            )
        _link(c, "th-2", pass_id="pass-a")
        reauth = _reply(c, "m-reauth", "th-2", "환불해 드리겠습니다.")
        assert reauth.status_code == 409 and reauth.json()["error"] == "reauth_required"


def test_prepare_additional_request_only_as_pending_draft():
    with client() as (c, store):
        case = notice(c, CLOSURE)
        _link(c, "th-1", case_id=case["case_id"])
        drafts = c.get(f"/api/cases/{case['case_id']}/drafts").json()
        assert len(drafts) == 2

        # 답변을 받기 전(보낸 요청서 없음)에는 추가 요청서를 준비할 수 없다
        rej = _reply(c, "m-rej", "th-1", "환불은 불가합니다.").json()
        first = c.post(f"/api/award/gmail/replies/{rej['reply_id']}/prepare-request")
        assert first.status_code == 409 and first.json()["error"] == "no_sent_draft"

        # 사용자가 직접 승인한 뒤에만 보낸 요청서가 생긴다 (에이전트가 자동 발송하지 않음)
        for d in drafts:
            assert c.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200
        outbox_before = len(c.get("/api/outbox").json())
        ok = c.post(f"/api/award/gmail/replies/{rej['reply_id']}/prepare-request")
        assert ok.status_code == 201, ok.text
        out = ok.json()
        assert out["draft_status"] == "pending_approval" and out["auto_sent"] is False
        new = c.get(f"/api/drafts/{out['draft_id']}").json()
        assert new["status"] == "pending_approval"
        # 추가 요청서도 승인 전에는 보내지 않는다
        assert len(c.get("/api/outbox").json()) == outbox_before

        # 이미 준비한 초안이 있으면 중복으로 만들지 않는다
        again = c.post(f"/api/award/gmail/replies/{rej['reply_id']}/prepare-request")
        assert again.status_code == 409 and again.json()["error"] == "pending_draft"

        # 수락 답변에는 추가 요청서가 필요 없다
        acc = _reply(c, "m-acc", "th-1", "192만 원 전액 환불해 드리겠습니다.").json()
        no_need = c.post(f"/api/award/gmail/replies/{acc['reply_id']}/prepare-request")
        assert no_need.status_code == 409 and no_need.json()["error"] == "not_needed"
        assert c.post("/api/award/gmail/replies/nope/prepare-request").status_code == 404

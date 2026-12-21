"""Strict local HTTP checks against PgStore with fresh synthetic guest sessions."""

import pytest

from app.main import app
from tests.test_flow import CLOSURE, CORRECTION
from tests.test_s09_s03 import S09_B
from tests.test_session import guest, new_registry, registry  # noqa: F401


@pytest.mark.parametrize("clause, route", [("c3", "successor"), ("c9", "business")])
def test_strict_contract_approval_obeys_outbox(registry, clause, route):
    if registry.__class__.__name__ != "PgSessionRegistry":
        pytest.skip("This comparison is only for the PgStore backend")
    app.state.allow_incomplete = False
    c = guest()

    def notice(body, **extra):
        posted = c.post(
            "/api/notices", json={"pass_id": "pass-a", "body": body, **extra}
        )
        assert posted.status_code == 202, posted.text
        ack = posted.json()
        complete = c.get(ack["case_url"])
        assert complete.status_code == 200, complete.text
        return ack, complete.json()

    if clause == "c3":
        original, old = notice(CLOSURE)
        _, case = notice(CORRECTION, corrects_notice_id=original["notice_id"])
        assert old["draft_ids"]
        for old_id in old["draft_ids"]:
            stale = c.post(f"/api/drafts/{old_id}/approve")
            assert stale.status_code == 409 and stale.json()["error"] == "stale"
    else:
        _, case = notice(S09_B)
    assert case["decision"] == "ACTION" and case["routes"] == [route], case
    response = c.get(f"/api/cases/{case['case_id']}/drafts")
    assert response.status_code == 200
    (draft,) = response.json()
    assert [(q["source_id"], q["article"]) for q in draft["citations"]] == [
        ("contract:pass-a", clause)
    ]
    assert not draft["missing_info"] and c.get("/api/outbox").json() == []
    for _ in range(2):
        approved = c.post(f"/api/drafts/{draft['draft_id']}/approve")
        assert (
            approved.status_code == 200 and approved.json()["status"] == "mock_sent"
        ), approved.text
    assert [item["draft_id"] for item in c.get("/api/outbox").json()] == [
        draft["draft_id"]
    ]

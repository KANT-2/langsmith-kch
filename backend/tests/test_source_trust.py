"""소식 출처 신뢰 순서 (official → sms → community) — 커뮤니티 글만 있으면 ACTION 대신 HOLD."""

import json
from pathlib import Path

from app.schemas import Notice, SourceTrust, strongest_trust
from tests.test_flow import CLOSURE, drafts, notice

FIX = Path(__file__).parent / "fixtures"


def test_trust_rank_order():
    assert SourceTrust.OFFICIAL.rank > SourceTrust.SMS.rank > SourceTrust.COMMUNITY.rank
    assert SourceTrust.OFFICIAL.at_least(SourceTrust.SMS)
    assert not SourceTrust.COMMUNITY.at_least(SourceTrust.SMS)
    assert strongest_trust([SourceTrust.COMMUNITY, SourceTrust.OFFICIAL]) is SourceTrust.OFFICIAL
    assert strongest_trust([]) is None


def test_notice_default_is_official_for_backward_compatibility():
    data = json.loads((FIX / "notice_closure.json").read_text(encoding="utf-8"))
    n = Notice.model_validate(data)
    assert n.source_trust is SourceTrust.OFFICIAL


def test_community_only_closure_is_hold_without_draft(client):
    case = notice(client, body=CLOSURE, source_trust="community")["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["missing_notice_source"])
    assert case["draft_ids"] == [] and case["checklist"]
    assert drafts(client, case["case_id"]) == {}


def test_community_does_not_mark_seen_so_official_same_body_is_action(client):
    notice(client, body=CLOSURE, source_trust="community")
    case = notice(client, body=CLOSURE, source_trust="official")["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2
    assert "duplicate_notice" not in case["reasons"]


def test_community_does_not_invalidate_pending_official_draft(client):
    first = notice(client)["case"]
    old = drafts(client, first["case_id"])["business"]
    community = notice(client, body=CLOSURE + " 커뮤니티에서 봤어요", source_trust="community")[
        "case"
    ]
    assert community["decision"] == "HOLD"
    assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "pending_approval"
    assert app_state_relevant_notice() == notice_id_of(client, first)


def app_state_relevant_notice() -> str | None:
    from app.main import app

    return app.state.store.relevant_notice_of("pass-a")


def notice_id_of(client, case: dict) -> str:
    return case["notice_id"]


def test_sms_shared_text_is_still_action(client):
    case = notice(client, body=CLOSURE, source_trust="sms")["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2


def test_default_source_trust_unchanged(client):
    case = notice(client, body=CLOSURE)["case"]
    assert case["decision"] == "ACTION"


def test_invalid_source_trust_is_422(client):
    r = client.post(
        "/api/notices",
        json={"pass_id": "pass-a", "body": CLOSURE, "source_trust": "email"},
    )
    assert r.status_code == 422


def test_community_hold_appears_in_inbox_as_confirm(client):
    notice(client, body=CLOSURE, source_trust="community")
    items = client.get("/api/notifications").json()["items"]
    assert [(i["code"], i["kind"]) for i in items] == [("HOLD", "confirm")]

"""승인 유효기간 24시간과 복구 (EXEC-04, PM 확정).

- 최종 검증 시점(요청서 버전 created_at)부터 24시간, 서버 판정은 UTC / 화면 표시는 KST
- 만료되면 409 approval_expired, 자동 승인·자동 발송 없음, 세션 유효기간과 독립
- 복구(POST /api/drafts/{id}/reverify): 최신 계약·금액·근거·목표·사건 버전 재검증 뒤
  새 승인 버전(새 draft_id, 새 created_at)을 만든다. 이전 승인 토큰은 다시 쓸 수 없다
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.approval import service
from app.main import app
from tests.test_flow import CLOSURE, client, drafts, notice  # noqa: F401  (fixture 재사용)

APPROVED = "2026-12-22T09:00:00+09:00"


@pytest.fixture(autouse=True)
def _real_approval_clock():
    service.set_approval_clock(None)
    yield
    service.set_approval_clock(None)


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(UTC)


def _clock_at(iso: str):
    return lambda: _at(iso)


def _first_draft(c, case_id: str) -> dict:
    return drafts(c, case_id)["business"]


def test_approval_within_24h_is_allowed_and_expires_at_is_utc(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    # created_at은 KST 오프셋으로 보관된다
    assert d["created_at"].endswith("+09:00")
    created = _at(d["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=23, minutes=59)).isoformat()))
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 200, r.text
    assert len(client.get("/api/outbox").json()) == 1


def test_expired_approval_returns_409_approval_expired_without_outbox(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    created = _at(d["created_at"])
    just_over = created + timedelta(hours=24, seconds=1)
    service.set_approval_clock(_clock_at(just_over.isoformat()))
    before_case = client.get(f"/api/cases/{case['case_id']}").json()
    before_records = len(client.get("/api/records").json())
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409
    body = r.json()
    assert body["error"] == "approval_expired"
    # 만료 시각은 UTC(Z)로, 유효기간은 정책값 24시간
    assert body["expires_at"].endswith("Z")
    assert _at(body["expires_at"]) == created + timedelta(hours=24)
    assert body["ttl_seconds"] == 24 * 3600
    assert body["server_time_utc"].endswith("Z")
    assert body["recover_url"] == f"/api/drafts/{d['draft_id']}/reverify"
    assert body["draft"]["status"] == "pending_approval"  # 자동 승인하지 않는다
    assert client.get("/api/outbox").json() == []  # 자동 발송 0
    assert client.get(f"/api/cases/{case['case_id']}").json() == before_case
    assert len(client.get("/api/records").json()) == before_records  # 만료 거절만으로 쓰지 않음
    # 다시 눌러도 같다
    again = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert again.status_code == 409 and again.json()["error"] == "approval_expired"
    assert client.get("/api/outbox").json() == []


def test_approval_expiry_is_independent_of_session(client):  # noqa: F811
    """승인 시계만 24시간 넘겨도 세션은 살아 있고(다른 API 200), 승인만 만료된다."""
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    created = _at(d["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    assert client.get("/api/passes").status_code == 200  # 세션 유효기간과 별개
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "approval_expired"


def test_reverify_creates_new_approval_version_and_blocks_old_token(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    old = _first_draft(client, case["case_id"])
    created = _at(old["created_at"])
    later = created + timedelta(hours=25)
    service.set_approval_clock(_clock_at(later.isoformat()))
    res = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert res.json()["error"] == "approval_expired"

    r = client.post(f"/api/drafts/{old['draft_id']}/reverify")
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["draft_id"] != old["draft_id"]
    assert new["supersedes_draft_id"] == old["draft_id"]
    assert new["status"] == "pending_approval"
    assert new["body"] == old["body"]
    assert new["snapshot"] == old["snapshot"]
    assert new["verified_context"] is not None
    assert _at(new["created_at"]) == later  # 새 버전은 이 시점부터 새 24시간
    # 이전 요청서는 새 버전으로 바뀌었고, 이전 토큰은 다시 승인되지 않는다
    old_row = client.get(f"/api/drafts/{old['draft_id']}").json()
    assert old_row["status"] == "superseded"
    stale = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert stale.status_code == 409
    assert stale.json()["new_draft_id"] == new["draft_id"]
    assert client.get("/api/outbox").json() == []  # 복구는 자동 승인이 아니다

    # 새 토큰으로만 승인된다
    ok = client.post(f"/api/drafts/{new['draft_id']}/approve")
    assert ok.status_code == 200, ok.text
    outbox = client.get("/api/outbox").json()
    assert [o["draft_id"] for o in outbox] == [new["draft_id"]]
    # 사건의 요청서 목록도 새 버전으로 바뀐다
    case_after = client.get(f"/api/cases/{case['case_id']}").json()
    assert new["draft_id"] in case_after["draft_ids"]
    assert old["draft_id"] not in case_after["draft_ids"]


def test_reverify_requires_expired_draft(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    r = client.post(f"/api/drafts/{d['draft_id']}/reverify")
    assert r.status_code == 409 and r.json()["error"] == "approval_not_expired"
    assert r.json()["expires_at"].endswith("Z")


def test_reverify_rechecks_latest_usage_and_contract_snapshot(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    old = _first_draft(client, case["case_id"])
    created = _at(old["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    app.state.store.passes["pass-a"].usage.used_sessions = 9  # 그 사이 한 번 더 이용
    r = client.post(f"/api/drafts/{old['draft_id']}/reverify")
    assert r.status_code == 409 and r.json()["error"] == "stale"
    assert r.json()["new_draft_id"] is None and r.json()["new_case_id"] is None
    assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "invalidated"
    assert client.get("/api/outbox").json() == []
    assert len(client.get(f"/api/cases/{case['case_id']}/drafts").json()) == 2  # 새 버전 없음


def test_reverify_rechecks_confirmed_goal(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    old = _first_draft(client, case["case_id"])
    created = _at(old["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    saved = client.put("/api/passes/pass-a/preference", json={"goal": "continue_using"})
    assert saved.status_code == 200, saved.text
    r = client.post(f"/api/drafts/{old['draft_id']}/reverify")
    assert r.status_code == 409 and r.json()["error"] == "stale"
    assert any("목표" in x for x in r.json()["reverify_issues"])
    assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "invalidated"
    assert client.get("/api/outbox").json() == []


def test_reverify_rechecks_edited_body_amounts_and_facts(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    edited = client.put(f"/api/drafts/{d['draft_id']}", json={"body": "승인번호를 기입했어요."})
    assert edited.status_code == 201
    created = _at(d["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    r = client.post(f"/api/drafts/{edited.json()['draft_id']}/reverify")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    issues = r.json()["info_issues"]
    assert any("1,920,000원" in x for x in issues)
    assert any("승인번호" in x for x in issues)
    assert client.get("/api/outbox").json() == []
    # 같은 사건에 새 승인 버전이 생기지 않았다 (요청서는 원래 2건 그대로, 고친 버전만 남음)
    rows = client.get(f"/api/cases/{case['case_id']}/drafts").json()
    assert len(rows) == 2
    assert edited.json()["draft_id"] in {x["draft_id"] for x in rows}


def test_reverify_rejected_and_sent_drafts(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = _first_draft(client, case["case_id"])
    assert client.post(f"/api/drafts/{d['draft_id']}/reject").status_code == 200
    created = _at(d["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    assert client.post(f"/api/drafts/{d['draft_id']}/reverify").json()["error"] == "rejected"

    service.set_approval_clock(None)
    other = drafts(client, case["case_id"])["card_company"]
    assert client.post(f"/api/drafts/{other['draft_id']}/approve").status_code == 200
    created = _at(other["created_at"])
    service.set_approval_clock(_clock_at((created + timedelta(hours=25)).isoformat()))
    r = client.post(f"/api/drafts/{other['draft_id']}/reverify")
    assert r.status_code == 409 and r.json()["error"] == "already_sent"


def test_expired_approval_works_on_postgres_store(new_pg_store):  # noqa: F811
    """만료 판정과 복구 새 버전이 Postgres 저장소에서도 그대로다."""
    from app.approval.pg_store import PgStore
    from tests.test_flow import user

    store: PgStore = new_pg_store("s-approval-expiry")
    with store.lock:
        store.save_pass(user("pass-a"))
        case_id = store.accept_notice(
            __import__("app.schemas", fromlist=["Notice"]).Notice(
                notice_id="notice-pg-expiry",
                business_id="biz-a-yeonnam",
                channel="manual",
                received_at=datetime.now(UTC),
                body=CLOSURE,
                source_trust="official",
            ),
            "pass-a",
        )
    import asyncio

    from app.graph import notice_graph

    asyncio.run(notice_graph.run(store, case_id, "notice-pg-expiry", "pass-a", 0))
    case = store.get_case(case_id)
    d = next(x for x in store.drafts_of(case) if x.route.value == "business")
    later = d.created_at.astimezone(UTC) + timedelta(hours=25)
    service.set_approval_clock(_clock_at(later.isoformat()))
    with pytest.raises(service.DraftError) as e:
        service.approve(store, d.draft_id, allow_incomplete=True)
    assert e.value.code == "approval_expired"
    assert store.list_outbox() == []
    new = service.reverify(store, d.draft_id, allow_incomplete=True)
    assert new.draft_id != d.draft_id
    assert store.get_draft(d.draft_id).status.value == "superseded"
    with pytest.raises(service.DraftError) as e2:
        service.approve(store, d.draft_id, allow_incomplete=True)
    assert e2.value.code == "stale"
    service.approve(store, new.draft_id, allow_incomplete=True)
    assert [o.draft_id for o in store.list_outbox()] == [new.draft_id]

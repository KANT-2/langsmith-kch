"""S03 정정 및 이전 승인 무효 확인·보완 (frozen v1.4 S03 계약)."""

from app.main import app
from tests.test_flow import client, drafts, notice  # noqa: F401  (fixture 재사용)

FIX = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


def test_s03_correction_invalidates_old_approval_at_once_and_stale_check_writes_nothing(client):  # noqa: F811
    app.state.allow_incomplete = False
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    fix = notice(client, body=FIX, corrects_notice_id=first["notice_id"])["case"]
    # 유효한 최신 정정은 새 사건으로 다시 판단하고 옛 사건을 가리킨다
    assert fix["decision"] == "ACTION"
    assert fix["supersedes_case_id"] == first["case_id"]
    assert "correction_received" in fix["reasons"] and fix["routes"] == ["successor"]
    # 기존 승인은 정정이 반영되는 즉시 무효 (대기 중이던 옛 요청서 전부)
    old_rows = client.get(f"/api/cases/{first['case_id']}/drafts").json()
    assert old_rows and all(d["status"] == "invalidated" for d in old_rows)
    assert client.get("/api/outbox").json() == []
    # 옛 승인 토큰은 409 stale, 새 사건·새 요청서를 가리킨다. 이 확인만으로 어떤 쓰기도 없다
    case_before = client.get(f"/api/cases/{first['case_id']}").json()
    records_before = client.get("/api/records").json()
    r = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "stale"
    assert body["new_case_id"] == fix["case_id"]
    assert body["new_draft_id"] is None  # 새 사건의 요청서는 새 토큰으로만 승인한다
    assert body["draft"]["status"] == "invalidated"
    assert client.get("/api/outbox").json() == []
    assert client.get(f"/api/cases/{first['case_id']}").json() == case_before
    assert len(client.get("/api/records").json()) == len(records_before)
    # 새 사건의 요청서는 새 토큰으로 승인할 수 있다
    new_draft = drafts(client, fix["case_id"])["successor"]
    assert client.post(f"/api/drafts/{new_draft['draft_id']}/approve").status_code == 200

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def post(**body):
    return client.post("/api/sample/events", json=body).json()


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_action_then_duplicate_is_silent():
    assert post(event_id="e1", version=1, content="마감 12/20")["decision"] == "ACTION"
    assert post(event_id="e1", version=1, content="마감 12/20")["decision"] == "SILENT"


def test_new_version_is_processed_and_old_version_rejected():
    post(event_id="e2", version=1, content="마감 12/20")
    assert post(event_id="e2", version=2, content="마감 12/18")["decision"] == "ACTION"
    assert post(event_id="e2", version=1, content="마감 12/20")["decision"] == "SILENT"


def test_missing_evidence_is_hold():
    assert post(event_id="e3", content="")["decision"] == "HOLD"


def test_personalization_already_done_is_silent():
    r = post(user_id="u-done", event_id="e4", content="마감 12/18", already_done=True)
    assert r["decision"] == "SILENT"


def test_new_version_after_duplicate_is_not_stale_silent():
    # 회귀: 중복으로 SILENT가 한 번 나온 뒤 새 버전이 오면 이전 판단이 남아 있으면 안 된다
    post(event_id="e5", version=1, content="마감 12/20")
    assert post(event_id="e5", version=1, content="마감 12/20")["decision"] == "SILENT"
    assert post(event_id="e5", version=2, content="마감 12/18")["decision"] == "ACTION"


def test_new_version_after_done_silent_is_reevaluated():
    # 회귀: '이미 완료'로 SILENT였던 사건도 새 버전에서는 다시 판단해야 한다
    r = post(event_id="e6", version=1, content="마감 12/20", already_done=True)
    assert r["decision"] == "SILENT"
    assert post(event_id="e6", version=2, content="마감 12/18")["decision"] == "ACTION"


def test_new_version_after_hold_is_reevaluated():
    assert post(event_id="e7", version=1, content="")["decision"] == "HOLD"
    assert post(event_id="e7", version=2, content="마감 12/18")["decision"] == "ACTION"

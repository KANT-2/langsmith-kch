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

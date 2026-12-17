from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_sample_endpoint_is_removed():
    """점유표 #3: 세팅 확인용 샘플은 배포에 섞이지 않게 삭제."""
    assert client.post("/api/sample/events", json={"event_id": "e1"}).status_code == 404
    assert not any(getattr(r, "path", "").startswith("/api/sample") for r in app.routes)

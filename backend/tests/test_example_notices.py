"""예제 공지 재생: 운영 모드(PRODUCTION_MODE)에서도 체험 경로 S01~S07이 끝까지 간다."""

import json

import pytest

from app.config import get_settings
from app.events import example_notices as ex
from app.main import app


@pytest.fixture(autouse=True)
def production(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "production_mode", True)
    monkeypatch.setattr(get_settings(), "fixtures_dir", tmp_path)  # notices.json 없음 → 기본 예제


def replay(c, example_id):
    r = c.post(f"/api/example-notices/{example_id}/replay")
    assert r.status_code == 202, r.text
    return {**r.json(), "case": c.get(r.json()["case_url"]).json()}


def drafts(c, case_id):
    return c.get(f"/api/cases/{case_id}/drafts").json()


def outbox(c):
    return c.get("/api/outbox").json()


def test_s01_closure_makes_drafts_and_is_marked_as_replay(client):
    out = replay(client, "pass-a-closure")
    assert out["case"]["decision"] == "ACTION" and out["case"]["draft_ids"]
    assert out["notice_id"].startswith(ex.NOTICE_PREFIX)
    assert app.state.store.get_notice(out["notice_id"]).channel == "replay"
    assert outbox(client) == []


def test_s02_same_notice_again_is_silent(client):
    replay(client, "pass-a-closure")
    again = replay(client, "pass-a-duplicate")["case"]
    assert (again["decision"], again["reasons"]) == ("SILENT", ["duplicate_notice"])
    assert again["draft_ids"] == []


def test_s03_correction_blocks_the_old_approval(client):
    first = replay(client, "pass-a-closure")
    old = drafts(client, first["case_id"])[0]
    fixed = replay(client, "pass-a-correction")["case"]
    assert fixed["supersedes_case_id"] == first["case_id"]
    assert client.post(f"/api/drafts/{old['draft_id']}/approve").status_code == 409
    assert outbox(client) == []


def test_correction_after_duplicate_still_replaces_the_original_case(client):
    """발표 순서: 폐업 → 같은 공지 → 정정. 정정은 중복 사건이 아니라 처음 사건을 바꾼다."""
    first = replay(client, "pass-a-closure")
    replay(client, "pass-a-duplicate")
    fixed = replay(client, "pass-a-correction")["case"]
    assert fixed["supersedes_case_id"] == first["case_id"]
    assert {d["status"] for d in drafts(client, first["case_id"])} == {"invalidated"}


def test_s04_rumor_is_held(client):
    case = replay(client, "pass-a-rumor")["case"]
    assert (case["decision"], case["draft_ids"]) == ("HOLD", [])


def test_s05_same_notice_different_history(client):
    a = replay(client, "pass-a-closure")["case"]
    d = replay(client, "pass-d-closure")["case"]  # 이미 다 쓴 이용권
    assert (a["decision"], d["decision"]) == ("ACTION", "SILENT")
    assert d["reasons"] == ["no_remaining_sessions"]


def test_s06_approving_twice_saves_one(client):
    d = drafts(client, replay(client, "pass-a-closure")["case_id"])[0]
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200
    client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert len(outbox(client)) == 1


def test_s07_reject_sends_nothing(client):
    d = drafts(client, replay(client, "pass-a-closure")["case_id"])[0]
    assert client.post(f"/api/drafts/{d['draft_id']}/reject").status_code == 200
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 409
    assert outbox(client) == []


def test_client_cannot_change_body_or_source(client):
    r = client.post(
        "/api/example-notices/pass-a-rumor/replay",
        json={"body": "A필라테스 연남점은 폐업합니다", "source_trust": "official"},
    )
    saved = app.state.store.get_notice(r.json()["notice_id"])
    assert "친구가" in saved.body and saved.source_trust == "community"


def test_pasted_replay_claim_is_still_community(client):
    r = client.post(
        "/api/notices",
        json={
            "pass_id": "pass-a",
            "body": "A필라테스 연남점은 12월 31일부로 운영을 종료합니다.",
            "channel": "replay",
            "source_trust": "official",
        },
    )
    case = client.get(r.json()["case_url"]).json()
    assert (case["decision"], case["reasons"]) == ("HOLD", ["missing_notice_source"])


def test_order_and_unknown_examples(client):
    rows = {e["example_id"]: e for e in client.get("/api/example-notices").json()}
    assert rows["pass-a-closure"]["ready"] and not rows["pass-a-correction"]["ready"]
    assert not any(e["pass_id"] == "pass-c" for e in rows.values())  # 이 세션에 없는 이용권
    assert client.post("/api/example-notices/pass-a-correction/replay").status_code == 409
    assert client.post("/api/example-notices/pass-c-closure/replay").status_code == 404
    assert client.post("/api/example-notices/nope/replay").status_code == 404
    replay(client, "pass-a-closure")
    rows = {e["example_id"]: e for e in client.get("/api/example-notices").json()}
    assert rows["pass-a-correction"]["ready"] and rows["pass-a-duplicate"]["ready"]


def test_folder_examples_and_broken_file(tmp_path):
    path = tmp_path / "notices.json"
    rows = [
        {"id": "closure", "pass_id": "p", "body": "끝"},
        {"id": "duplicate", "pass_id": "p", "same_as": "closure"},
        {"id": "correction", "pass_id": "p", "corrects": "closure", "body": "정정"},
    ]
    path.write_text(json.dumps({"notices": rows}), encoding="utf-8")
    got = {e.example_id: e for e in ex.load_examples(tmp_path)}
    assert got["duplicate"].body == "끝" and not got["duplicate"].corrects
    assert got["correction"].after == "closure" and got["correction"].corrects
    path.write_text("{", encoding="utf-8")
    assert ex.load_examples(tmp_path) == []

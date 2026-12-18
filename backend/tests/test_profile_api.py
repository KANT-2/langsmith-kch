"""이름 설정 (기획안 v1.5 프로필 계약)."""

import pytest


def _patch(client, name, version):
    return client.patch("/api/profile", json={"display_name": name, "expected_version": version})


def test_first_get_is_unset(client):
    assert client.get("/api/profile").json() == {"display_name": None, "profile_version": 0}


def test_set_change_delete_keeps_version(client):
    r = _patch(client, "  민지 ", 0)
    assert r.status_code == 200 and r.json() == {"display_name": "민지", "profile_version": 1}
    assert _patch(client, "지수", 1).json()["profile_version"] == 2
    assert client.get("/api/profile").json() == {"display_name": "지수", "profile_version": 2}
    assert _patch(client, None, 2).json() == {"display_name": None, "profile_version": 3}


def test_stale_version_409_with_latest(client):
    _patch(client, "민지", 0)
    r = _patch(client, "다른 이름", 0)
    assert r.status_code == 409 and r.json()["error"] == "stale"
    assert r.json()["latest"] == {"display_name": "민지", "profile_version": 1}
    assert client.get("/api/profile").json()["display_name"] == "민지"


@pytest.mark.parametrize("bad", ["", "   ", "가" * 21, "민\x00지", "민\u200b지", "씨 발"])
def test_invalid_name_422(client, bad):
    r = _patch(client, bad, 0)
    assert r.status_code == 422 and r.json()["error"] == "invalid_name"
    assert client.get("/api/profile").json()["profile_version"] == 0


def test_twenty_chars_ok(client):
    assert _patch(client, "가" * 20, 0).status_code == 200

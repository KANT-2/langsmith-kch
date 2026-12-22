"""차용 선호 버전 충돌(UI-02) — 오래된 화면의 저장은 409이고 선호는 바뀌지 않는다."""

from tests.test_loans_api import _loan as _created


def _pref(client, lid, **body):
    return client.put(f"/api/loans/{lid}/preference", json=body)


def test_stale_version_is_409_and_profile_unchanged(client):
    lid = _created(client)["loan"]["loan_id"]
    first = _pref(client, lid, reminder="d3", tone="warm", expected_version=0)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1
    # 다른 탭이 version 1을 읽고 먼저 바꿈 → version 2
    second = _pref(client, lid, reminder="d3", tone="plain", expected_version=1)
    assert second.status_code == 200 and second.json()["version"] == 2
    # 처음 탭은 아직 version 1을 들고 저장 → 거절, 덮어쓰지 않음
    stale = _pref(client, lid, reminder="d3", tone="warm", expected_version=1)
    assert stale.status_code == 409
    assert stale.json()["error"] == "version_conflict"
    view = client.get(f"/api/loans/{lid}").json()
    assert view["preference"]["tone"] == "plain" and view["preference"]["version"] == 2


def test_without_expected_version_saves_as_before(client):
    lid = _created(client)["loan"]["loan_id"]
    assert _pref(client, lid, reminder="d0").status_code == 200
    r = _pref(client, lid, reminder="off")
    assert r.status_code == 200 and r.json()["reminder"] == "off"


def test_negative_expected_version_rejected(client):
    lid = _created(client)["loan"]["loan_id"]
    assert _pref(client, lid, reminder="d3", expected_version=-1).status_code == 422

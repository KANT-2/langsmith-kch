"""추가 지원 검증 (12/21 나경님 재분배): 프로필 이름 동기화 · 스케줄러 인증 · 알림 중복.

이름: /api/profile(화면 인사)과 /api/personal/profile(PersonalProfile)이 같은 이름을 보여야 한다.
이름은 화면 인사(·음성 브리핑 인사)에만 쓰고 요청서·알림·처리 기록에 넣지 않는다.
스케줄러: 토큰 검증, https 배포에서 토큰 없으면 503, 하루 여러 번 돌려도 같은 알림은 하나.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.main import app
from app.scheduler import tick
from tests.test_flow import notice
from tests.test_scheduler_tick import _loan as _store_loan
from tests.test_scheduler_tick import _store

KST = ZoneInfo("Asia/Seoul")
NAME = "민지"


def _legacy(client):
    return client.get("/api/profile").json()


def _personal(client):
    return client.get("/api/personal/profile").json()


def _set_legacy(client, name):
    v = _legacy(client)["profile_version"]
    r = client.patch("/api/profile", json={"display_name": name, "expected_version": v})
    assert r.status_code == 200, r.text
    return r.json()


# ── 이름 동기화 ───────────────────────────────────────────────


def test_name_set_on_screen_api_shows_in_personal_profile(client):
    _set_legacy(client, NAME)
    assert _personal(client)["display_name"] == NAME
    _set_legacy(client, None)  # 삭제
    assert _legacy(client)["display_name"] is None
    assert _personal(client)["display_name"] is None


def test_name_set_on_personal_api_shows_on_screen_api(client):
    before = _legacy(client)["profile_version"]
    r = client.patch("/api/personal/profile", json={"display_name": f"  {NAME} "})
    assert r.status_code == 200, r.text
    got = _legacy(client)
    assert got["display_name"] == NAME  # 앞뒤 공백 정리
    assert got["profile_version"] > before  # 화면의 낙관적 버전도 바뀐다


def test_other_personal_fields_keep_name_and_screen_version(client):
    _set_legacy(client, NAME)
    v = _legacy(client)["profile_version"]
    r = client.patch(
        "/api/personal/profile",
        json={"quiet_hours": {"enabled": True, "start": "22:00", "end": "08:00"}},
    )
    assert r.status_code == 200, r.text
    assert _legacy(client) == {"display_name": NAME, "profile_version": v}
    assert _personal(client)["display_name"] == NAME


def test_stale_screen_patch_writes_nothing(client):
    _set_legacy(client, NAME)
    pv = _personal(client)["profile_version"]
    r = client.patch("/api/profile", json={"display_name": "다른이름", "expected_version": 0})
    assert r.status_code == 409 and r.json()["latest"]["display_name"] == NAME
    assert _personal(client)["display_name"] == NAME
    assert _personal(client)["profile_version"] == pv


def test_stale_personal_patch_writes_nothing(client):
    _set_legacy(client, NAME)
    lv = _legacy(client)["profile_version"]
    r = client.patch(
        "/api/personal/profile", json={"display_name": "다른이름", "expected_version": 0}
    )
    assert r.status_code == 409
    assert _legacy(client) == {"display_name": NAME, "profile_version": lv}


@pytest.mark.parametrize("bad", ["", "   ", "가" * 21, "ㅅㅂ", "a\u200bb"])
def test_both_apis_reject_the_same_bad_names(client, bad):
    _set_legacy(client, NAME)
    a = client.patch(
        "/api/profile",
        json={"display_name": bad, "expected_version": _legacy(client)["profile_version"]},
    )
    b = client.patch("/api/personal/profile", json={"display_name": bad})
    assert (a.status_code, b.status_code) == (422, 422)
    assert _legacy(client)["display_name"] == NAME == _personal(client)["display_name"]


def test_name_never_leaks_into_drafts_notifications_or_records(client):
    _set_legacy(client, NAME)
    k = notice(client)
    cid = k["case_id"]
    drafts = client.get(f"/api/cases/{cid}/drafts").json()
    assert drafts, "공지 흐름에서 요청서가 만들어져야 비교가 된다"
    texts = [d.get("body", "") + d.get("title", "") for d in drafts]
    texts += [
        i.get("title", "") + i.get("body", "")
        for i in client.get("/api/notifications").json()["items"]
    ]
    texts += [r["message"] for r in client.get("/api/records").json()]
    assert all(NAME not in t for t in texts)


# ── 스케줄러 인증 · 알림 중복 ─────────────────────────────────


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"X-Internal-Tick-Token": ""}, 401),
        ({"X-Internal-Tick-Token": "secret-token "}, 401),  # 공백 붙은 값
        ({"X-Internal-Tick-Token": "SECRET-TOKEN"}, 401),  # 대소문자
        ({"X-Internal-Tick-Token": "wrong", "INTERNAL_TICK_TOKEN": "secret-token"}, 401),
        ({"INTERNAL_TICK_TOKEN": "secret-token"}, 200),
        ({"X-Internal-Tick-Token": "secret-token"}, 200),
    ],
)
def test_internal_tick_token_edge_cases(client, headers, status):
    prev = app.state.internal_tick_token
    app.state.internal_tick_token = "secret-token"
    try:
        r = client.post("/api/internal/tick", json={}, headers=headers)
        assert r.status_code == status, r.text
    finally:
        app.state.internal_tick_token = prev


def test_internal_tick_rejects_unknown_fields_before_running(client):
    prev = app.state.internal_tick_token
    app.state.internal_tick_token = ""
    try:
        r = client.post("/api/internal/tick", json={"as_of": "2027-01-22T09:00:00", "x": 1})
        assert r.status_code == 422
    finally:
        app.state.internal_tick_token = prev


def test_hourly_ticks_same_day_make_each_notification_once():
    store = _store()
    _store_loan(store, reminder="d3")
    start = datetime(2027, 1, 22, 0, 30, tzinfo=KST)  # D-3 하루 동안 매시간
    for h in range(24):
        tick.tick_store(store, as_of=start + timedelta(hours=h))
    for d in range(1, 5):  # 이어서 D0 지나서까지 하루 한 번
        tick.tick_store(store, as_of=start + timedelta(days=d, hours=9))
    notes = [body for _, _, body in store.list_docs("notification")]
    keys = [(n.get("code"), n.get("source_event_id")) for n in notes]
    # D-3만 켠 약속: D-3 알림(N36)이 실제로 하나 만들어지고, 당일(N37)은 없어야 한다
    assert [k[0] for k in keys].count("N36") == 1 and "N37" not in {k[0] for k in keys}, keys
    assert len(keys) == len(set(keys)), keys
    events = [d for d, _, _ in store.list_docs("events")]
    assert len(events) == len(set(events))


def test_old_conflicting_name_data_is_shown_consistently(client):
    """기존 데이터 충돌: 화면 이름 문서와 PersonalProfile 본문 이름이 달라도 두 API는 같은 값."""
    from tests.test_refund_wave3 import _store as app_store

    _set_legacy(client, NAME)
    store = app_store()
    version, body = store.get_doc("personal_profile", "me") or (None, None)
    if body is None:
        pytest.skip("PersonalProfile 문서 이름이 다름")
    store.put_doc("personal_profile", "me", {**body, "display_name": "옛이름"})
    assert _legacy(client)["display_name"] == _personal(client)["display_name"]

"""알림 조용한 시간(21–09) · 일반 알림 하루 1번 제한 (위험 알림 예외)."""

import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.notifications import policy
from app.schemas import PersonalProfile, Preference, QuietHours
from tests.test_flow import notice

KST = ZoneInfo("Asia/Seoul")
FIX = Path(__file__).parent / "fixtures"


def at(day: str, hour: int, minute: int = 0, tz=KST) -> datetime:
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour, minute, tzinfo=tz)


# ── 조용한 시간 ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("hour", "minute", "quiet"),
    [
        (20, 59, False),
        (21, 0, True),
        (22, 40, True),
        (23, 59, True),
        (0, 0, True),
        (2, 15, True),
        (8, 59, True),
        (9, 0, False),
        (12, 0, False),
    ],
)
def test_default_quiet_hours_are_21_to_09(hour, minute, quiet):
    q = QuietHours()
    assert (q.start, q.end) == (time(21, 0), time(9, 0))
    assert policy.in_quiet_hours(at("2026-12-21", hour, minute), q) is quiet


def test_quiet_hours_use_korean_time():
    # UTC 12:00 = KST 21:00
    utc = datetime(2026, 12, 21, 12, 0, tzinfo=ZoneInfo("UTC"))
    assert policy.in_quiet_hours(utc, QuietHours())


def test_disabled_quiet_hours_never_quiet():
    q = QuietHours(enabled=False)
    assert policy.in_quiet_hours(at("2026-12-21", 23), q) is False


def test_quiet_hours_defer_to_next_morning_9():
    q = QuietHours()
    assert policy.quiet_hours_end(at("2026-12-21", 22, 40), q) == at("2026-12-22", 9)
    assert policy.quiet_hours_end(at("2026-12-22", 2, 15), q) == at("2026-12-22", 9)
    assert policy.quiet_hours_end(at("2026-12-22", 9), q) == at("2026-12-22", 9)


def test_quiet_hours_schema_validates():
    with pytest.raises(ValidationError):
        QuietHours(start=time(9), end=time(9))
    q = QuietHours(start=time(22), end=time(8))
    assert q.start > q.end
    assert QuietHours.model_validate_json(q.model_dump_json()) == q


def test_timezone_naive_datetime_rejected():
    with pytest.raises(ValueError):
        policy.in_quiet_hours(datetime(2026, 12, 21, 22), QuietHours())


# ── 발송 계획: 하루 1번 · 위험 알림 예외 ────────────────────────────


def _items():
    return [
        {"notification_id": "n-risk", "code": "N20", "kind": "action"},
        {"notification_id": "n-gen-1", "code": "HOLD", "kind": "confirm"},
        {"notification_id": "n-gen-2", "code": "N36", "kind": "action"},
    ]


def test_classification_risk_only_for_n20():
    assert policy.notification_class({"code": "N20"}) is policy.NotificationClass.RISK
    assert policy.notification_class({"code": "HOLD"}) is policy.NotificationClass.GENERAL
    assert policy.notification_class({"code": "N36"}) is policy.NotificationClass.GENERAL


def test_night_general_is_held_but_risk_is_delivered():
    plans = policy.plan_delivery(_items(), at("2026-12-21", 22, 40))
    by_id = {p.notification_id: p for p in plans}
    assert by_id["n-risk"].deliver and by_id["n-risk"].reason == "risk_exempt"
    assert not by_id["n-gen-1"].deliver and by_id["n-gen-1"].reason == "quiet_hours"
    assert by_id["n-gen-1"].defer_until == at("2026-12-22", 9)


def test_daytime_general_one_per_day_then_held():
    plans = policy.plan_delivery(_items(), at("2026-12-22", 10))
    by_id = {p.notification_id: p for p in plans}
    delivered_gen = [
        p for p in plans if p.classification is policy.NotificationClass.GENERAL and p.deliver
    ]
    held_gen = [
        p for p in plans if p.classification is policy.NotificationClass.GENERAL and not p.deliver
    ]
    assert len(delivered_gen) == 1 and delivered_gen[0].reason == "ok"
    assert len(held_gen) == 1 and held_gen[0].reason == "daily_limit"
    assert held_gen[0].defer_until == at("2026-12-23", 9)
    assert by_id["n-risk"].deliver  # 위험 알림은 한도와 상관없이


def test_risk_also_delivered_when_daily_limit_already_used():
    plans = policy.plan_delivery(_items(), at("2026-12-22", 10), sent_general_today=1)
    by_id = {p.notification_id: p for p in plans}
    assert by_id["n-risk"].deliver and by_id["n-risk"].reason == "risk_exempt"
    assert not by_id["n-gen-1"].deliver and by_id["n-gen-1"].reason == "daily_limit"


def test_zero_daily_limit_holds_all_general():
    plans = policy.plan_delivery(_items(), at("2026-12-22", 10), quiet=QuietHours(), daily_limit=0)
    general = [p for p in plans if p.classification is policy.NotificationClass.GENERAL]
    assert all(not p.deliver and p.reason == "daily_limit" for p in general)


def test_custom_quiet_hours_and_limit():
    q = QuietHours(start=time(22), end=time(8))
    plans = policy.plan_delivery(_items()[:2], at("2026-12-22", 21, 30), quiet=q, daily_limit=2)
    # 21:30은 22–08 조용한 시간 밖 → 일반 알림 허용
    assert all(p.deliver for p in plans)


# ── Profile / Preference 설정 ──────────────────────────────────────


def test_profile_defaults_and_fixture_round_trip():
    data = json.loads((FIX / "profile_user_a.json").read_text(encoding="utf-8"))
    p = PersonalProfile.model_validate(data)
    assert p.quiet_hours == QuietHours()
    assert p.daily_notification_limit == 1
    assert PersonalProfile.model_validate_json(p.model_dump_json()) == p


def test_preference_quiet_hours_overrides_profile():
    profile = PersonalProfile(
        owner_id="user-a",
        profile_version=1,
        quiet_hours=QuietHours(start=time(22), end=time(8)),
        daily_notification_limit=3,
        updated_at="2026-12-16T09:00:00+09:00",
    )
    plain = Preference.model_validate(
        {
            "ref": {"kind": "pass", "ref_id": "pass-a", "owner_id": "user-a"},
            "version": 1,
            "updated_at": "2026-12-16T09:00:00+09:00",
        }
    )
    assert policy.effective_quiet_hours(profile, plain) == QuietHours(start=time(22), end=time(8))
    assert policy.effective_daily_limit(profile) == 3
    custom = plain.model_copy(update={"quiet_hours": QuietHours(start=time(23), end=time(7))})
    assert policy.effective_quiet_hours(profile, custom) == QuietHours(start=time(23), end=time(7))
    assert policy.effective_quiet_hours() == QuietHours()
    assert policy.effective_daily_limit() == 1


# ── API: 설정 · dispatch ───────────────────────────────────────────


def _dispatch(client, at_iso: str, commit: bool = True) -> dict:
    r = client.post("/api/notifications/dispatch", json={"at": at_iso, "commit": commit})
    assert r.status_code == 200, r.text
    return r.json()


def _risk_and_general(client):
    # 위험(N20): 공식 운영 종료 공지 / 일반(HOLD): 커뮤니티 글만 있어 보류
    notice(client)
    notice(
        client,
        body="B필라테스 휴업한대요",
        pass_id="pass-b",
        source_trust="community",
    )
    codes = {i["code"] for i in client.get("/api/notifications").json()["items"]}
    assert codes == {"N20", "N24"}  # 확인 필요(HOLD)는 알림 카탈로그 N24


def test_api_dispatch_night_delivers_risk_holds_general(client):
    _risk_and_general(client)
    out = _dispatch(client, "2026-12-21T22:40:00+09:00")
    assert [d["code"] for d in out["delivered"]] == ["N20"]
    assert out["delivered"][0]["classification"] == "risk"
    [held] = out["held"]
    assert held["code"] == "N24" and held["reason"] == "quiet_hours"
    assert held["defer_until"] == "2026-12-22T09:00:00+09:00"


def test_api_dispatch_morning_delivers_general_once_per_day(client):
    _risk_and_general(client)
    morning = _dispatch(client, "2026-12-22T09:00:00+09:00")
    general = [d for d in morning["delivered"] if d["classification"] == "general"]
    assert len(general) == 1 and general[0]["reason"] == "ok"
    assert morning["sent_general_after"] == 1  # 커밋 후 실제 발송 수

    # 같은 알림은 같은 날에도 다음 날에도 다시 보내지 않는다 (already_sent로만 남는다)
    again = _dispatch(client, "2026-12-22T10:00:00+09:00")
    assert again["sent_general_today"] == 1 and again["sent_general_after"] == 1
    assert again["delivered"] == []
    assert {h["reason"] for h in again["held"]} <= {"already_sent"}
    tomorrow = _dispatch(client, "2026-12-23T10:00:00+09:00")
    assert tomorrow["sent_general_today"] == 0 and tomorrow["sent_general_after"] == 0
    assert tomorrow["delivered"] == []
    assert {h["reason"] for h in tomorrow["held"]} <= {"already_sent"}


def test_api_dispatch_commit_false_does_not_count(client):
    _risk_and_general(client)
    preview = _dispatch(client, "2026-12-22T10:00:00+09:00", commit=False)
    assert any(d["classification"] == "general" for d in preview["delivered"])
    real = _dispatch(client, "2026-12-22T10:00:00+09:00", commit=True)
    assert any(d["classification"] == "general" for d in real["delivered"])


def test_api_settings_default_and_update(client):
    got = client.get("/api/notifications/settings").json()
    assert got["daily_notification_limit"] == 1
    assert got["quiet_hours"]["start"].startswith("21:00")
    assert got["quiet_hours"]["end"].startswith("09:00")

    r = client.put(
        "/api/notifications/settings",
        json={
            "quiet_hours": {"enabled": True, "start": "22:00", "end": "08:00"},
            "daily_notification_limit": 2,
        },
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/notifications/settings").json() == r.json()
    assert r.json()["daily_notification_limit"] == 2

    bad = client.put(
        "/api/notifications/settings",
        json={"quiet_hours": {"start": "09:00", "end": "09:30"}, "daily_notification_limit": 1},
    )
    assert bad.status_code == 200  # 서로 다른 시각은 괜찮다
    same = client.put(
        "/api/notifications/settings",
        json={"quiet_hours": {"start": "09:00", "end": "09:00"}},
    )
    assert same.status_code == 422
    extra = client.put(
        "/api/notifications/settings",
        json={"quiet_hours": {}, "daily_notification_limit": 1, "typo": 1},
    )
    assert extra.status_code == 422


def test_api_custom_settings_apply_to_dispatch(client):
    client.put(
        "/api/notifications/settings",
        json={
            "quiet_hours": {"enabled": True, "start": "22:00", "end": "08:00"},
            "daily_notification_limit": 1,
        },
    )
    _risk_and_general(client)
    # 21:30은 22–08 밖 → 일반 알림 나감
    out = _dispatch(client, "2026-12-22T21:30:00+09:00", commit=False)
    assert any(d["classification"] == "general" for d in out["delivered"])
    # 22:30은 조용한 시간 → 보류
    late = _dispatch(client, "2026-12-22T22:30:00+09:00")
    assert late["held"] and all(h["reason"] == "quiet_hours" for h in late["held"])


def test_api_dispatch_empty_store(client):
    out = _dispatch(client, "2026-12-22T10:00:00+09:00")
    assert out["delivered"] == [] and out["held"] == []

"""알림 발송 정책 — 조용한 시간 · 일일 한도 · 위험 예외 · 최소 간격 · 유예 큐 (Wave 3 / 09).

규칙 (떼돈_v1.5_PM반영.html · 알림 정책)
- 조용한 시간(기본 21:00~09:00, QuietHours): 일반 알림은 보내지 않고 조용한 시간이 끝나는
  아침 9시(브리핑)로 미룬다. 밤사이 소식은 아침에 최신 상태로 다시 판단한다
- 일반 알림은 하루 daily_notification_limit 번까지만 (PersonalProfile, 기본 1)
- 위험 알림(risk: 운영 종료 N20 · 환불 신청 기한 N19 · 환불 예정일 확인 N28)은 조용한 시간과
  일일 한도의 예외다
- 설정 우선순위: 약속 선호(pass_pref.quiet_hours) → PersonalProfile(조용한 시간·일일 한도)
  → 기존 notif_settings 문서 → 기본값. Wave 1의 PersonalProfile/pass_pref를 먼저 본다
- 최소 간격: 같은 코드·같은 대상을 카탈로그 min_interval_days 안에 또 보내지 않는다
  (예: N09 기한 임박은 7일 간격). 같은 알림을 같은 날 두 번 보내지 않는다
- 유예·스누즈 영속 큐: 보내지 못한 이유(quiet_hours/daily_limit)나 사용자가 고른
  user_snooze(기본 7일)를 notif_defer 문서에 남긴다. defer_until이 지나면 다시 후보가 된다
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.notifications import catalog as cat
from app.schemas.personal import PersonalProfile, Preference, QuietHours

KST = ZoneInfo("Asia/Seoul")
DEFAULT_DAILY_LIMIT = 1
DEFAULT_SNOOZE_DAYS = 7
# 위험 알림 코드: 카탈로그의 classification=risk와 같은 목록
RISK_CODES = cat.RISK_CODES
NotificationClass = cat.Classification


@dataclass(frozen=True)
class DeliveryPlan:
    """알림 1건의 발송 판단."""

    notification_id: str
    classification: NotificationClass
    deliver: bool
    reason: str
    # ok | risk_exempt | quiet_hours | daily_limit | user_snooze | min_interval | already_sent
    defer_until: datetime | None = None  # 보류면 다시 볼 시각 (KST)
    code: str = ""
    min_interval_days: int = 0


def notification_class(item: dict) -> NotificationClass:
    """알림 항목(dict)의 위험/일반 구분 (카탈로그 분류)."""
    if item.get("classification") in ("risk", "general"):
        return NotificationClass(item["classification"])
    return NotificationClass.RISK if item.get("code") in RISK_CODES else NotificationClass.GENERAL


def _quiet(value: QuietHours | dict | None) -> QuietHours | None:
    if value is None:
        return None
    if isinstance(value, QuietHours):
        return value
    try:
        return QuietHours.model_validate(value)
    except Exception:
        return None


def effective_quiet_hours(
    profile: PersonalProfile | None = None, pref: Preference | None = None
) -> QuietHours:
    """약속 선호(Preference)가 있으면 그것을, 없으면 프로필 설정(기본 21–09)을 쓴다."""
    if pref is not None and pref.quiet_hours is not None:
        return pref.quiet_hours
    if profile is not None:
        return profile.quiet_hours
    return QuietHours()


def effective_daily_limit(profile: PersonalProfile | None = None) -> int:
    return profile.daily_notification_limit if profile is not None else DEFAULT_DAILY_LIMIT


def in_quiet_hours(at: datetime, quiet: QuietHours) -> bool:
    """at(KST 기준)이 조용한 시간 안인가. start > end면 자정을 넘는 구간."""
    if not quiet.enabled:
        return False
    if at.tzinfo is None:
        raise ValueError("at은 시간대가 있어야 함")
    t = at.astimezone(KST).time().replace(tzinfo=None)
    if quiet.start < quiet.end:
        return quiet.start <= t < quiet.end
    return t >= quiet.start or t < quiet.end


def quiet_hours_end(at: datetime, quiet: QuietHours) -> datetime:
    """at이 조용한 시간이면 그 시간이 끝나는 다음 시각(보통 아침 9시). 아니면 at 그대로."""
    local = at.astimezone(KST)
    if not in_quiet_hours(local, quiet):
        return local
    end = local.replace(hour=quiet.end.hour, minute=quiet.end.minute, second=0, microsecond=0)
    if end <= local:
        end += timedelta(days=1)
    return end


def next_briefing(at: datetime, quiet: QuietHours) -> datetime:
    """다음 아침 브리핑 시각(조용한 시간 끝). 일일 한도에 걸린 알림을 다시 볼 때."""
    local = at.astimezone(KST)
    end = local.replace(hour=quiet.end.hour, minute=quiet.end.minute, second=0, microsecond=0)
    if end <= local:
        end += timedelta(days=1)
    return end


def next_quiet_start(at: datetime, quiet: QuietHours) -> datetime:
    """다음 조용한 시간 시작(예: 21:00). quiet_hours 사유로 수동 유예할 때 쓴다."""
    local = at.astimezone(KST)
    start = local.replace(hour=quiet.start.hour, minute=quiet.start.minute, second=0, microsecond=0)
    if start <= local:
        start += timedelta(days=1)
    return start


def snooze_until(at: datetime, *, days: int = DEFAULT_SNOOZE_DAYS) -> datetime:
    """사용자 스누즈(나중에) 종료 시각. 기본 7일 뒤 같은 시각."""
    return at + timedelta(days=days)


def plan_delivery(
    items: list[dict],
    at: datetime,
    *,
    quiet: QuietHours | None = None,
    sent_general_today: int = 0,
    daily_limit: int = DEFAULT_DAILY_LIMIT,
    quiet_by_id: dict[str, QuietHours] | None = None,
    limit_by_id: dict[str, int] | None = None,
    active_deferrals: dict[str, dict] | None = None,
    was_delivered_today: set[str] | None = None,
    last_delivered_at: dict[tuple[str, str], datetime] | None = None,
    ever_delivered: set[str] | None = None,
) -> list[DeliveryPlan]:
    """알림 목록을 at 시각 기준으로 보낼지 말지 정한다 (보내는 순서대로).

    - active_deferrals: 지금 유예 중인 큐 항목 (notification_id → entry)
    - was_delivered_today: 오늘 이미 보낸 notification_id
    - last_delivered_at: (code, target_key) → 마지막 발송 시각 (최소 간격 계산)
    - ever_delivered: 어느 날이든 이미 보낸 notification_id. 같은 알림은 다시 보내지 않는다
      (#49 동일 알림 중복 발송 방지). 최소 간격 판단 뒤에 본다
    """
    quiet = quiet or QuietHours()
    if at.tzinfo is None:
        raise ValueError("at은 시간대가 있어야 함")
    quiet_by_id = quiet_by_id or {}
    limit_by_id = limit_by_id or {}
    active_deferrals = active_deferrals or {}
    was_delivered_today = was_delivered_today or set()
    last_delivered_at = last_delivered_at or {}
    ever_delivered = ever_delivered or set()
    general_used = sent_general_today
    plans: list[DeliveryPlan] = []
    for item in items:
        cls = notification_class(item)
        nid = str(item.get("notification_id", ""))
        code = str(item.get("code", ""))
        q = quiet_by_id.get(nid, quiet)
        limit = limit_by_id.get(nid, daily_limit)
        interval = cat.min_interval_for(code)

        deferred = active_deferrals.get(nid)
        if deferred is not None:
            until = _parse_dt(deferred.get("defer_until"))
            reason = str(deferred.get("reason", "user_snooze"))
            if until is not None and until > at:
                plans.append(DeliveryPlan(nid, cls, False, reason, until, code, interval))
                continue

        if nid in was_delivered_today:
            plans.append(DeliveryPlan(nid, cls, False, "already_sent", None, code, interval))
            continue

        if interval > 0 and last_delivered_at:
            tkey = _target_key(item.get("target"))
            last = last_delivered_at.get((code, tkey))
            if last is not None and at < last + timedelta(days=interval):
                plans.append(
                    DeliveryPlan(
                        nid,
                        cls,
                        False,
                        "min_interval",
                        last + timedelta(days=interval),
                        code,
                        interval,
                    )
                )
                continue

        if nid in ever_delivered:
            plans.append(DeliveryPlan(nid, cls, False, "already_sent", None, code, interval))
            continue

        if cls is NotificationClass.RISK:
            plans.append(DeliveryPlan(nid, cls, True, "risk_exempt", None, code, interval))
            continue
        if in_quiet_hours(at, q):
            plans.append(
                DeliveryPlan(nid, cls, False, "quiet_hours", quiet_hours_end(at, q), code, interval)
            )
            continue
        if general_used >= limit:
            plans.append(
                DeliveryPlan(nid, cls, False, "daily_limit", next_briefing(at, q), code, interval)
            )
            continue
        general_used += 1
        plans.append(DeliveryPlan(nid, cls, True, "ok", None, code, interval))
    return plans


def _parse_dt(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def target_key(target: object) -> str:
    import json

    return json.dumps(target or {}, sort_keys=True, ensure_ascii=False, default=str)


def _target_key(target: object) -> str:
    return target_key(target)


# ── 저장소의 Wave 1 설정 + 기존 설정 문서 읽기 ─────────────────────


def settings_for_item(store, item: dict) -> tuple[QuietHours, int, str]:
    """알림 하나에 적용할 (조용한 시간, 일일 한도, 출처).

    우선순위: pass_pref.quiet_hours → PersonalProfile → 기존 notif_settings → 기본값.
    Wave 1의 PersonalProfile/pass_pref를 먼저 반영한다.
    """
    from app.notifications import store as nstore
    from app.personal import service as personal

    target = item.get("target") or {}
    pass_id = target.get("pass_id")
    pref_quiet: QuietHours | None = None
    if pass_id and store.get_pass(pass_id) is not None:
        pref = personal.get_pass_preference(store, pass_id)
        pref_quiet = _quiet(pref.get("quiet_hours")) if pref.get("quiet_hours") else None
        if pref_quiet is not None:
            # 일일 한도는 약속 선호에 없다 → PersonalProfile의 값을 쓴다
            prof = personal.get_profile(store)
            limit = int(prof.get("daily_notification_limit", DEFAULT_DAILY_LIMIT))
            return pref_quiet, limit, "pass_pref"

    profile = personal.get_profile(store)
    stored = int(profile.get("profile_version", 0)) >= 1
    legacy_hit = store.get_doc(nstore.SETTINGS, "me")
    legacy = legacy_hit[1] if legacy_hit else None
    if stored:
        quiet = _quiet(profile.get("quiet_hours")) or QuietHours()
        limit = int(profile.get("daily_notification_limit", DEFAULT_DAILY_LIMIT))
        return quiet, limit, "profile"
    if legacy is not None:
        quiet = _quiet(legacy.get("quiet_hours")) or QuietHours()
        limit = int(legacy.get("daily_notification_limit", DEFAULT_DAILY_LIMIT))
        return quiet, limit, "legacy"
    quiet = _quiet(profile.get("quiet_hours")) or QuietHours()
    limit = int(profile.get("daily_notification_limit", DEFAULT_DAILY_LIMIT))
    return quiet, limit, "default"


def settings_for_items(store, items: list[dict]) -> dict:
    """dispatch 응답에 실을 요약: 전역 프로필 설정 + 항목별 예외."""
    profile = None
    try:
        from app.personal import service as personal

        profile = personal.get_profile(store)
    except Exception:
        profile = None
    quiet = _quiet(profile.get("quiet_hours")) if profile else None
    quiet = quiet or QuietHours()
    limit = int(profile.get("daily_notification_limit", DEFAULT_DAILY_LIMIT)) if profile else 1
    per_item: dict[str, dict] = {}
    for item in items:
        q, lim, source = settings_for_item(store, item)
        if source in ("pass_pref", "legacy") or q != quiet or lim != limit:
            per_item[str(item.get("notification_id", ""))] = {
                "quiet_hours": q.model_dump(mode="json"),
                "daily_notification_limit": lim,
                "source": source,
            }
    return {
        "quiet_hours": quiet.model_dump(mode="json"),
        "daily_notification_limit": limit,
        "overrides": per_item,
    }

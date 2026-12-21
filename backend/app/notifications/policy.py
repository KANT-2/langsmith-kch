"""알림 조용한 시간 · 일반 알림 일일 1회 제한 (떼돈_v1.5_PM반영.html · 알림 정책).

규칙
- 조용한 시간(기본 21:00~09:00, 개인 설정 QuietHours): 일반 알림은 보내지 않고 다음 조용한
  시간 끝(아침 9시 브리핑)으로 미룬다. 밤사이 소식은 아침 9시에 최신 상태로 다시 판단한다
- 일반 알림은 하루 1번까지만 (PersonalProfile.daily_notification_limit, 기본 1)
- 돈이 걸린 위험 알림(운영 종료 공지 · 잠수 폐업: 코드 N20)은 조용한 시간과 일일 한도의 예외다
  (운영 종료·환불 마감 같은 중요 알림은 빈도와 별도)
- 조용한 시간은 Preference.quiet_hours가 있으면 PersonalProfile.quiet_hours를 덮어쓴다

이 모듈은 판단 결과에 도장을 찍는 순수 함수만 둔다. 저장·발송 횟수 기록은 api/notifications.py.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.schemas.personal import PersonalProfile, Preference, QuietHours

KST = ZoneInfo("Asia/Seoul")
DEFAULT_DAILY_LIMIT = 1
# 위험 알림 코드: 운영 종료 공지 · 사업자 조회 잠수 폐업 (N20)
RISK_CODES = frozenset({"N20"})


class NotificationClass(StrEnum):
    RISK = "risk"  # 돈이 걸린 위험 → 조용한 시간·일일 한도 예외
    GENERAL = "general"  # 일반 알림 → 조용한 시간 보류 · 하루 1번


@dataclass(frozen=True)
class DeliveryPlan:
    """알림 1건의 발송 판단."""

    notification_id: str
    classification: NotificationClass
    deliver: bool
    reason: str  # ok | risk_exempt | quiet_hours | daily_limit
    defer_until: datetime | None = None  # 보류면 다시 볼 시각 (KST)


def notification_class(item: dict) -> NotificationClass:
    """알림 항목(dict)의 위험/일반 구분. 위험 코드 N20만 예외."""
    if item.get("code") in RISK_CODES:
        return NotificationClass.RISK
    return NotificationClass.GENERAL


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
    """다음 날 아침 브리핑 시각(조용한 시간 끝). 일일 한도에 걸린 알림을 다시 볼 때."""
    local = at.astimezone(KST)
    end = local.replace(hour=quiet.end.hour, minute=quiet.end.minute, second=0, microsecond=0)
    if end <= local:
        end += timedelta(days=1)
    return end


def plan_delivery(
    items: list[dict],
    at: datetime,
    *,
    quiet: QuietHours | None = None,
    sent_general_today: int = 0,
    daily_limit: int = DEFAULT_DAILY_LIMIT,
) -> list[DeliveryPlan]:
    """알림 목록을 at 시각 기준으로 보낼지 말지 정한다 (보내는 순서대로).

    sent_general_today: 오늘 이미 보낸 일반 알림 수 (위험 알림은 세지 않는다)
    """
    quiet = quiet or QuietHours()
    if at.tzinfo is None:
        raise ValueError("at은 시간대가 있어야 함")
    general_used = sent_general_today
    plans: list[DeliveryPlan] = []
    for item in items:
        cls = notification_class(item)
        nid = str(item.get("notification_id", ""))
        if cls is NotificationClass.RISK:
            plans.append(DeliveryPlan(nid, cls, True, "risk_exempt"))
            continue
        if in_quiet_hours(at, quiet):
            plans.append(DeliveryPlan(nid, cls, False, "quiet_hours", quiet_hours_end(at, quiet)))
            continue
        if general_used >= daily_limit:
            plans.append(DeliveryPlan(nid, cls, False, "daily_limit", next_briefing(at, quiet)))
            continue
        general_used += 1
        plans.append(DeliveryPlan(nid, cls, True, "ok"))
    return plans

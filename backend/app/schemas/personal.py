"""약속 참조(AgreementRef)와 개인 목표·선호(PersonalProfile). 기획안 v1.3 03-1 · 08-3 · 11-A · 11-D.

- 기존 Pass·Loan 사실 데이터와 분리해서 저장한다. Pass에는 필드를 추가하지 않는다
- None = 미설정 또는 미정. AI가 추정한 값을 확인 없이 채우지 않는다 (confirmed_at이 None이면 미확인)
- 목표·선호는 행동·문구 우선순위만 바꾼다. 금액·기한·합의 여부는 바꾸지 않는다
"""

from datetime import date, time
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from .common import Schema


class AgreementKind(StrEnum):
    PASS = "pass"  # 선결제 이용권 (Pass.pass_id)
    LOAN = "loan"  # 개인 간 차용 (LoanAgreement.loan_id)


class AgreementRef(Schema):
    """약속 하나를 가리키는 연결 식별자. 기존 모델을 대체하지 않는다.

    owner_id는 서버가 세션에서 채운다 (요청 본문 값을 믿지 않음). owner + kind + ref_id가 한 약속.
    """

    kind: AgreementKind
    ref_id: str  # pass_id 또는 loan_id
    owner_id: str


class Goal(StrEnum):
    """약속별 목표. 이용권과 차용의 값이 다르다. 미정은 None."""

    # pass
    CONTINUE_USING = "continue_using"  # 계속 이용 → 승계 조건 문의
    WANT_TO_END = "want_to_end"  # 종료 희망 → 종료·환급 검토
    # loan
    DEADLINE_MATTERS = "deadline_matters"  # 기한 중요 → 기존 기한 유지 회신
    FLEXIBLE = "flexible"  # 일정 유연 → 변경 합의 검토


PASS_GOALS = frozenset({Goal.CONTINUE_USING, Goal.WANT_TO_END})
LOAN_GOALS = frozenset({Goal.DEADLINE_MATTERS, Goal.FLEXIBLE})


class Tone(StrEnum):
    """상대에게 보내는 문구의 말투. 추천 순서·표현만 바꾼다. 미정은 None."""

    WARM = "warm"  # 다정하게
    PLAIN = "plain"  # 담백하게
    COORDINATING = "coordinating"  # 조율 선호


class QuietHours(Schema):
    """조용한 시간 (알림 정책 §시간). 기본 21:00~09:00, 이 시간에는 일반 알림을 보내지 않는다.

    자정을 넘는 구간(start > end)도 지원한다. start == end는 잘못된 설정이다.
    """

    enabled: bool = True
    start: time = time(21, 0)
    end: time = time(9, 0)

    @model_validator(mode="after")
    def _check(self) -> "QuietHours":
        if self.start == self.end:
            raise ValueError("조용한 시간 시작과 끝이 같을 수 없어요")
        return self


class Preference(Schema):
    """약속 하나의 목표·알림·말투. 바뀌면 version이 오르고 대기 중 결과물을 다시 본다."""

    ref: AgreementRef
    version: int = Field(ge=1)
    goal: Goal | None = None
    required_by: date | None = None  # 사용자가 돈이 필요한 날. 계약 기한(due_on)과 별개
    # 알림: None = 아직 안 고름(자동 알림 없음), False = 끔, True = reminder_days 전에
    reminder_enabled: bool | None = None
    reminder_days: Literal[0, 3] | None = None  # 0 = 당일, 3 = 3일 전
    tone: Tone | None = None  # None이면 PersonalProfile.default_tone
    # 이 약속 알림의 조용한 시간. None이면 PersonalProfile.quiet_hours를 따른다
    quiet_hours: QuietHours | None = None
    confirmed_at: AwareDatetime | None = None  # 사용자가 직접 고른 시각. None = 미확인
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def _check(self) -> "Preference":
        allowed = PASS_GOALS if self.ref.kind is AgreementKind.PASS else LOAN_GOALS
        if self.goal is not None and self.goal not in allowed:
            raise ValueError(f"{self.ref.kind} 약속에 쓸 수 없는 목표: {self.goal}")
        if self.reminder_enabled is True and self.reminder_days is None:
            raise ValueError("알림을 켰으면 reminder_days(0 또는 3)가 필요")
        if self.reminder_enabled is not True and self.reminder_days is not None:
            raise ValueError("알림을 켜지 않았는데 reminder_days가 있음")
        return self


class PersonalProfile(Schema):
    """사용자 한 명의 개인 조건. 성격·경제력·신뢰도 같은 추정값은 저장하지 않는다."""

    owner_id: str
    profile_version: int = Field(ge=1)
    display_name: str | None = None
    default_tone: Tone | None = None
    # 알림 정책: 조용한 시간(기본 21:00~09:00)과 일반 알림 일일 한도(기본 1회)
    quiet_hours: QuietHours = Field(default_factory=QuietHours)
    daily_notification_limit: int = Field(default=1, ge=0, le=10)
    preferences: list[Preference] = []
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def _check(self) -> "PersonalProfile":
        seen: set[tuple[str, str]] = set()
        for p in self.preferences:
            if p.ref.owner_id != self.owner_id:
                raise ValueError("다른 사용자의 약속 선호가 섞여 있음")
            key = (p.ref.kind, p.ref.ref_id)
            if key in seen:
                raise ValueError(f"같은 약속의 선호가 두 번 있음: {key}")
            seen.add(key)
        return self

"""#20 Personal 판단을 공지 그래프에 판단 보조로 연결한다 (나경 QA 12/18 P0, 사용자 결정 12/18).

- 우리 그래프가 판단·근거 검증을 맡는다. ACTION으로 가는 길목(계약 확인 뒤)에서 Personal
  (`decide_notice`)을 서버가 확인한 값으로 부른다. 공지 원문만 모델에 가고, 사실은 서버 값이다
- Personal이 SILENT·HOLD로 낮추면 따른다. ACTION을 새로 만들지는 않는다
  예외: 근거 미검증(citation_not_verified — 근거는 우리 검증이 맡음)·실행 실패(execution_failed)는
  기록만 하고 막지 않는다. 판단 보조가 멈춰도 검증된 판단은 그대로 간다
- 모델(키)이 없으면 부르지 않고 'Personal 미실행'으로 기록만 한다
- 공용 enum에 없는 이유로 SILENT가 오면 HOLD로 바꾼다 (잘못된 SILENT가 가장 나쁨)
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from app.agents.personal_entry import PersonalNoticeInput, decide_notice
from app.agents.personal_reason import ReasonContractPending, resolve_case_reason
from app.rag.search import today_kst
from app.schemas import Decision, NoticeType, Pass, ReasonCode

log = logging.getLogger(__name__)

# Personal이 이 이유로 낮추면 따르지 않고 기록만 (우리 그래프가 맡는 일)
ADVISORY_ONLY = frozenset({"citation_not_verified", "execution_failed"})


@dataclass
class PersonalVerdict:
    """Personal 결과를 우리 판정으로 옮긴 것. follow=False면 기록만."""

    follow: bool
    decision: Decision | None = None
    reasons: tuple[ReasonCode, ...] = ()
    checklist: tuple[str, ...] = ()
    note: str = ""


def build_input(
    *,
    p: Pass,
    notice_body: str,
    notice_type: NoticeType,
    remaining_sessions: int,
    impact_confirmed: bool,
    correction: bool,
    previous_artifact: bool,
) -> PersonalNoticeInput:
    """서버가 확인한 값만 넣는다. 원문(text)은 신뢰하지 않는 입력."""
    owner = f"owner:{p.pass_id}"
    return PersonalNoticeInput(
        owner_id=owner,
        authorized_owner_id=owner,
        agreement_id=p.pass_id,
        agreement_type="pass",
        text=notice_body[:16000],
        as_of=today_kst().isoformat(),
        verified_related=True,  # 지점·관련 공지 확인을 통과한 뒤에만 부른다
        verified_impact=impact_confirmed,
        remaining_sessions=remaining_sessions,
        verified_source=True,  # 공지 원문을 서버에 저장했고 그 원문으로 판단한다
        correction_verified=correction,  # 정정 대상 원 공지가 이 이용권에 있음 (#39 404 검사)
        previous_artifact=previous_artifact,
        evidence_gate="inform",  # 근거는 우리 검증이 맡는다. Personal은 판단만
        host_ordered_correction=correction,
        unresolved_legal_question=notice_type == NoticeType.CLOSURE,
    )


def to_verdict(result: dict[str, Any]) -> PersonalVerdict:
    plan, failure = result.get("plan") or {}, result.get("failure")
    decision, reason = plan.get("decision"), plan.get("reason") or ""
    note = f"Personal: {decision} {reason}" + (f" (실패: {failure})" if failure else "")
    if failure or decision == "ACTION" or reason in ADVISORY_ONLY:
        return PersonalVerdict(follow=False, note=note)
    try:
        code = resolve_case_reason(reason, ReasonCode, kind="notice")
    except (ReasonContractPending, ValueError):
        # 공용 이유가 아니면 HOLD로 (SILENT로 두지 않는다)
        return PersonalVerdict(
            True,
            Decision.HOLD,
            (ReasonCode.CLASSIFICATION_UNCERTAIN,),
            ("Personal 판단이 확인을 요청했어요. 공지 내용을 확인해 주세요",),
            note + " → HOLD (공용 이유 아님)",
        )
    return PersonalVerdict(
        True,
        Decision(decision),
        (code,),
        tuple(plan.get("checklist") or ()),
        note,
    )


async def consult(model: Any, inp: PersonalNoticeInput) -> PersonalVerdict:
    """Personal을 부르고 우리 판정으로 옮긴다. 예외는 기록만 (판단을 막지 않음)."""
    if model is None:
        return PersonalVerdict(follow=False, note="Personal 미실행 (모델 키 없음)")
    try:
        res = await asyncio.to_thread(decide_notice, inp, model)
    except PermissionError:
        raise
    except Exception as e:  # 판단 보조가 실패해도 검증된 판단은 간다
        log.exception("Personal 실패")
        return PersonalVerdict(follow=False, note=f"Personal 실패 ({type(e).__name__})")
    return to_verdict(res.model_dump())


def make_personal_model(api_key: str, model: str) -> Any:
    """키가 있으면 Personal 분류에 쓸 모델. 없으면 None (부르지 않음)."""
    if not api_key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=model, api_key=api_key, temperature=0, timeout=20, max_retries=1)

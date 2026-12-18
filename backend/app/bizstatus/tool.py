"""LangSmith 기록이 남는 실행 함수와 에이전트용 도구.

LANGSMITH_TRACING=true와 LANGSMITH_API_KEY가 있으면 run_status_check 한 번이 Run 하나로 남는다.
열쇠가 없으면 기록 없이 그대로 돈다 (테스트는 이 상태).
"""

from datetime import date

from langchain_core.tools import tool
from langsmith import traceable

from .judge import StatusVerdict, judge_status
from .lookup import StatusLookup, StatusProvider, get_provider


@traceable(name="사업자 상태 조회", run_type="tool", tags=["bizstatus"])
def run_status_check(
    biz_reg_no: str,
    as_of: date,
    notice_end_on: date | None = None,
    provider: StatusProvider | None = None,
) -> dict:
    """조회 → 판정. 돌려주는 값: {"lookup": ..., "verdict": ...} (JSON으로 바로 쓸 수 있는 dict)."""
    p = provider or get_provider()
    lookup: StatusLookup = p.lookup(biz_reg_no)
    verdict: StatusVerdict = judge_status(lookup, notice_end_on, as_of)
    return {"lookup": lookup.model_dump(mode="json"), "verdict": verdict.model_dump(mode="json")}


@tool
def lookup_business_status(biz_reg_no: str, as_of: str, notice_end_on: str | None = None) -> dict:
    """업체의 사업자 상태(정상 영업·휴업·폐업)를 조회하고 알릴지 판정한다.

    biz_reg_no: 사업자번호 (예: 000-00-00001)
    as_of: 판단 기준 날짜 YYYY-MM-DD
    notice_end_on: 운영 종료 공지의 종료일 YYYY-MM-DD. 공지가 없으면 비워 둔다
    """
    return run_status_check(
        biz_reg_no,
        as_of=date.fromisoformat(as_of),
        notice_end_on=date.fromisoformat(notice_end_on) if notice_end_on else None,
    )

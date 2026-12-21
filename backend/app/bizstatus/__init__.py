"""사업자 상태 조회 — 업체가 아직 영업 중인지 국세청 기준으로 확인한다. 작성: 수아(+Claude).

기획안 규칙 (팀 합의)
- 공지 없이 조회상 '폐업'          → ACTION  먼저 알림 (STATUS_CLOSED_NO_NOTICE, 잠수 폐업)
- 공지 없이 조회상 '계속'(정상 영업) → SILENT  침묵 (NO_IMPACT)
- 종료일 전 '계속'                  → 공지와 어긋나지 않음 (공지 판단 그대로)
- 종료일이 지났는데 '계속'           → HOLD    (STATUS_CONFLICT)
- 조회 실패                         → HOLD    (EXECUTION_FAILED, 사람 확인)

구성
- lookup.py  조회기 두 가지. 열쇠(NTS_SERVICE_KEY)가 없으면 가짜 명부, 있으면 국세청 무료 API
- judge.py   조회 결과 + 공지 종료일 → 판정 (LLM 없음, 규칙만)
             judge_with_bizstatus는 공지 판단과 합친다
- scan.py    공지 없이 조회만으로 잠수 폐업(ACTION)·휴업(HOLD) 사건을 만든다
             (POST /api/bizstatus/scan)
- tool.py    LangSmith 기록이 남는 실행 함수와 에이전트용 LangChain 도구

메일·카드 연결은 이 범위가 아니다.
"""

from .judge import CombinedVerdict, StatusVerdict, judge_status, judge_with_bizstatus
from .lookup import (
    BizStatus,
    FakeStatusProvider,
    NtsStatusProvider,
    StatusLookup,
    StatusProvider,
    get_provider,
)
from .tool import lookup_business_status, run_status_check

__all__ = [
    "BizStatus",
    "CombinedVerdict",
    "FakeStatusProvider",
    "NtsStatusProvider",
    "StatusLookup",
    "StatusProvider",
    "StatusVerdict",
    "get_provider",
    "judge_status",
    "judge_with_bizstatus",
    "lookup_business_status",
    "run_status_check",
]

"""LangSmith 추적 확인 공용 도구 — 전송 완료 대기, 제한된 재조회, 오류 구분.

PM 로컬 확인(2026-12-22): 새 Run은 처음 두 번 LangSmithNotFoundError, 3초 뒤 세 번째에 조회됨
→ 수집 지연이 정상이다. 그래서:

- ``flush_traces()``: 조회 전에 LangChain 추적기·LangSmith 클라이언트 전송 큐를 비운다
- ``fetch_run()``: NotFound·빈 결과·일시 오류(속도 제한·연결·시간 초과)만 제한된 횟수로 재조회,
  권한 오류(401/403)는 즉시 멈추고 따로 보고, 그 밖의 오류도 따로 보고
- 조회 방식: ``Client.read_run``은 2027-02-15 지원 종료 예정이라 ``list_runs(run_ids=[...])``를
  먼저 쓰고, 그 인자를 지원하지 않는 SDK에서만 ``read_run``으로 돌아간다
- Run이 '있다'(found)와 Run이 '성공했다'(``run_succeeded``)는 따로 판정한다
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

RETRYABLE = {
    "LangSmithNotFoundError",
    "LangSmithRateLimitError",
    "LangSmithConnectionError",
    "LangSmithRequestTimeout",
}
AUTH = {"LangSmithAuthError"}


def flush_traces() -> bool:
    """보낼 추적을 모두 보낸다. 하나라도 성공하면 True (없으면 False, 오류는 삼킴)."""
    import os

    if not (os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY")):
        return False  # 키가 없으면 보낼 추적도 없다 (네트워크 호출 안 함)
    done = False
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers

        wait_for_all_tracers()
        done = True
    except Exception:  # noqa: BLE001
        pass
    try:
        from langsmith.run_trees import get_cached_client

        get_cached_client().flush()
        done = True
    except Exception:  # noqa: BLE001
        pass
    return done


def _lookup(client: Any, run_id: str) -> Any:
    """Run 하나 또는 None(없음). list_runs(run_ids) 우선, 미지원 SDK만 read_run."""
    list_runs = getattr(client, "list_runs", None)
    if list_runs is not None:
        try:
            rows = list(list_runs(run_ids=[run_id], limit=1))
        except TypeError:
            rows = None  # run_ids 인자를 모르는 오래된 SDK
        if rows is not None:
            return rows[0] if rows else None
    return client.read_run(run_id)


def fetch_run(
    client: Any,
    run_id: str,
    *,
    attempts: int = 5,
    delay_s: float = 3.0,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """{'status': found|not_found|auth_error|error, 'run', 'attempts', 'error_type'}."""
    last = None
    for n in range(1, attempts + 1):
        try:
            run = _lookup(client, run_id)
        except Exception as e:  # noqa: BLE001 — 종류로 나눈다
            name = type(e).__name__
            if name in AUTH:
                return {"status": "auth_error", "run": None, "attempts": n, "error_type": name}
            if name not in RETRYABLE:
                return {"status": "error", "run": None, "attempts": n, "error_type": name}
            last = name
        else:
            if run is not None:
                return {"status": "found", "run": run, "attempts": n, "error_type": None}
            last = "empty_result"
        if n < attempts:
            sleep(delay_s)
    status = "not_found" if last in ("LangSmithNotFoundError", "empty_result") else "error"
    return {"status": status, "run": None, "attempts": attempts, "error_type": last}


def run_succeeded(run: Any) -> bool:
    """실행이 오류 없이 끝났는지 (존재 여부와 별개)."""
    status = getattr(run, "status", None)
    return (
        not getattr(run, "error", None)
        and getattr(run, "end_time", None) is not None
        and status in (None, "success")
    )

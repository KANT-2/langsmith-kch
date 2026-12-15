"""GET /api/cases/{case_id}/stream — 진행 단계 SSE.

event: <단계 이름>, data: ProgressEvent JSON. case.done 또는 case.error 뒤에 닫는다.
처음 연결하면 지나간 단계부터 다시 보낸다. 끊기면 GET /api/cases/{id}를 2초마다 폴링.
"""

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas import ProgressStep

from .deps import Store

router = APIRouter(prefix="/api", tags=["stream"])

END = {ProgressStep.CASE_DONE, ProgressStep.CASE_ERROR}
POLL_S = 0.1
TIMEOUT_S = 120
KEEPALIVE_S = 15


@router.get("/cases/{case_id}/stream")
async def stream(case_id: str, store: Store) -> StreamingResponse:
    if case_id not in store.runs and case_id not in store.cases:
        raise HTTPException(404, f"사건 없음: {case_id}")

    async def gen():
        yield "retry: 2000\n\n"
        sent, waited, idle = 0, 0.0, 0.0
        while waited < TIMEOUT_S:
            events = store.events.get(case_id, [])
            for ev in events[sent:]:
                yield f"event: {ev.step.value}\ndata: {ev.model_dump_json()}\n\n"
                sent += 1
                if ev.step in END:
                    return
            await asyncio.sleep(POLL_S)
            waited += POLL_S
            idle += POLL_S
            if idle >= KEEPALIVE_S:
                yield ": keep-alive\n\n"
                idle = 0.0
        yield 'event: case.error\ndata: {"detail": "시간이 초과됐어요"}\n\n'

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)

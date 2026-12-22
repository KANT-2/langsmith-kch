"""GET /api/cases/{case_id}/stream — 진행 단계 SSE.

event: <단계 이름>, data: ProgressEvent JSON. case.done 또는 case.error 뒤에 닫는다.
처음 연결하면 지나간 단계부터 다시 보낸다. 끊기면 GET /api/cases/{id}를 2초마다 폴링.
"""

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.approval.store import now
from app.schemas import ProgressEvent, ProgressStep

from .deps import Store

router = APIRouter(prefix="/api", tags=["stream"])

END = {ProgressStep.CASE_DONE, ProgressStep.CASE_ERROR}
POLL_S = 0.1
# 실제 모델로는 한 건이 130초까지 걸렸다 (12/22 실측). 분류·검토·요청서 재작성이 이어지면 더 길다
TIMEOUT_S = 300
KEEPALIVE_S = 15
TIMEOUT_MSG = "확인이 평소보다 오래 걸리고 있어요. 잠시 뒤 다시 불러와 주세요"


@router.get("/cases/{case_id}/stream")
async def stream(case_id: str, store: Store) -> StreamingResponse:
    if store.run_status(case_id) is None and store.get_case(case_id) is None:
        raise HTTPException(404, f"사건 없음: {case_id}")

    async def gen():
        yield "retry: 2000\n\n"
        sent, waited, idle = 0, 0.0, 0.0
        while waited < TIMEOUT_S and not store.closed:
            events = store.events_of(case_id)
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
        ev = ProgressEvent(
            step=ProgressStep.CASE_ERROR, case_id=case_id, at=now(), detail=TIMEOUT_MSG
        )
        yield f"event: {ev.step.value}\ndata: {ev.model_dump_json()}\n\n"

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)

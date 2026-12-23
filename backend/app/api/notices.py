"""POST /api/notices — 공지를 받아 사건을 만들고, 처리는 뒤에서 (진행 단계는 SSE로)."""

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel

from app.approval.store import new_id, now
from app.config import get_settings
from app.events import example_notices
from app.graph import notice_graph
from app.schemas import Notice, NoticeChannel, SourceTrust

from .deps import Store

router = APIRouter(prefix="/api", tags=["notices"])


class NoticeIn(BaseModel):
    pass_id: str  # 누구의 이용권에 대해 판단할지 (데모: 화면에서 고른 사용자)
    body: str
    channel: NoticeChannel = NoticeChannel.MANUAL
    business_id: str | None = None  # 없으면 그 이용권의 업체로 본다
    branch_text: str | None = None
    corrects_notice_id: str | None = None
    received_at: datetime | None = None
    # 출처 미지정 수동 입력은 미검증으로 처리한다. 문자 채널 기본값은 SMS.
    source_trust: SourceTrust | None = None


class NoticeAccepted(BaseModel):
    notice_id: str
    case_id: str
    case_url: str
    stream_url: str


@router.post("/notices", status_code=202, response_model=NoticeAccepted)
def post_notice(
    data: NoticeIn,
    background: BackgroundTasks,
    request: Request,
    store: Store,
) -> NoticeAccepted:
    with store.lock:
        p = store.get_pass(data.pass_id)
        if p is None:
            raise HTTPException(404, f"이용권 없음: {data.pass_id}")
        if (
            data.corrects_notice_id is not None
            and store.case_for_notice(data.pass_id, data.corrects_notice_id) is None
        ):
            # 다른 세션·이용권 여부를 노출하지 않고, 접수와 무효화 전에 차단한다.
            raise HTTPException(404, "이 이용권에서 정정할 원래 공지를 찾지 못했어요.")
        trust = data.source_trust
        if get_settings().production_mode or (
            data.channel is NoticeChannel.MANUAL and data.source_trust is None
        ):
            # A pasted message cannot authenticate its own origin. In production every
            # notice on this public route is client-submitted, whatever channel it claims
            # (group_chat/sms/email/replay/status_lookup): verified sources come only from
            # server-side paths (Gmail connector, business status scan).
            trust = SourceTrust.COMMUNITY
        notice = Notice(
            notice_id=new_id("notice"),
            business_id=data.business_id or p.business.business_id,
            branch_text=data.branch_text,
            channel=data.channel,
            received_at=data.received_at or now(),
            body=data.body,
            corrects_notice_id=data.corrects_notice_id,
            source_trust=trust
            or (SourceTrust.SMS if data.channel is NoticeChannel.SMS else SourceTrust.OFFICIAL),
        )
        case_id = store.accept_notice(notice, data.pass_id)
    return _start(background, request, store, notice, case_id, data.pass_id)


def _start(
    background: BackgroundTasks, request: Request, store, notice: Notice, case_id: str, pass_id: str
) -> NoticeAccepted:
    """접수한 공지를 뒤에서 처리한다. 붙여 넣은 공지와 예제 재생이 같은 경로를 쓴다."""
    background.add_task(
        notice_graph.run,
        store,
        case_id,
        notice.notice_id,
        pass_id,
        request.app.state.step_delay,
        getattr(request.app.state, "classifier", None),
        getattr(request.app.state, "writer", None),  # main.py: 키가 있으면 AI, 없으면 규칙 문장
        getattr(request.app.state, "evidence", None),  # main.py: 근거 검색·인용 검증
        getattr(request.app.state, "personal_model", None),  # main.py: #20 Personal 판단 보조
        status_provider=getattr(request.app.state, "status_provider", None),
        today=getattr(request.app.state, "status_as_of", None),
        main_model=getattr(request.app.state, "main_model", None),  # Deep Agents 교차 검토
    )
    return NoticeAccepted(
        notice_id=notice.notice_id,
        case_id=case_id,
        case_url=f"/api/cases/{case_id}",
        stream_url=f"/api/cases/{case_id}/stream",
    )


class ExampleOut(BaseModel):
    example_id: str
    pass_id: str
    title: str
    body: str
    ready: bool  # False면 먼저 재생할 예제가 있다 (같은 공지·정정 공지)
    corrects: bool


@router.get("/example-notices", response_model=list[ExampleOut])
def list_example_notices(store: Store) -> list[ExampleOut]:
    """체험용 가상 공지 목록. 지금 세션에 있는 이용권 것만."""
    examples = example_notices.load_examples(get_settings().fixtures_dir)
    return [
        ExampleOut(
            example_id=e.example_id,
            pass_id=e.pass_id,
            title=e.title,
            body=e.body,
            ready=e.after is None
            or example_notices.last_replayed(store, examples, e.after) is not None,
            corrects=e.corrects,
        )
        for e in examples
        if store.get_pass(e.pass_id) is not None
    ]


@router.post("/example-notices/{example_id}/replay", status_code=202, response_model=NoticeAccepted)
def replay_example_notice(
    example_id: str, background: BackgroundTasks, request: Request, store: Store
) -> NoticeAccepted:
    """서버가 가진 가상 공지를 그대로 재생한다. 본문·출처는 요청으로 바꿀 수 없다."""
    examples = example_notices.load_examples(get_settings().fixtures_dir)
    ex = next((e for e in examples if e.example_id == example_id), None)
    with store.lock:
        p = store.get_pass(ex.pass_id) if ex is not None else None
        if ex is None or p is None:
            raise HTTPException(404, "예제 공지를 찾지 못했어요.")
        first = example_notices.last_replayed(store, examples, ex.after)
        if ex.after is not None and first is None:
            raise HTTPException(409, "폐업 공지를 먼저 받아 본 뒤에 해 주세요.")
        notice = Notice(
            notice_id=new_id(example_notices.NOTICE_PREFIX),
            business_id=p.business.business_id,
            channel=NoticeChannel.REPLAY,
            received_at=now(),
            body=ex.body,
            corrects_notice_id=first.notice_id if ex.corrects and first is not None else None,
            source_trust=ex.source_trust,
        )
        case_id = store.accept_notice(notice, ex.pass_id)
    return _start(background, request, store, notice, case_id, ex.pass_id)

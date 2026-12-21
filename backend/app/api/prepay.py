"""선결제 기한 점검 API — 카드 할부 다음 청구일 D-day · 요청서 발송 후 7일 미답변 재확인.

POST /api/passes/prepay-deadlines {"as_of": "...", "replay_id": "..."}
- as_of: 판단 기준 시각 (aware). 비우면 지금(KST). 시연은 가상 시각
- 새로 만든 이벤트를 돌려주고 중복 키(prepay_seen)를 같은 lock 안에서 저장한다
- 이용권 선호는 세션 문서(pass_pref)에 저장된 Preference를 읽는다
- 요청서 발송 시각은 모의 발송함(outbox) 또는 '보냈어요' 기록(draft_sent)을 쓴다
"""

from datetime import datetime

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.approval.store import now
from app.events.prepay_deadline import check_prepay_deadlines
from app.schemas import AgreementKind, Preference

from .deps import Store

router = APIRouter(prefix="/api", tags=["prepay"])

PREPAY_SEEN = "prepay_seen"
PREPAY_SEQ = "prepay_seq"
PASS_PREF = "pass_pref"
DRAFT_SENT = "draft_sent"


class PrepayTickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: AwareDatetime | None = None
    replay_id: str | None = Field(default=None, max_length=40)


def _next_seq(store) -> int:
    hit = store.get_doc(PREPAY_SEQ, "_seq")
    n = (hit[1].get("n", 0) if hit else 0) + 1
    store.put_doc(PREPAY_SEQ, "_seq", {"n": n})
    return n


def _sent_by_draft(store) -> dict[str, datetime]:
    out = {}
    for doc_id, _, body in store.list_docs(DRAFT_SENT):
        at = body.get("sent_at")
        if at:
            out[doc_id] = datetime.fromisoformat(at)
    return out


def _pass_preferences(store) -> list[Preference]:
    prefs = []
    for _, _, body in store.list_docs(PASS_PREF):
        try:
            pref = Preference.model_validate(body)
        except Exception:  # 깨진 문서는 무시 (다른 선호가 계속 돌도록)
            continue
        if pref.ref.kind is AgreementKind.PASS:
            prefs.append(pref)
    return prefs


@router.post("/passes/prepay-deadlines")
def prepay_deadlines(store: Store, body: PrepayTickIn | None = None):
    as_of = (body.as_of if body is not None else None) or now()
    replay_id = body.replay_id if body is not None else None
    with store.lock:
        passes = store.list_passes()
        cases = store.list_cases()
        drafts = [d for c in cases for d in store.drafts_of(c)]
        outbox = store.list_outbox()
        seen = {doc_id for doc_id, _, _ in store.list_docs(PREPAY_SEEN)}
        before_seen = set(seen)
        events = check_prepay_deadlines(
            passes,
            _pass_preferences(store),
            as_of,
            seen,
            lambda: _next_seq(store),
            cases=cases,
            drafts=drafts,
            outbox=outbox,
            sent_by_draft=_sent_by_draft(store),
            replay_id=replay_id,
            now=now,
        )
        for key in seen - before_seen:
            store.put_doc(PREPAY_SEEN, key, {"seen": True})
    return {
        "as_of": as_of.isoformat(),
        "count": len(events),
        "events": [e.model_dump(mode="json") for e in events],
    }


@router.get("/passes/prepay-deadlines")
def list_prepay_seen(store: Store):
    """지금까지 점검한 선결제 기한 키 목록 (확인용)."""
    return {"seen": [doc_id for doc_id, _, _ in store.list_docs(PREPAY_SEEN)]}

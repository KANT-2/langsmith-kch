"""알림함 G3 (최소). 사건·차용 판단 기록에서 만들어 보여 준다. 알림을 따로 저장하지 않는다.

나경 12/18 범위: N20(운영 종료 공지) · N36(상환 D-3) · N37(상환 당일) + 확인 요청(HOLD).
- Personal과 알림 정책을 통과한 결과만: SILENT는 알림·배지·배너 0, HOLD는 확인 요청만
- 거절한 결과물, 알림 끔, 상환 완료, 정정·조건 변경으로 바뀐 이전 결과는 빼거나 최신 것으로 갱신
- 읽음 상태만 저장한다(docs). 웹 푸시는 이번 범위에서 제외 (인앱 + 모의 배너)
- 하루 1회·주간 한도 같은 발송 빈도 정책은 이번 범위 밖 (알림함은 결과 목록)
"""

from fastapi import APIRouter, HTTPException

from app.loans import service as loans
from app.notifications import store as notification_store
from app.schemas import Decision, DraftStatus, NoticeType

from .deps import Store

router = APIRouter(prefix="/api", tags=["notifications"])

READ = notification_store.READ
CONFIRM_TITLE = "확인이 필요해요"


def _notice_items(store) -> list[dict]:
    out = []
    for c in store.list_cases():
        if c.decision is Decision.SILENT or store.successor_case(c.case_id) is not None:
            continue  # 조용히 / 정정으로 새 사건이 생기면 이전 것은 빼고 최신만
        drafts = store.drafts_of(c)
        if drafts and all(d.status is DraftStatus.REJECTED for d in drafts):
            continue  # 사용자가 모두 거절
        closure = (
            c.classification is not None and c.classification.notice_type is NoticeType.CLOSURE
        )
        if c.decision is Decision.ACTION and not closure:
            continue  # 이번 범위의 공지 알림은 운영 종료(N20)만
        hold = c.decision is Decision.HOLD
        out.append(
            {
                "notification_id": f"ntf-{c.case_id}",
                "code": "HOLD" if hold else "N20",
                "kind": "confirm" if hold else "action",
                "title": CONFIRM_TITLE if hold else "이용 중인 곳이 운영을 종료한대요",
                "body": c.summary,
                "target": {"type": "case", "case_id": c.case_id, "pass_id": c.pass_id},
                "created_at": c.created_at.isoformat(),
            }
        )
    return out


def _loan_items(store) -> list[dict]:
    out = []
    current = {x.loan_id: x for x in loans.list_loans(store)}
    for row in loans.list_cases(store):
        case, meta = row["case"], row["meta"]
        loan = current.get(case["loan_id"])
        if case["decision"] == "SILENT" or meta["invalidated"] or loan is None:
            continue
        if meta["terms_version"] != loan.terms_version:
            continue  # 상환일 등 조건이 바뀌면 옛 알림은 빼고 새 기준으로
        if meta["kind"] == "terms":
            continue  # 사용자가 직접 입력한 결과는 알리지 않음 (화면에서 바로 보임)
        hold = case["decision"] == "HOLD"
        if meta["kind"] == "deadline" and not hold:
            if loan.status.value != "active":
                continue  # 상환 완료·취소
            if loans.get_pref(store, loan.loan_id) is None or not _reminder_on(store, loan.loan_id):
                continue  # 알림을 끔 (만든 뒤에 끈 경우 포함)
            arts = [loans.get_artifact(store, a) for a in case["artifact_ids"]]
            if any(a.status is DraftStatus.REJECTED for a in arts):
                continue  # 이번 기한은 보내지 않기로 함
            code = "N37" if meta.get("offset") == 0 else "N36"
            title = (
                "오늘은 돈 얘기해도 되는 날" if code == "N37" else "상환 예정일까지 3일 남았어요"
            )
        elif hold:
            code, title = "HOLD", CONFIRM_TITLE
        else:
            continue  # 차용의 다른 ACTION(상환 반영 등)은 이번 범위 밖
        out.append(
            {
                "notification_id": f"ntf-{case['case_id']}",
                "code": code,
                "kind": "confirm" if hold else "action",
                "title": title,
                "body": case["summary"],
                "target": {"type": "loan", "loan_id": loan.loan_id, "case_id": case["case_id"]},
                "created_at": case["created_at"],
            }
        )
    return out


def _reminder_on(store, loan_id: str) -> bool:
    return loans.get_pref(store, loan_id).reminder_enabled is True


def _all(store) -> list[dict]:
    derived = _notice_items(store) + _loan_items(store)
    derived_ids = {it["notification_id"] for it in derived}
    # Wave 2: 스케줄러·이벤트 라우터가 저장한 알림을 합친다.
    # - 같은 ID(ntf-{case_id})는 파생 항목을 우선한다 (거절·정정·알림 끔을 파생이 판단)
    # - 사건·차용에 붙은 저장본은 파생이 보여 줄 때만 보인다 (파생이 빠지면 숨김 유지)
    stored = [
        it
        for it in notification_store.list_items(store)
        if it["notification_id"] not in derived_ids
        and (it.get("target") or {}).get("type") not in ("case", "loan")
    ]
    items = derived + stored
    read = {doc_id for doc_id, _, _ in store.list_docs(READ)}
    for it in items:
        it["read"] = it["notification_id"] in read
    return sorted(items, key=lambda it: it["created_at"], reverse=True)


@router.get("/notifications")
def list_notifications(store: Store):
    """{items, unread}. unread = 배지 숫자. 비면 items=[] (빈 상태)."""
    items = _all(store)
    return {"items": items, "unread": sum(not it["read"] for it in items)}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, store: Store):
    if not any(it["notification_id"] == notification_id for it in _all(store)):
        raise HTTPException(404, f"알림 없음: {notification_id}")
    with store.lock:
        if store.get_doc(READ, notification_id) is None:
            store.put_doc(READ, notification_id, {})
    return {"notification_id": notification_id, "read": True}

"""H9 환불 예정일 기록 저장소 도우미 (문서 종류 'refund_check', 사건 하나당 하나)."""

from app.approval.store import InMemoryStore
from app.schemas import RefundCheck

REFUND_CHECK = "refund_check"
REFUND_SEEN = "refund_seen"
REFUND_SEQ = "refund_seq"


def get_check(store: InMemoryStore, case_id: str) -> RefundCheck | None:
    hit = store.get_doc(REFUND_CHECK, case_id)
    if hit is None:
        return None
    try:
        return RefundCheck.model_validate(hit[1])
    except Exception:  # 깨진 문서는 없는 것으로 본다
        return None


def list_checks(store: InMemoryStore) -> list[RefundCheck]:
    out: list[RefundCheck] = []
    for _, _, body in store.list_docs(REFUND_CHECK):
        try:
            out.append(RefundCheck.model_validate(body))
        except Exception:  # 깨진 문서는 무시 (다른 환불 건이 계속 돌도록)
            continue
    return out


def save_check(store: InMemoryStore, check: RefundCheck) -> None:
    with store.lock:
        store.put_doc(REFUND_CHECK, check.case_id, check.model_dump(mode="json"))

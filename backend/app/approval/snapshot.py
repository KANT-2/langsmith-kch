"""요청서 버전 스냅샷. 승인 직전에 다시 만들어 저장된 것과 비교한다 (S03)."""

import hashlib
import json

from app.schemas import Notice, Pass, VersionSnapshot

from .store import InMemoryStore


def _sha(obj: object) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def notice_hash(n: Notice) -> str:
    """공지 내용만으로 만든 해시. 같은 공지를 다른 경로로 다시 받아도 같다 (S02)."""
    return _sha({"business_id": n.business_id, "branch": n.branch_text, "body": n.body.strip()})


def pass_hash(p: Pass) -> str:
    """결제·이용·해결 기록이 바뀌면 달라진다."""
    return _sha(p.model_dump(mode="json", include={"payment", "usage", "resolutions"}))


def take(store: InMemoryStore, pass_id: str, notice_id: str) -> VersionSnapshot:
    p, n = store.passes[pass_id], store.notices[notice_id]
    return VersionSnapshot(
        notice_hash=notice_hash(n),
        latest_notice_id=store.latest_notice.get(p.business.business_id, notice_id),
        contract_version=p.contract.version,
        pass_hash=pass_hash(p),
    )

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
    """latest_notice_id = 이용권의 기준 공지(종료·승계·정정 중 가장 늦게 접수된 것).

    요청서를 만들 때는 자기 공지가 기준 공지일 때만 만들므로 = notice_id.
    승인 때 다시 만들면 그사이 정정 공지가 반영됐을 경우 달라진다 (S03).
    """
    p, n = store.get_pass(pass_id), store.get_notice(notice_id)
    assert p is not None and n is not None, (pass_id, notice_id)
    return VersionSnapshot(
        notice_hash=notice_hash(n),
        latest_notice_id=store.relevant_notice_of(pass_id) or notice_id,
        contract_version=p.contract.version,
        pass_hash=pass_hash(p),
    )

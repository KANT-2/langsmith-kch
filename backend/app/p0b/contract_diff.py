"""계약 버전 스냅샷 비교 (01-07).

- 이용권이 만들어지거나 바뀔 때마다 계약 스냅샷(버전별)을 남긴다 (docs kind `contract_snapshot`).
- 두 스냅샷을 비교하면 필드 변경과 조항 변경(같은 clause_id끼리)을 보여 준다.
- clause_id가 맞는 조항이 없으면 짐작해서 짝짓지 않고 removed/added로 따로 센다.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.approval.store import now as _now

SNAPSHOT = "contract_snapshot"
CONTRACT_FIELDS = (
    "product_name",
    "total_sessions",
    "price",
    "signed_on",
    "expires_on",
    "prepayment_guarantee",
)


def snapshot_id(pass_id: str, version: int) -> str:
    return f"{pass_id}:v{version}"


def save_snapshot(store, pass_, *, at: datetime | None = None) -> dict[str, Any]:
    """현재 계약(버전)을 스냅샷으로 저장한다. 같은 버전은 다시 쓰지 않는다."""
    contract = pass_.contract.model_dump(mode="json")
    body = {
        "pass_id": pass_.pass_id,
        "version": pass_.contract.version,
        "saved_at": (at or _now()).isoformat(),
        "contract": contract,
    }
    with store.lock:
        existing = store.get_doc(SNAPSHOT, snapshot_id(pass_.pass_id, pass_.contract.version))
        if existing is not None:
            return existing[1]
        store.put_doc(SNAPSHOT, snapshot_id(pass_.pass_id, pass_.contract.version), body)
    return body


def list_versions(store, pass_id: str) -> list[dict[str, Any]]:
    out = []
    prefix = f"{pass_id}:v"
    for doc_id, _v, body in store.list_docs(SNAPSHOT):
        if doc_id.startswith(prefix) and body.get("pass_id") == pass_id:
            out.append(
                {
                    "version": body["version"],
                    "saved_at": body.get("saved_at"),
                    "product_name": body["contract"].get("product_name"),
                    "price": body["contract"].get("price"),
                }
            )
    return sorted(out, key=lambda x: x["version"])


def get_snapshot(store, pass_id: str, version: int) -> dict[str, Any] | None:
    hit = store.get_doc(SNAPSHOT, snapshot_id(pass_id, version))
    return hit[1] if hit else None


def _clauses(c: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(x.get("clause_id")): x for x in (c.get("clauses") or []) if isinstance(x, dict)}


def diff_contracts(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """두 계약 dict의 차이. 금액·값은 계산하지 않고 적힌 값만 비교한다."""
    field_changes = []
    for field in CONTRACT_FIELDS:
        b, a = before.get(field), after.get(field)
        if b != a:
            field_changes.append({"field": field, "before": b, "after": a})
    bc, ac = _clauses(before), _clauses(after)
    added = [ac[k] for k in ac if k not in bc]
    removed = [bc[k] for k in bc if k not in ac]
    changed = []
    same = 0
    for k in ac:
        if k in bc:
            b, a = bc[k], ac[k]
            if (b.get("title"), b.get("text")) != (a.get("title"), a.get("text")):
                changed.append(
                    {
                        "clause_id": k,
                        "before": {"title": b.get("title"), "text": b.get("text")},
                        "after": {"title": a.get("title"), "text": a.get("text")},
                    }
                )
            else:
                same += 1
    return {
        "field_changes": field_changes,
        "clauses": {
            "added": added,
            "removed": removed,
            "changed": changed,
            "unchanged": same,
            "unpaired_note": "clause_id가 같은 조항끼리만 비교해요. "
            "짝이 없으면 추가·삭제로 따로 셉니다",
        },
        "identical": not field_changes and not added and not removed and not changed,
    }


def compare_versions(store, pass_id: str, from_version: int, to_version: int) -> dict[str, Any]:
    a = get_snapshot(store, pass_id, from_version)
    b = get_snapshot(store, pass_id, to_version)
    available = [v["version"] for v in list_versions(store, pass_id)]
    missing = [v for v, snap in ((from_version, a), (to_version, b)) if snap is None]
    if missing:
        return {
            "error": "version_not_found",
            "detail": f"계약 버전 스냅샷이 없어요: {missing}",
            "available_versions": available,
        }
    assert a is not None and b is not None
    diff = diff_contracts(copy.deepcopy(a["contract"]), copy.deepcopy(b["contract"]))
    return {
        "pass_id": pass_id,
        "from_version": from_version,
        "to_version": to_version,
        "from_saved_at": a.get("saved_at"),
        "to_saved_at": b.get("saved_at"),
        "available_versions": available,
        **diff,
    }

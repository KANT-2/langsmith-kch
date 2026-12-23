"""B~H 공용 도우미 — 문서 읽기/쓰기, 이름·번호 정규화, 기준일 법령 연결.

- 저장소 밖에서는 store 메서드로만 읽고 쓴다 (tests/test_store_interface.py 규칙)
- 법령 연결은 data/sources 코퍼스의 시행일(effective_from/effective_until)을 기준일(as_of)과
  비교해, 기준일에 시행 중인 판본만 근거로 돌려준다. 시행 중이 아니면 in_force=False로 알린다
  (근거로 쓰지 않는다 — 추측 금지).
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

_DASH = "[-‐‑‒–—−]"
_BIZ_NO = re.compile(rf"(?<!\d)(\d{{3}})\s*{_DASH}?\s*(\d{{2}})\s*{_DASH}?\s*(\d{{5}})(?!\d)")
_CONTRACT_NO = re.compile(
    r"(?:계약|회원|이용권|접수|관리)\s*번호\s*[:：]?\s*([A-Za-z0-9][A-Za-z0-9\-_]{2,24})"
)
_WON = re.compile(r"([0-9][0-9,\.]{2,})\s*원")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_DAYS_BEFORE = re.compile(
    r"(?:만료일|종료일|청구일|이용\s*개시일|해지일|예정일)?\s*(\d{1,3})\s*일\s*전"
)


def now_kst() -> datetime:
    from app.approval.store import now

    return now()


def as_date(value: date | datetime | str | None) -> date | None:
    """date/datetime/'YYYY-MM-DD' → date. 못 읽으면 None (지어내지 않는다)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(KST).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    m = re.match(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def iso_dt(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=KST)
        return value.astimezone(KST).isoformat()
    return value.isoformat()


def compact(text: str) -> str:
    """비교용: 소문자, 공백·기호 제거."""
    return re.sub(r"[\s·.,:;()\[\]\-_/]+", "", (text or "").lower())


def name_matches(left: str | None, right: str | None) -> bool:
    """업체명 비교. 한쪽이 다른 쪽을 포함하면 같은 업체로 본다 (지점 표기가 다를 수 있어서).

    예: 'A필라테스 연남점' ↔ 'A필라테스' → True. 'B필라테스' → False.
    """
    a, b = compact(left or ""), compact(right or "")
    if not a or not b:
        return False
    return a in b or b in a


def biz_digits(value: str | None) -> str | None:
    """사업자번호에서 숫자 10자리만. 아니면 None."""
    digits = re.sub(r"\D", "", value or "")
    return digits if len(digits) == 10 else None


def biz_from_text(text: str | None) -> str | None:
    if not text:
        return None
    m = _BIZ_NO.search(text)
    if not m:
        return None
    return m.group(1) + m.group(2) + m.group(3)


def contract_no_from_text(text: str | None) -> str | None:
    if not text:
        return None
    m = _CONTRACT_NO.search(text)
    return m.group(1) if m else None


def parse_won(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    m = _WON.search(str(value))
    if m:
        digits = re.sub(r"[^\d]", "", m.group(1))
        return int(digits) if digits else None
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def pct_values(text: str) -> list[float]:
    return [float(m.group(1)) for m in _PCT.finditer(text or "")]


def days_before(text: str) -> int | None:
    m = _DAYS_BEFORE.search(text or "")
    return int(m.group(1)) if m else None


def content_hash(*parts: Any) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def doc_items(store, kind: str) -> list[dict[str, Any]]:
    """kind 문서를 [{**body, '_doc_id':..., '_version':...}]로. 넣은 순서."""
    out = []
    for doc_id, version, body in store.list_docs(kind):
        out.append({**body, "_doc_id": doc_id, "_version": version})
    return out


def strip_meta(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if k not in ("_doc_id", "_version")}


def public(body: dict[str, Any]) -> dict[str, Any]:
    """화면·API 응답용: 내부 메타(_doc_id/_version) 제거."""
    return strip_meta(body)


def excerpt(text: str | None, limit: int = 160) -> str:
    clean = " ".join((text or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


# ---------------------------------------------------------------- 기준일 법령 연결

_SOURCE_DIRS = ("laws", "standard_terms", "dispute_criteria", "guides")


def _sources_root() -> Path:
    from app.verify.citations import default_sources_dir

    return Path(default_sources_dir())


@functools.lru_cache(maxsize=128)
def _load_source(source_id: str) -> dict[str, Any] | None:
    root = _sources_root()
    for sub in _SOURCE_DIRS:
        path = root / sub / f"{source_id}.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    return None


def _in_force(start: str | None, end: str | None, as_of: date) -> bool:
    day = as_of.isoformat()
    return (start is None or start <= day) and (end is None or end > day)


def law_ref(source_id: str, article_ids: list[str] | None, *, as_of: date) -> dict[str, Any]:
    """기준일(as_of)에 시행 중인 법령·약관·분쟁기준·안내 조항을 돌려준다.

    시행 기간이 기준일을 포함하지 않거나 폐지된 자료는 in_force=False, articles=[]로 알린다
    (그 판본을 근거로 쓰지 않는다).
    """
    src = _load_source(source_id)
    base: dict[str, Any] = {
        "source_id": source_id,
        "applied_as_of": as_of.isoformat(),
        "in_force": False,
        "articles": [],
    }
    if src is None:
        return {**base, "found": False, "note": "코퍼스에 없는 출처예요"}
    meta = {
        "found": True,
        "title": src.get("title"),
        "kind": src.get("kind"),
        "version": src.get("version"),
        "effective_from": src.get("effective_from"),
        "effective_until": src.get("effective_until"),
        "repealed": bool(src.get("repealed")),
        "url": src.get("url"),
        "retrieved_at": src.get("retrieved_at"),
    }
    if src.get("repealed") or not _in_force(
        src.get("effective_from"), src.get("effective_until"), as_of
    ):
        return {
            **base,
            **meta,
            "note": f"기준일 {as_of.isoformat()}에 시행 중인 판본이 아니에요",
        }
    wanted = set(article_ids or [])
    articles = []
    for a in src.get("articles", []):
        if wanted and a.get("article_id") not in wanted:
            continue
        articles.append(
            {
                "article_id": a.get("article_id"),
                "article": a.get("article"),
                "heading": a.get("heading"),
                "text": a.get("text"),
                "claims": a.get("claims") or [],
            }
        )
    return {**base, **meta, "in_force": True, "articles": articles}


def law_links(refs: list[tuple[str, list[str]]], *, as_of: date) -> list[dict[str, Any]]:
    """[(source_id, [article_id,...]), ...] → 법령 연결 목록 (기준일 검증 포함)."""
    return [law_ref(sid, aids, as_of=as_of) for sid, aids in refs]


def closure_cases(store):
    """확인된 폐업 공지 사건. 소문처럼 확인되지 않은 소식과 정정된 판단은 뺀다."""
    from app.schemas import Decision, NoticeType

    for case in store.list_cases():
        cls = case.classification
        if (
            cls is not None
            and cls.notice_type is NoticeType.CLOSURE
            and case.decision is Decision.ACTION
            and store.successor_case(case.case_id) is None
        ):
            yield case

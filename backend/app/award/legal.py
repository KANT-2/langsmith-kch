"""법령·표준약관 근거를 '적용 기준일' 기준으로 읽는 도우미 (P0-02).

- `data/sources/<category>/<source_id>.json` 원문만 읽는다 (추측·가짜 조문 생성 없음).
- 기준일(as_of)에 시행 중이 아닌 조문(시행 전·종료·폐지)은 근거로 쓰지 않고 상태만 남긴다.
- 인용 문장은 원문 텍스트 그대로 넣고, `verify.citations.validate_citations`로 한 번 더 대조한다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.schemas import Citation
from app.verify.citations import FileCorpus, validate_citations


@dataclass(frozen=True)
class LegalArticle:
    source_id: str
    source_title: str
    source_kind: str
    version: str | None
    effective_from: date | None
    effective_until: date | None
    repealed: bool
    article_id: str
    article: str
    heading: str
    text: str
    claims: tuple[str, ...]


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _sources_root() -> Path:
    return Path(get_settings().rag_sources_dir)


@lru_cache(maxsize=8)
def _load(root_str: str, _mtime: float) -> dict[str, list[LegalArticle]]:
    root = Path(root_str)
    by_source: dict[str, list[LegalArticle]] = {}
    for path in sorted(root.glob("*/*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            sid = str(doc["source_id"])
            arts = doc.get("articles") or []
            title = str(doc.get("title") or sid)
            kind = str(doc.get("kind") or path.parent.name)
            version = str(doc["version"]) if doc.get("version") not in (None, "") else None
            eff_from = _parse_date(doc.get("effective_from"))
            eff_until = _parse_date(doc.get("effective_until"))
            repealed = doc.get("repealed") is True
        except (OSError, ValueError, KeyError, TypeError):
            continue
        rows: list[LegalArticle] = []
        for a in arts:
            if not isinstance(a, dict):
                continue
            rows.append(
                LegalArticle(
                    source_id=sid,
                    source_title=title,
                    source_kind=kind,
                    version=version,
                    effective_from=eff_from,
                    effective_until=eff_until,
                    repealed=repealed,
                    article_id=str(a.get("article_id") or ""),
                    article=str(a.get("article") or ""),
                    heading=str(a.get("heading") or ""),
                    text=str(a.get("text") or ""),
                    claims=tuple(str(c) for c in (a.get("claims") or [])),
                )
            )
        by_source[sid] = rows
    return by_source


def _all() -> dict[str, list[LegalArticle]]:
    root = _sources_root()
    try:
        mtime = max((p.stat().st_mtime for p in root.glob("*/*.json")), default=0.0)
    except OSError:
        mtime = 0.0
    return _load(str(root), mtime)


def _status(src: LegalArticle, as_of: date) -> str:
    if src.effective_from is None:
        return "invalid_dates"
    if src.repealed:
        return "repealed"
    if as_of < src.effective_from:
        return "not_yet_effective"
    if src.effective_until is not None and as_of >= src.effective_until:
        return "expired"
    return "in_force"


def find_article(source_id: str, article_id: str) -> LegalArticle | None:
    for a in _all().get(source_id, []):
        if a.article_id == article_id:
            return a
    return None


def find_by_claim(claim: str) -> list[LegalArticle]:
    return [a for rows in _all().values() for a in rows if claim in a.claims]


def basis_ref(
    source_id: str,
    article_id: str,
    as_of: date,
    *,
    why: str | None = None,
) -> dict[str, Any] | None:
    """기준일 관점의 단일 근거. 없는 조문이면 None. 시행 중이 아니면 status에 그 사유가 남는다."""
    art = find_article(source_id, article_id)
    if art is None:
        return None
    status = _status(art, as_of)
    out: dict[str, Any] = {
        "source_id": art.source_id,
        "title": art.source_title,
        "kind": art.source_kind,
        "article_id": art.article_id,
        "article": art.article,
        "heading": art.heading,
        "quote": art.text,
        "source_version": art.version,
        "effective_from": art.effective_from.isoformat() if art.effective_from else None,
        "effective_until": art.effective_until.isoformat() if art.effective_until else None,
        "repealed": art.repealed,
        "as_of": as_of.isoformat(),
        "status": status,
        "in_force_at_as_of": status == "in_force",
        "verified": False,
    }
    if why:
        out["why"] = why
    out["verified"], out["verify_error"] = _verify(art, as_of)
    return out


def _verify(art: LegalArticle, as_of: date) -> tuple[bool, str | None]:
    """원문 대조(verify.citations)를 같은 기준일로 한 번 더 통과시킨다."""
    corpus = FileCorpus(_sources_root())
    citation = Citation(
        citation_id=f"award:{art.source_id}:{art.article_id}",
        source_id=art.source_id,
        article=art.article,
        quote=art.text,
        source_version=art.version,
    )
    check = validate_citations([citation], as_of=as_of, corpus=corpus)
    if check.passed:
        return True, None
    return False, str(check.rejected[0][1].value) if check.rejected else "unknown"


def refs_for(
    items: list[tuple[str, str, str | None]],
    as_of: date,
    *,
    keep_out_of_force: bool = True,
) -> list[dict[str, Any]]:
    """(source_id, article_id, why) 목록 → 근거 목록. 없는 조문은 건너뛴다."""
    out: list[dict[str, Any]] = []
    for source_id, article_id, why in items:
        ref = basis_ref(source_id, article_id, as_of, why=why)
        if ref is None:
            continue
        if not keep_out_of_force and not ref["in_force_at_as_of"]:
            continue
        out.append(ref)
    return out


def sources_status(as_of: date) -> list[dict[str, Any]]:
    """이 분석에 쓰는 법령·약관 문서의 기준일 시행 상태 요약."""
    rows: list[dict[str, Any]] = []
    for sid, arts in sorted(_all().items()):
        if not arts:
            continue
        first = arts[0]
        status = _status(first, as_of)
        if status != "in_force":
            continue
        rows.append(
            {
                "source_id": sid,
                "title": first.source_title,
                "kind": first.source_kind,
                "version": first.version,
                "effective_from": first.effective_from.isoformat()
                if first.effective_from
                else None,
                "article_count": len(arts),
            }
        )
    return rows

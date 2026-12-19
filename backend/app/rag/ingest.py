"""코퍼스 적재와 조항 단위 청킹.

입력: ``data/sources/<category>/<source_id>.json``
    {source_id, title, kind, issuer, url, version, effective_from, effective_until, repealed,
     retrieved_at, license, articles: [{article_id, article, heading, text, applies_to, claims}]}

- 한 조항 = 한 청크가 기본. 조항이 ``max_chars``보다 길면 항(①②… / 제N항) 단위로,
  그래도 길면 호(1. 2. …) 단위로 나눈다. 나눈 청크의 글은 원문 조항의 부분 문자열 그대로다
  (근거 검증이 "원문에 정확히 있는 문장"을 찾으므로 글을 고치거나 붙이지 않는다).
- 문서 메타데이터(문서 ID·버전·시행일·폐지·출처)는 모든 청크에 복사한다.
- 형식이 틀린 파일은 고치거나 추측하지 않고 ``CorpusError``로 멈춘다.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DEFAULT_MAX_CHARS = 700

DOC_REQUIRED = ("source_id", "title", "kind", "version", "effective_from", "articles")
ARTICLE_REQUIRED = ("article_id", "text")

# 항 표시: 원문자 ①~⑳ 또는 줄 앞의 "제N항"
_PARAGRAPH = re.compile(r"(?m)(?=[①-⑳])|(?=^\s*제\s*\d+\s*항)")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
# 호 표시: 줄 앞의 "1." "2." …
_ITEM = re.compile(r"(?m)(?=^\s*\d+\.\s)")


class CorpusError(ValueError):
    """코퍼스 파일 형식 오류. 메시지에 파일과 이유가 들어간다."""


@dataclass(frozen=True)
class Chunk:
    """검색 단위 하나. ``id``는 코퍼스 전체에서 유일하다."""

    id: str  # 조항 전체면 article_id, 나눈 청크면 "<article_id>#p<n>" / "#p<n>i<m>"
    text: str
    document_id: str  # = source_id
    article: str  # 사람이 읽는 위치, 예: "제16조 제2항"
    heading: str
    title: str
    kind: str
    issuer: str
    url: str
    version: str
    effective_from: str  # "YYYY-MM-DD"
    effective_until: str | None  # 이 날부터 효력 없음 (exclusive), 없으면 None
    repealed: bool
    license: str
    category: str
    parent_article_id: str  # 나누기 전 조항 ID
    claims: tuple[str, ...] = ()
    applies_to: tuple[str, ...] = ()
    contradicts: tuple[str, ...] = ()

    def in_force(self, as_of: date) -> bool:
        """PR #20 ``Evidence.in_force``와 같은 규칙: 시작일 포함, 종료일 제외, 폐지면 무효."""
        if self.repealed:
            return False
        if date.fromisoformat(self.effective_from) > as_of:
            return False
        return self.effective_until is None or as_of < date.fromisoformat(self.effective_until)


@dataclass(frozen=True)
class Document:
    source_id: str
    category: str
    path: Path
    meta: dict
    articles: tuple[dict, ...] = field(default_factory=tuple)


def _err(path: Path | str, msg: str) -> CorpusError:
    return CorpusError(f"{path}: {msg}")


def _iso(path, where: str, value, *, optional: bool = False) -> str | None:
    if value in (None, "") and optional:
        return None
    if not isinstance(value, str):
        raise _err(path, f"{where}: 날짜는 'YYYY-MM-DD' 문자열이어야 함")
    try:
        date.fromisoformat(value)
    except ValueError as e:
        raise _err(path, f"{where}: 날짜 형식 오류 {value!r}") from e
    return value


def _str_list(path, where: str, value) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise _err(path, f"{where}: 문자열 목록이어야 함")
    return tuple(value)


def load_document(path: Path) -> Document:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise _err(path, f"JSON 파싱 실패: {e}") from e
    if not isinstance(data, dict):
        raise _err(path, "최상위가 객체가 아님")
    missing = [f for f in DOC_REQUIRED if data.get(f) in (None, "", [])]
    if missing:
        raise _err(path, "필수 필드 없음: " + ", ".join(missing))
    if data["source_id"] != path.stem:
        raise _err(path, f"source_id {data['source_id']!r}가 파일 이름과 다름")
    _iso(path, "effective_from", data["effective_from"])
    _iso(path, "effective_until", data.get("effective_until"), optional=True)
    if data.get("effective_until") and data["effective_until"] < data["effective_from"]:
        raise _err(path, "effective_until이 effective_from보다 앞섬")
    if data.get("repealed") is not None and type(data["repealed"]) is not bool:
        raise _err(path, "repealed는 true/false")
    if not isinstance(data["articles"], list):
        raise _err(path, "articles는 목록이어야 함")
    for i, art in enumerate(data["articles"]):
        if not isinstance(art, dict):
            raise _err(path, f"articles[{i}]가 객체가 아님")
        miss = [f for f in ARTICLE_REQUIRED if not isinstance(art.get(f), str) or not art[f]]
        if miss:
            raise _err(path, f"articles[{i}] 필수 필드 없음: " + ", ".join(miss))
        for key in ("claims", "applies_to", "contradicts"):
            _str_list(path, f"articles[{i}].{key}", art.get(key))
    meta = {k: v for k, v in data.items() if k != "articles"}
    return Document(data["source_id"], path.parent.name, path, meta, tuple(data["articles"]))


def iter_document_paths(root: Path) -> list[Path]:
    """``<root>/<category>/<source_id>.json``만 읽는다 (README·.gitkeep 등은 무시)."""
    return sorted(p for p in Path(root).glob("*/*.json") if p.is_file())


def load_corpus(root: Path) -> list[Document]:
    docs, seen = [], {}
    for path in iter_document_paths(root):
        doc = load_document(path)
        if doc.source_id in seen:
            raise _err(path, f"source_id 중복 (먼저: {seen[doc.source_id]})")
        seen[doc.source_id] = path
        docs.append(doc)
    return docs


def _split(text: str, pattern: re.Pattern) -> list[str]:
    parts = [p for p in pattern.split(text) if p.strip()]
    return parts if len(parts) > 1 else [text]


def _paragraph_label(part: str) -> str | None:
    s = part.lstrip()
    if s and s[0] in _CIRCLED:
        return f"제{_CIRCLED.index(s[0]) + 1}항"
    m = re.match(r"제\s*(\d+)\s*항", s)
    return f"제{m.group(1)}항" if m else None


def _item_label(part: str) -> str | None:
    m = re.match(r"\s*(\d+)\.\s", part)
    return f"제{m.group(1)}호" if m else None


def _pieces(text: str, max_chars: int) -> list[tuple[str, str | None, str | None]]:
    """(조각 글, 항 이름, 호 이름). 조각은 원문의 부분 문자열(앞뒤 공백만 제거)."""
    if len(text) <= max_chars:
        return [(text, None, None)]
    out = []
    for para in _split(text, _PARAGRAPH):
        plabel = _paragraph_label(para)
        if len(para) <= max_chars:
            out.append((para.strip(), plabel, None))
            continue
        items = _split(para, _ITEM)
        if len(items) == 1:  # 더 나눌 표시가 없으면 길어도 그대로 둔다 (임의로 자르지 않음)
            out.append((para.strip(), plabel, None))
            continue
        for item in items:
            out.append((item.strip(), plabel, _item_label(item)))
    return out


def chunk_document(doc: Document, *, max_chars: int = DEFAULT_MAX_CHARS) -> list[Chunk]:
    m = doc.meta
    chunks = []
    for art in doc.articles:
        aid, text = art["article_id"], art["text"]
        label = art.get("article") or aid
        pieces = _pieces(text, max_chars)
        p_no = 0
        for i, (piece, plabel, ilabel) in enumerate(pieces):
            if len(pieces) == 1:
                cid = aid
            else:
                if ilabel is None or i == 0 or pieces[i - 1][1] != plabel:
                    p_no += 1
                cid = f"{aid}#p{p_no}" + (f"i{ilabel[1:-1]}" if ilabel else "")
            where = " ".join(x for x in (label, plabel, ilabel) if x)
            chunks.append(
                Chunk(
                    id=cid,
                    text=piece,
                    document_id=doc.source_id,
                    article=where,
                    heading=art.get("heading") or "",
                    title=m["title"],
                    kind=m["kind"],
                    issuer=m.get("issuer") or "",
                    url=m.get("url") or "",
                    version=str(m["version"]),
                    # 조항별 시행일·폐지가 있으면 그것이 우선 (부칙으로 늦게 시행되는 조항 등)
                    effective_from=art.get("effective_from") or m["effective_from"],
                    effective_until=art.get("effective_until") or m.get("effective_until") or None,
                    repealed=bool(art.get("repealed", m.get("repealed", False))),
                    license=m.get("license") or "",
                    category=doc.category,
                    parent_article_id=aid,
                    claims=tuple(art.get("claims") or ()),
                    applies_to=tuple(art.get("applies_to") or ()),
                    contradicts=tuple(art.get("contradicts") or ()),
                )
            )
    return chunks


def chunk_corpus(docs: Iterable[Document], *, max_chars: int = DEFAULT_MAX_CHARS) -> list[Chunk]:
    """모든 문서를 청킹한다. 청크 ID가 겹치면(=article_id가 문서끼리 겹치면) 멈춘다:
    근거 검증(PR #20)은 ID로 원문을 찾으므로 ID가 겹치면 엉뚱한 조항을 인용하게 된다."""
    chunks, owner = [], {}
    for doc in docs:
        for c in chunk_document(doc, max_chars=max_chars):
            if c.id in owner:
                raise _err(doc.path, f"청크 ID 중복 {c.id!r} (먼저: {owner[c.id]})")
            owner[c.id] = doc.source_id
            chunks.append(c)
    return chunks

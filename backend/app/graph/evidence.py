"""근거 조항 찾기·검증 — 그래프의 근거 검색 노드와 승인 직전 확인이 함께 쓴다.

- 찾기: 경로마다 검색기(app/rag, #30)로 조항을 찾고, 그 경로의 claims 태그가 붙은 조항만 고른다.
  조항 원문의 첫 문장을 그대로 인용으로 만든다 (고치지 않음)
- 검증: 인용 검증(app/verify/citations.py, #29)을 data/sources 원문 파일로 돌린다.
  검색 색인과 따로 원문 파일을 다시 읽어 대조한다. 통과한 인용만 요청서에 붙는다
- 근거가 없는 경로는 요청서에 MISSING_EVIDENCE가 남아 승인되지 않는다 (409 incomplete).
  어느 경로에도 근거가 없으면 그래프가 HOLD(citation_not_verified)로 둔다
- 계약서 인용: 승계(S03)·영향 있는 휴업(S09-B) 요청서는 검색 대신 내 계약서 조항(양도·휴업)을
  인용으로 붙이고 계약서 원문(ContractCorpus)과 대조한다. source_id는 "contract:<pass_id>"
- 검색기·코퍼스는 처음 쓸 때 만든다. 만들다 실패하면 근거 없음으로 본다 (통과로 치지 않음)

인용 ID는 "<경로>/<조항 청크 ID>~<문장 해시>". 같은 조항·같은 문장이면 같은 ID라 결정적이고,
규칙 작성기는 앞의 경로로 자기 경로의 인용을 고른다.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.rag.search import HybridSearcher, today_kst
from app.rag.tools import build_searcher, citation_id_for, to_citation
from app.schemas import Citation, Pass, Route
from app.verify.citations import (
    ContractCorpus,
    FileCorpus,
    contract_source_id,
    validate_citations,
)

log = logging.getLogger(__name__)

# 경로 → (검색 질의, 근거로 받는 claims 태그). 태그 뜻은 data/README.md
# 보증기관 청구를 뒷받침하는 조항은 코퍼스에 아직 없다 → 그 경로는 근거 없음으로 남는다
ROUTE_QUERY: dict[Route, tuple[str, frozenset[str]]] = {
    Route.CARD_COMPANY: (
        "센터 운영 종료로 남은 할부금 지급 거절 항변권 신용제공자",
        frozenset({"installment_defense"}),
    ),
    Route.BUSINESS: (
        "사업자 사정으로 운영 종료 계약 해지 남은 이용료 환급",
        frozenset({"refund_basis"}),
    ),
    Route.GUARANTOR: ("선수금 보증 청구", frozenset()),
    Route.SUCCESSOR: (
        "사업장 이전 승계로 이용이 곤란한 경우 계약 해지 환급",
        frozenset({"remedy_basis", "refund_basis"}),
    ),
}
PER_ROUTE = 2  # 경로마다 붙일 인용 수
SEARCH_K = 8  # 태그로 거르기 전에 받아 볼 조항 수
MAX_QUOTE = 200
MISSING_EVIDENCE = "근거 조항 (원문에서 확인된 조항을 찾지 못했어요)"


def quote_of(text: str) -> str:
    """조항 원문의 첫 줄, 길면 첫 문장. 원문의 부분 문자열 그대로다."""
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if len(line) > MAX_QUOTE and (end := line.find("다.")) != -1:
        line = line[: end + 2]
    return line


@dataclass
class RouteEvidence:
    """경로마다 검증을 통과한 인용. notes는 기록용 (검색 모드, 거부 사유 등)."""

    by_route: dict[Route, list[Citation]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def all(self) -> list[Citation]:
        return [c for cs in self.by_route.values() for c in cs]

    def missing(self, routes: Iterable[Route]) -> list[Route]:
        return [r for r in routes if not self.by_route.get(r)]


# 계약서 조항 고르기 (제목+본문에 이 말이 있는 조항). 승계·휴업 공지는 법·약관보다
# 내 계약서 조항이 직접 근거다 (PR #35 코멘트: S03 → c3, S09-B → c9)
SUCCESSION_CLAUSE = re.compile(r"양도|승계|인수")
SUSPENSION_CLAUSE = re.compile(r"휴업|휴관")
# 운영 종료(S01) 센터 요청서: 계약서 환불 조항 중 '센터 사정으로 수업을 못 하면 환급' 문장만.
# 회원 사정 해지 공제 문장은 인용하지 않는다 (종료와 무관)
REFUND_CLAUSE = re.compile(r"환급|환불")
REFUND_SENTENCE = re.compile(
    r"(?:센터|사업자)\s*(?:의\s*)?사정|제공할\s*수\s*없|운영을?\s*(?:종료|중단)"
)
_SENTENCE = re.compile(r"[^.!?]*?(?:다\.|[.!?])|[^.!?]+$")
_LEADING_NOTE = re.compile(r"^\s*\([^)]*\)\s*")  # "(가상 계약서) " 같은 앞 머리표


def _contract_quote(text: str, sentence: re.Pattern[str] | None) -> str | None:
    """조항 인용문. sentence가 있으면 그 말이 든 첫 문장만, 없으면 조항 첫 줄 전체."""
    body = _LEADING_NOTE.sub("", text)
    if sentence is None:
        return quote_of(body)
    for m in _SENTENCE.finditer(body):
        if sentence.search(s := m.group(0).strip()):
            return s
    return None


def contract_citations(
    p: Pass,
    route: Route,
    clause: re.Pattern[str],
    as_of: date | None = None,
    sentence: re.Pattern[str] | None = None,
) -> RouteEvidence:
    """계약서에서 그 말이 든 조항을 인용으로 만들고 계약서 원문과 대조한다 (검색기 없이).

    sentence를 주면 그 말이 든 문장이 있는 조항만, 그 문장만 인용한다.
    """
    ev, day = RouteEvidence(), as_of or today_kst()
    sid = contract_source_id(p.pass_id)
    cands = [
        Citation(
            citation_id=f"{route.value}/{sid}:{c.clause_id}",
            source_id=sid,
            article=c.clause_id,
            quote=quote,
            source_version=str(p.contract.version),
        )
        for c in p.contract.clauses
        if clause.search(f"{c.title} {c.text}") and (quote := _contract_quote(c.text, sentence))
    ][:PER_ROUTE]
    if not cands:
        ev.notes.append(f"{route.value}: 계약서에 맞는 조항이 없음")
        return ev
    check = validate_citations(cands, as_of=day, corpus=ContractCorpus.from_pass(p))
    ev.notes.extend(f"{route.value}: {cid} 거부 ({why})" for cid, why in check.rejected)
    if check.passed:
        ev.by_route[route] = list(check.passed)
    return ev


class EvidenceFinder:
    """검색기 + 원문 코퍼스. 앱에 하나 두고 세션끼리 같이 쓴다 (읽기만 함)."""

    def __init__(self, sources_dir: Path, *, embedder: object = "env") -> None:
        self.sources_dir = Path(sources_dir)
        self._embedder = embedder
        self._lock = threading.Lock()
        self._searcher: HybridSearcher | None = None
        self._corpus: FileCorpus | None = None

    def searcher(self) -> HybridSearcher:
        with self._lock:
            if self._searcher is None:
                self._searcher = build_searcher(self.sources_dir, embedder=self._embedder)
            return self._searcher

    def corpus(self) -> FileCorpus:
        with self._lock:
            if self._corpus is None:
                self._corpus = FileCorpus(self.sources_dir)
                for path, why in self._corpus.errors:
                    log.warning("근거 원문 파일을 싣지 못함: %s (%s)", path, why)
            return self._corpus

    def find(self, routes: Iterable[Route], as_of: date | None = None) -> RouteEvidence:
        """경로마다 근거를 찾아 검증한다. 예외를 던지지 않는다 (실패는 근거 없음 + notes)."""
        day = as_of or today_kst()
        ev = RouteEvidence()
        try:
            searcher, corpus = self.searcher(), self.corpus()
        except Exception as e:
            ev.notes.append(f"근거 검색 준비 실패: {type(e).__name__}")
            log.exception("근거 검색 준비 실패")
            return ev
        for route in routes:
            query, claims = ROUTE_QUERY.get(route, ("", frozenset()))
            if not claims:
                ev.notes.append(f"{route.value}: 근거로 쓸 조항 분류가 아직 없음")
                continue
            try:
                res = searcher.search(query, SEARCH_K, applies_to=["pass"], as_of=day)
            except Exception as e:
                ev.notes.append(f"{route.value}: 검색 실패 ({type(e).__name__})")
                continue
            ev.notes.extend(f"{route.value}: {n}" for n in res.notes)
            cands: list[Citation] = []
            for row in res.rows:
                if not claims & set(row.get("claims") or ()):
                    continue
                quote = quote_of(row.get("text") or "")
                cid = f"{route.value}/{citation_id_for(row, quote)}"
                try:
                    cands.append(to_citation(row, quote, citation_id=cid))
                except ValueError:
                    continue
                if len(cands) == PER_ROUTE:
                    break
            check = validate_citations(cands, as_of=day, corpus=corpus)
            ev.notes.extend(f"{route.value}: {cid} 거부 ({why})" for cid, why in check.rejected)
            if check.passed:
                ev.by_route[route] = list(check.passed)
        return ev

    def verify(self, citations: Iterable[Citation], as_of: date | None = None) -> list[str]:
        """승인 직전 확인. 문제 목록을 돌려준다 (비면 통과). 인용이 없어도 문제다."""
        items = list(citations)
        if not items:
            return ["근거 인용이 없어요"]
        try:
            check = validate_citations(items, as_of=as_of or today_kst(), corpus=self.corpus())
        except Exception as e:
            return [f"인용 검증 실행 실패: {type(e).__name__}"]
        return [f"{cid}: {why.value}" for cid, why in check.rejected]

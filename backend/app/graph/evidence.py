"""근거 조항 찾기·검증 — 그래프의 근거 검색 노드와 승인 직전 확인이 함께 쓴다.

- 찾기: 경로·업종마다 붙일 조항을 필수 조항 표(required_clauses)로 정하고 원문 파일에서 인용한다.
  표에 줄 고르기가 있으면 그 줄만 (약관 환급 기준표의 '사업자 책임·개시일 이후' 행 등),
  없으면 첫 줄.
  검색기(app/rag, #30)는 확인용: 표의 조항이 검색 상위에 왔는지 기록한다 (사용자 결정 12/18)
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
from app.rag.tools import build_searcher, citation_id_for
from app.schemas import Citation, Pass, Route
from app.verify.citations import (
    ContractCorpus,
    FileCorpus,
    contract_source_id,
    validate_citations,
)

log = logging.getLogger(__name__)

# 경로 → 검색 질의 (검색은 확인용: 필수 조항이 상위에 오는지 기록)
ROUTE_QUERY: dict[Route, str] = {
    Route.CARD_COMPANY: "센터 운영 종료로 남은 할부금 지급 거절 항변권 신용제공자",
    Route.BUSINESS: "사업자 사정으로 운영 종료 계약 해지 남은 이용료 환급",
}
PER_ROUTE = 2  # 계약서 조항 인용: 경로마다 붙일 수
SEARCH_K = 8  # 검색 확인: 상위 몇 개 안에 필수 조항이 있는지
MAX_QUOTE = 200
MISSING_EVIDENCE = "근거 조항 (원문에서 확인된 조항을 찾지 못했어요)"


@dataclass(frozen=True)
class ClauseSpec:
    """요청서에 붙일 조항 하나. line이 있으면 조항 안에서 그 말이 든 줄만 인용한다."""

    article_id: str  # data/sources 조항 ID, 예: "installment_act:art16-p2"
    line: re.Pattern[str] | None = None
    article: str | None = None  # 인용에 적을 조항 위치 (없으면 원문 표기 그대로)


# 요가·필라테스는 체육시설업이 아니다 (dispute_criteria_sports 【참고】: 체육시설업법상 미포함).
# 그래서 요가·필라테스 이용권에는 요가ㆍ필라테스 표준약관을, 그 밖에는 체육시설업 기준을 쓴다
# 요가 용품('요가매트 쇼핑몰')은 요가 수업이 아니다 (리뷰 011 #42)
_YOGA_PILATES = re.compile(
    r"필라테스|요가(?!\s*(?:매트|복|용품|웨어|블록|링|타월|양말|쇼핑|몰|의류|스토어|샵|숍))"
)


def required_clauses(route: Route, p: Pass) -> list[ClauseSpec]:
    """운영 종료(S01) 경로마다 붙여야 할 법·약관 조항 (#35 리뷰, 사용자 결정 12/18).

    - 카드사: 할부거래법 16조 ②(신용제공자에게 지급 거절) · ①3호(공급되지 않음) · ③(남은 할부금)
    - 센터: 업종에 맞는 환급 기준에서 '사업자 책임 + 이용 시작 전/후' 행 하나
      (이용 기록이 있으면 '이후', 0회면 '이전')
    - 보증기관·승계: 표 없음 (승계·휴업은 계약서 조항, contract_citations)
    """
    if route == Route.CARD_COMPANY:
        return [
            ClauseSpec("installment_act:art16-p2"),
            ClauseSpec(
                "installment_act:art16-p1",
                re.compile(r"^3\.\s*재화등의 전부 또는 일부가"),
                article="제16조 제1항 제3호",
            ),
            ClauseSpec("installment_act:art16-p3"),
        ]
    if route == Route.BUSINESS:
        used = p.usage.used_sessions
        after = used is None or used > 0
        if _YOGA_PILATES.search(f"{p.business.name} {p.contract.product_name}"):
            when = "이후" if after else "이전"
            row = re.compile(rf"^사업자의 책임 있는 사유.*\| 등록기간 개시일 {when} \|")
            return [ClauseSpec("yoga_pilates_terms:art9-p1", row)]
        return [
            ClauseSpec(f"dispute_criteria_sports:art4-i{2 if after else 1}"),
        ]
    return []


def _spec_citation(route: Route, spec: ClauseSpec, corpus: FileCorpus) -> Citation | None:
    """표의 조항을 원문 파일에서 찾아 인용을 만든다. 못 찾으면 None (지어내지 않음)."""
    sid = spec.article_id.split(":", 1)[0]
    src = corpus.get_source(sid)
    art = next((a for a in src.articles if a.article_id == spec.article_id), None) if src else None
    if src is None or art is None:
        return None
    if spec.line is None:
        quote = quote_of(art.text)
    else:
        quote = next(
            (ln.strip() for ln in art.text.splitlines() if spec.line.search(ln.strip())), ""
        )
    if not quote:
        return None
    row = {"id": spec.article_id}
    return Citation(
        citation_id=f"{route.value}/{citation_id_for(row, quote)}",
        source_id=sid,
        article=spec.article or art.article,
        quote=quote,
        source_version=src.version,
    )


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
# 이용 기한 단축: 계약서의 이용 기한 조항, 없으면 센터 사정 환급 조항이 근거 (12/21 정책 2)
EXPIRY_CLAUSE = re.compile(r"유효\s*기간|이용\s*기간|이용\s*기한|만료|환급|환불")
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

    def find(self, routes: Iterable[Route], p: Pass, as_of: date | None = None) -> RouteEvidence:
        """경로마다 필수 조항 표(required_clauses)의 조항을 원문에서 인용하고 검증한다.

        검색은 확인용: 같은 경로 질의로 검색해 표의 조항이 상위 SEARCH_K 안에 있었는지 기록한다
        (검색 품질 지표). 검색이 놓치거나 실패해도 인용은 원문에서 만든다.
        예외를 던지지 않는다 (실패는 근거 없음 + notes).
        """
        day = as_of or today_kst()
        ev = RouteEvidence()
        try:
            corpus = self.corpus()
        except Exception as e:
            ev.notes.append(f"근거 원문 준비 실패: {type(e).__name__}")
            log.exception("근거 원문 준비 실패")
            return ev
        for route in routes:
            specs = required_clauses(route, p)
            if not specs:
                ev.notes.append(f"{route.value}: 근거로 쓸 조항이 아직 없음")
                continue
            cands: list[Citation] = []
            for spec in specs:
                c = _spec_citation(route, spec, corpus)
                if c is None:
                    ev.notes.append(f"{route.value}: {spec.article_id} 원문에서 못 찾음")
                else:
                    cands.append(c)
            ev.notes.extend(self._search_check(route, specs, day))
            check = validate_citations(cands, as_of=day, corpus=corpus)
            ev.notes.extend(f"{route.value}: {cid} 거부 ({why})" for cid, why in check.rejected)
            if check.passed:
                ev.by_route[route] = list(check.passed)
        return ev

    def _search_check(self, route: Route, specs: list[ClauseSpec], day: date) -> list[str]:
        """표의 조항이 검색 상위에 있었는지 (기록용). 실패해도 판단에는 쓰지 않는다."""
        query = ROUTE_QUERY.get(route)
        if not query:
            return []
        try:
            res = self.searcher().search(query, SEARCH_K, applies_to=["pass"], as_of=day)
        except Exception as e:
            return [f"{route.value}: 검색 확인 실패 ({type(e).__name__})"]
        got = {str(r.get("id") or "") for r in res.rows}
        hit = [s.article_id for s in specs if any(g.startswith(s.article_id) for g in got)]
        miss = [s.article_id for s in specs if s.article_id not in hit]
        note = f"{route.value}: 검색 상위 {SEARCH_K}에 필수 조항 {len(hit)}/{len(specs)}"
        return [note + (f" (놓침: {', '.join(miss)})" if miss else "")]

    def required_issues(self, route: Route, p: Pass, citations: Iterable[Citation]) -> list[str]:
        """운영 종료(S01) 요청서가 그 경로의 필수 조항을 모두 인용했는지 (리뷰 011 #33·#42).

        표의 조항으로 인용을 다시 만들어 출처·조항 위치·인용문이 같은 것이 있어야 한다.
        다른 경로의 조항으로 바꾸거나 필수 조항(센터 약관 등)을 빼면 문제로 돌려준다.
        """
        items = list(citations)
        out = []
        for spec in required_clauses(route, p):
            try:
                want = _spec_citation(route, spec, self.corpus())
            except Exception as e:
                return [f"필수 근거 확인 실패: {type(e).__name__}"]
            if want is None or not any(
                (c.source_id, c.article, c.quote) == (want.source_id, want.article, want.quote)
                for c in items
            ):
                out.append(f"필수 근거 없음: {spec.article_id}")
        return out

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

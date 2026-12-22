"""검색 결과(후보)와 최종 판단 근거(채택 인용)를 분리해 감사 기록을 남긴다.

두 단계는 증거가 아니다 — 섞어 세지 않는다.

1. 검색 단계 (``retrieval``): 검색기가 돌려준 후보와 검색 단계 게이트
   (``app.rag.evidence_gate``)가 남긴 행. 여기 남았다고 판단 근거가 아니다.
   게이트에서 빠진 행은 판단 단계의 인용으로 쓸 수 없다.
2. 판단 단계 (``decision``): 후보 행을 ``from_search_results``로 바꿔
   ``check_grounding``(원문 일치·시행일·주장(claim) 일치·부정/불확실 표현·충돌·주입)을
   통과한 인용만 채택한다. 통과한 인용의 source_id가 ``decision.evidence_ids``다.

검색 결과 개수(``retrieval.kept_count``)와 채택 인용 수(``decision.evidence_count``)를
따로 기록하므로, "검색은 됐지만 판단 근거는 아니다"와 "판단 근거로 채택됐다"를 구분할 수 있다.
결과는 ``assurance: rules_only``이며 법적 의미 검증이 아니다(``personal_grounding`` 한계와 같다).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from app.agents.personal_grounding import (
    REQUIRED_SUPPORT,
    check_grounding,
    from_search_results,
    select_citations,
)
from app.rag.search import SearchResponse
from app.rag.tools import to_grounding_rows


def _response_parts(
    search_response: dict[str, Any] | SearchResponse,
) -> tuple[list[dict], dict | None, str | None, str | None]:
    if isinstance(search_response, SearchResponse):
        return (
            list(search_response.rows),
            search_response.gate,
            search_response.mode_used,
            search_response.as_of,
        )
    if not isinstance(search_response, dict):
        raise TypeError("search_response는 dict 또는 SearchResponse여야 함")
    rows = search_response.get("results")
    if not isinstance(rows, list):
        raise ValueError("search_response.results가 목록이 아님")
    gate = search_response.get("evidence_gate")
    if gate is not None and not isinstance(gate, dict):
        raise ValueError("search_response.evidence_gate는 dict여야 함")
    return rows, gate, search_response.get("mode_used"), search_response.get("as_of")


def split_retrieval_evidence(
    search_response: dict[str, Any] | SearchResponse,
    *,
    allowed_extra_ids: Iterable[str] = (),
) -> tuple[list[dict], dict[str, Any]]:
    """검색 응답 → (판단 단계에 넘길 수 있는 행, 검색 단계 감사 기록).

    게이트가 있으면 ``kept_ids``에 든 행만 판단 단계로 보낸다. 게이트가 없으면
    검색 후보 전체를 넘기되 ``gate_applied: False``로 남긴다(검증되지 않은 검색).
    """
    rows, gate, mode_used, as_of = _response_parts(search_response)
    candidate_ids = [str(r.get("id")) for r in rows if isinstance(r, dict)]
    extra = {str(x) for x in allowed_extra_ids}
    if gate is not None:
        kept_ids = {str(x) for x in gate.get("kept_ids") or []}
        dropped = list(gate.get("dropped") or [])
        dropped_ids = {str(d.get("id")) for d in dropped if isinstance(d, dict)}
        # 게이트가 버린 행(dropped_ids)은 allowed_extra_ids에 있어도 들이지 않는다.
        kept_rows = [
            r
            for r in rows
            if isinstance(r, dict)
            and str(r.get("id")) not in dropped_ids
            and (str(r.get("id")) in kept_ids or str(r.get("id")) in extra)
        ]
        outside = [
            str(r.get("id"))
            for r in kept_rows
            if str(r.get("id")) in extra and str(r.get("id")) not in kept_ids
        ]
    else:
        kept_ids = set(candidate_ids)
        dropped = []
        outside = []
        kept_rows = [r for r in rows if isinstance(r, dict)]
    report = {
        "mode_used": mode_used,
        "as_of": as_of,
        "gate_applied": gate is not None,
        "gate_version": (gate or {}).get("version"),
        "scope": (gate or {}).get("scope", "unknown"),
        "candidate_ids": candidate_ids,
        "kept_ids": [str(r.get("id")) for r in kept_rows],
        "dropped": dropped,
        "kept_count": len(kept_rows),
        "dropped_count": len(dropped),
        "allowed_extra_ids": sorted(extra),
        "kept_outside_retrieval": outside,
    }
    return kept_rows, report


def separate_decision_grounding(
    search_response: dict[str, Any] | SearchResponse,
    *,
    reason: str,
    as_of: date,
    agreement_type: str,
    citations: Iterable[Iterable[str]] | None = None,
    minimum_documents: int = 2,
    judge=None,
    allowed_extra_ids: Iterable[str] = (),
    suggest: bool = True,
) -> dict[str, Any]:
    """검색 후보와 최종 판단 근거를 분리해 한 번에 감사한다.

    ``citations``는 ``(source_id, quote, claim)`` 목록. ``source_id``는 검색 행의 ``id``다.
    검색 게이트를 통과하지 못한 행을 인용하면 ``citation_not_in_kept_retrieval:<id>``로
    거부하고 판단도 통과시키지 않는다. ``citations``가 None이면 판단 근거 없음
    (``no_citations``)이며, ``suggest``가 참이면 고를 수 있는 제안만 따로 붙인다.
    """
    kept_rows, retrieval = split_retrieval_evidence(
        search_response, allowed_extra_ids=allowed_extra_ids
    )
    evidence, rejected_rows = from_search_results(to_grounding_rows(kept_rows))
    kept_id_set = {str(r.get("id")) for r in kept_rows}
    extra_ids = set(retrieval["allowed_extra_ids"])

    triples: list[Any] = []
    outside_citations: list[str] = []
    for entry in citations or ():
        if isinstance(entry, (str, bytes)) or not isinstance(entry, Iterable):
            triples.append(entry)  # check_grounding가 citation_must_name_claim으로 잡는다
            continue
        vals = list(entry)
        if len(vals) != 3:
            triples.append(entry)
            continue
        source = str(vals[0])
        if source not in kept_id_set and source not in extra_ids:
            if source not in outside_citations:
                outside_citations.append(source)
            continue
        triples.append((source, vals[1], vals[2]))

    result = check_grounding(
        reason,
        triples if citations is not None else (),
        evidence,
        as_of=as_of,
        agreement_type=agreement_type,
        minimum_documents=minimum_documents,
        judge=judge,
    )
    failures = list(result.failures)
    for source in outside_citations:
        failures.append(f"citation_not_in_kept_retrieval:{source}")
    ok = result.ok and not outside_citations

    accepted_ids: list[str] = []
    for _claim, source in result.supported:
        if source not in accepted_ids:
            accepted_ids.append(source)
    # 게이트에서 빠졌거나 원문 어댑터가 거부한 행은 채택 목록에 있을 수 없다.
    accepted_ids = [s for s in accepted_ids if s in kept_id_set or s in extra_ids]

    suggestions: list[dict[str, str]] = []
    if suggest and citations is None:
        picks = select_citations(reason, evidence, as_of=as_of, agreement_type=agreement_type)
        suggestions = [{"source_id": s, "claim": c, "quote": q} for s, q, c in picks]

    unique_failures = list(dict.fromkeys(failures))
    decision = {
        "reason": reason,
        "agreement_type": agreement_type,
        "required_claims": sorted(REQUIRED_SUPPORT.get(reason, frozenset())),
        "ok": ok,
        "failures": unique_failures,
        "supported": [{"claim": c, "source_id": s} for c, s in result.supported],
        "evidence_ids": accepted_ids,
        "evidence_count": len(accepted_ids),
        "mode": result.mode,
        "assurance": result.assurance,
        "rejected_retrieval_rows": [{"id": rid, "reason": why} for rid, why in rejected_rows],
        "outside_retrieval_citations": outside_citations,
        "suggested_citations": suggestions,
    }
    unverified = [str(r.get("id")) for r in kept_rows if str(r.get("id")) not in accepted_ids]
    return {
        "separation": "retrieval_candidates_not_decision_evidence",
        "retrieval": retrieval,
        "decision": decision,
        "unverified_retrieval_ids": unverified,
    }

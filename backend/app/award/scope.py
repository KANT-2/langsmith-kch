"""조건부 18~20 범위 분리 (수상 전략 핵심 기획 20개 중 조건부 검토 항목).

18. 중고 이용권 양수 안전 검토 — 내 이용권의 양도 가능성을 '읽기 전용'으로만 확인한다.
    시장·중개 연결, 타인의 계약 정보 열람, 양수 거래 대행은 하지 않는다.
19. 주변 이용권 시세 비교 — 실제 가격 데이터 출처·라이선스·신뢰도가 확보되기 전에는 만들지 않는다.
    임의 시세를 만들어 보여 주지 않는다.
20. 가족 간 이용권 관리 — 다중 사용자 동의·권한·개인정보 분리 정책 전에는 차단한다.
    다른 사람의 계약 정보를 열람하지 않는다.

이 파일은 위 상태를 코드와 API 응답으로 명시하고, 18의 읽기 전용 검토만
기존 조항·기한 계산을 재사용해 제공한다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.award import deadlines as deadline_mod


def items() -> list[dict[str, Any]]:
    return [
        {
            "id": "18",
            "key": "resale_transfer_review",
            "title": "중고 이용권 양수 안전 검토",
            "status": "read_only_review_available",
            "implemented": True,
            "mode": "read_only",
            "summary": (
                "내 이용권을 남에게 넘길 수 있는지 계약 조항·남은 횟수·만료일만"
                " 읽기 전용으로 확인해요. "
                "중고 거래 연결, 양수인 정보 열람, 계약 변경은 하지 않아요."
            ),
            "in_scope": [
                "양도·승계 조항 유무 확인(계약서 조항 키워드)",
                "남은 횟수·만료일 확인",
                "양도 신청 마감일(계약서에 명시된 경우만)",
                "안전 점검 질문 목록 안내",
            ],
            "out_of_scope": [
                "중고 거래 플랫폼 연결·게시",
                "타인의 계약 정보 열람·조회",
                "양수 계약 체결·대금 이동",
                "양수인 신원·자격 검증",
            ],
            "guarantees": {
                "read_only": True,
                "other_user_data_access": False,
                "fake_data": False,
                "writes": [],
            },
            "roadmap_note": "S16 로드맵·S17 조건부 정책 범위 안. 제출 필수 기능보다 우선하지 않음.",
        },
        {
            "id": "19",
            "key": "market_price_comparison",
            "title": "주변 이용권 시세 비교",
            "status": "not_implemented_until_real_data",
            "implemented": False,
            "mode": "disabled",
            "summary": "실제 가격 데이터 출처·라이선스·신뢰도가 확보되지 않아 만들지 않았어요."
            " 임의 시세를 보여 주지 않아요.",
            "in_scope": [],
            "out_of_scope": [
                "임의·추정 시세 생성",
                "출처 없는 시세 표시",
                "크롤링 등 약관 위반 가능 수집",
            ],
            "guarantees": {
                "read_only": True,
                "other_user_data_access": False,
                "fake_data": False,
                "synthetic_prices": False,
            },
            "required_before_ready": [
                "시세 데이터 출처와 이용 라이선스",
                "갱신 주기·표본 수·신뢰도 공개 기준",
            ],
            "roadmap_note": "S16 로드맵·S17 조건부 정책 범위 안. 실데이터 확보 전 미구현 유지.",
        },
        {
            "id": "20",
            "key": "family_sharing",
            "title": "가족 간 이용권 관리",
            "status": "blocked_until_consent_policy",
            "implemented": False,
            "mode": "blocked",
            "summary": "다중 사용자 동의·권한·개인정보 분리 정책이 없어서"
            " 다른 사람의 계약 정보를 열람하는 기능은 제공하지 않아요.",
            "in_scope": [],
            "out_of_scope": [
                "가족·지인의 이용권·사건·요청서 열람",
                "대리 승인·대리 결제",
                "계정 간 데이터 공유",
            ],
            "guarantees": {
                "read_only": True,
                "other_user_data_access": False,
                "fake_data": False,
                "consent_policy_required": True,
            },
            "required_before_ready": [
                "관계별 접근 동의와 철회 절차",
                "권한 범위(읽기·요청·승인) 분리",
                "개인정보 제3자 제공 고지",
            ],
            "roadmap_note": "S16 로드맵·S17 조건부 정책 범위 안. 정책 전 차단 유지.",
        },
    ]


def scope_summary() -> dict[str, Any]:
    rows = items()
    return {
        "policy": "S16_roadmap_S17_conditional",
        "count": len(rows),
        "items": rows,
        "statuses": {r["id"]: r["status"] for r in rows},
        "note": (
            "18~20은 제출 필수 기능보다 우선하지 않아요."
            " 가짜 데이터·타인 정보 열람·대금 이동은 모든 항목에서 하지 않습니다."
        ),
    }


def transfer_review(store, pass_id: str, *, as_of: date | None = None) -> dict[str, Any]:
    """18번: 내 이용권 양도 가능성 읽기 전용 검토 (#101 호환 어댑터).

    양도 가능 조건·잔여 횟수·수수료·사업자 상태 같은 판단은 v15.transfer_review.review(단일 규칙)를
    쓰고(저장 없음), 이 화면은 #101 체크리스트 모양으로만 변환한다.
    """
    from app.v15 import transfer_review as tr

    p = store.get_pass(pass_id)
    if p is None:
        raise KeyError(pass_id)
    today = as_of or kst_now().astimezone(KST).date()
    try:
        canonical = tr.review(store, pass_id=pass_id, as_of=today, save=False)
    except tr.TransferError as e:
        if e.status == 404:
            raise KeyError(pass_id) from e
        raise

    clauses = deadline_mod._clause_rows(store, p)
    analyzed = canonical.get("clauses") or []
    by_id = {str(c.get("clause_id")): c for c in clauses}
    transfer_clauses = []
    for a in analyzed:
        if "transfer" not in (a.get("categories") or []):
            continue
        raw = by_id.get(str(a.get("clause_id")), {})
        transfer_clauses.append(
            {
                "clause_id": a.get("clause_id"),
                "title": a.get("title") or raw.get("title") or "",
                "quote": " ".join(str(raw.get("text") or a.get("text_excerpt") or "").split())[
                    :600
                ],
                "page": a.get("page"),
                "page_known": bool(a.get("page_known")),
            }
        )
    deadline_rows = deadline_mod.compute_deadlines(store, p, as_of=today)
    transfer_deadline = next((d for d in deadline_rows if d["kind"] == "transfer_apply"), None)
    if not canonical["transferability"]["basis"]:
        transfer_deadline = None
    remaining_block = canonical.get("remaining") or {}
    decision = canonical["transferability"]
    proof = next(iter(decision["basis"]), {})
    remaining = remaining_block.get("remaining_sessions")
    expires_on = remaining_block.get("expires_on")

    checklist = [
        {
            "id": "contract_allows",
            "question": "계약서에 개인 간 양도를 허용한다고 적혀 있나요?",
            "answer_from_record": decision["permission"],
            "evidence": proof.get("text"),
            "clause_id": proof.get("clause_id"),
            "note": (
                decision["label"]
                if proof
                else "넘겨도 되는지 계약서에서 못 찾았어요. 센터에 문자로 물어보고 답을 남겨 두세요"
            ),
        },
        {
            "id": "remaining",
            "question": "남은 횟수와 만료일이 있는지 확인했나요?",
            "answer_from_record": remaining > 0 and remaining_block["days_left"] >= 0
            if remaining is not None and expires_on
            else None,
            "evidence": f"남은 {remaining}회 · 만료일 " + (expires_on or "미확인")
            if remaining is not None
            else None,
            "note": "남은 횟수를 확인하지 못했어요" if remaining is None else None,
        },
        {
            "id": "deadline",
            "question": "양도 신청 마감일이 정해져 있나요?",
            "answer_from_record": bool(transfer_deadline and transfer_deadline["date"]),
            "evidence": transfer_deadline["date"] if transfer_deadline else None,
            "note": transfer_deadline.get("reason") if transfer_deadline else "양도 기한 기록 없음",
        },
        {
            "id": "business_status",
            "question": "사업자가 영업 중인지(휴업·폐업 아님) 확인했나요?",
            "answer_from_record": None,
            "evidence": None,
            "note": "이 화면은 사업자 상태를 조회하지 않아요 — 국세청 조회·센터 확인이 필요해요",
        },
        {
            "id": "writer_consent",
            "question": "양도인·양수인·사업자 3자가 함께 양도계약서를 작성하나요?",
            "answer_from_record": None,
            "evidence": None,
            "note": "표준약관상 양도는 사업자 동의와 함께 양도계약서 작성이 필요해요",
        },
    ]
    return {
        "item_id": "18",
        "pass_id": pass_id,
        "as_of": today.isoformat(),
        "mode": "read_only",
        "read_only": True,
        "other_user_data_access": False,
        "write_actions": [],
        "transfer_clause_found": bool(transfer_clauses),
        "transfer_clauses": transfer_clauses,
        "remaining_sessions": remaining,
        "expires_on": expires_on,
        "transfer_apply_deadline": transfer_deadline,
        "checklist": checklist,
        "disclaimer": (
            "이 검토는 내 계약서 조항과 기록만 읽는 참고 자료예요."
            " 양수 거래·계약 변경·타인 정보 조회는 하지 않아요. "
            "양수 여부를 결정하지 않으며, 실제 조건은 사업자 서면 확인이 필요해요."
        ),
    }

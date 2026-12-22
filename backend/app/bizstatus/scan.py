"""공지 없이 사업자 상태 조회만으로 먼저 감지한다 (잠수 폐업·휴업).

- 이용권의 사업자번호(business.biz_reg_no)를 국세청(또는 가짜 명부)에서 조회한다
- 공지 없이 '폐업' → ACTION (STATUS_CLOSED_NO_NOTICE, 먼저 알림)
- '휴업' → HOLD (IMPACT_UNKNOWN, 확인 질문) · 조회 실패 → HOLD (EXECUTION_FAILED)
- '정상 영업' → SILENT (사건을 만들지 않고 결과에만 남긴다)
- 같은 이용권·같은 조회 결과로 이미 만든 사건이 있으면 다시 만들지 않는다
  (같은 상태를 반복 점검해도 알림이 쌓이지 않도록 store 문서 'bizstatus_scan'에 기록)

사건의 공지는 channel=status_lookup인 합성 Notice다. 알림함(api/notifications.py)은 이 사건을
운영 종료(N20)나 확인 요청(HOLD)으로 보여 준다.
"""

from datetime import date

from app.approval.store import InMemoryStore, new_id, now
from app.schemas import (
    Case,
    Decision,
    Notice,
    NoticeChannel,
    ProgressStep,
    ReasonCode,
    RecordKind,
)

from .judge import judge_status
from .lookup import StatusProvider

SCAN_DOC = "bizstatus_scan"
ACTIVE_DOC = "bizstatus_active"

# 판단 이유별 확인 항목 (HOLD일 때 사용자에게 물을 것)
_CHECKLIST: dict[ReasonCode, list[str]] = {
    ReasonCode.IMPACT_UNKNOWN: [
        "센터에 휴업 기간과 남은 이용권을 어떻게 할 수 있는지 물어봐 주세요",
        "공식 공지가 나오면 새 공지로 넣어 주세요. 다시 판단할게요",
    ],
    ReasonCode.EXECUTION_FAILED: [
        "사업자 상태를 조회하지 못했어요. 잠시 뒤 다시 시도해 주세요",
        "센터에 실제 운영 상태를 확인해 주세요",
    ],
    ReasonCode.STATUS_CONFLICT: [
        "센터에 실제 운영 상태를 확인해 주세요",
    ],
}


def _checklist_for(reason: ReasonCode | None) -> list[str]:
    if reason is ReasonCode.STATUS_CLOSED_NO_NOTICE:
        # ACTION: 바로 알림. 참고용 확인 항목
        return [
            "남은 이용권이 있는지 확인해 주세요",
            "계약서와 결제 내역을 준비해 두세요",
        ]
    return list(_CHECKLIST.get(reason, [])) if reason is not None else []


def _scan_one(
    store: InMemoryStore,
    p,
    provider: StatusProvider,
    as_of: date,
) -> dict:
    with store.lock:
        previous = store.get_doc("bizstatus_generation", p.pass_id)
        generation = (previous[1]["generation"] if previous else 0) + 1
        store.put_doc("bizstatus_generation", p.pass_id, {"generation": generation})
        # 메모리 저장소는 같은 객체를 돌려주므로, 조회 전 사업자 정보를 복사해 두고 비교한다.
        business = p.business.model_copy(deep=True)
    lookup = provider.lookup(business.biz_reg_no or "")
    verdict = judge_status(lookup, None, as_of)
    status_key = lookup.status.value if lookup.status is not None else "error"
    reason = verdict.reason
    reason_key = reason.value if reason is not None else "none"
    doc_key = f"{p.pass_id}:{status_key}:{reason_key}"

    with store.lock:
        current = store.get_pass(p.pass_id)
        latest = store.get_doc("bizstatus_generation", p.pass_id)
        if (
            current is None
            or current.is_settled()
            or current.business != business
            or latest is None
            or latest[1]["generation"] != generation
        ):
            return {
                "pass_id": p.pass_id,
                "biz_reg_no": lookup.biz_reg_no,
                "status": None,
                "lookup_ok": lookup.ok,
                "decision": Decision.SILENT.value,
                "reason": None,
                "message": "이용권 상태가 바뀌어 조회 결과를 적용하지 않았어요",
                "case_id": None,
                "created": False,
            }

        if verdict.decision is Decision.SILENT:
            with store.lock:
                active = store.get_doc(ACTIVE_DOC, p.pass_id)
                if active is not None:
                    previous = store.get_case(active[1].get("case_id", ""))
                    if previous is not None:
                        store.save_case(previous.model_copy(update={"decision": Decision.SILENT}))
                        store.record(RecordKind.DECIDED, "사업자 상태 정상 복귀", previous.case_id)
                    store.put_doc(ACTIVE_DOC, p.pass_id, {"case_id": None, "key": None})
            return {
                "pass_id": p.pass_id,
                "biz_reg_no": lookup.biz_reg_no,
                "status": lookup.status.value if lookup.status is not None else None,
                "lookup_ok": lookup.ok,
                "decision": Decision.SILENT.value,
                "reason": reason.value if reason is not None else None,
                "message": verdict.message,
                "case_id": None,
                "created": False,
            }

        with store.lock:
            active = store.get_doc(ACTIVE_DOC, p.pass_id)
            previous_id = active[1].get("case_id") if active else None
            hit = store.get_doc(SCAN_DOC, doc_key)
            if hit is not None:
                body = hit[1]
                existing = store.get_case(body.get("case_id", ""))
                if existing is not None and existing.case_id == previous_id:
                    return {
                        "pass_id": p.pass_id,
                        "biz_reg_no": lookup.biz_reg_no,
                        "status": lookup.status.value if lookup.status is not None else None,
                        "lookup_ok": lookup.ok,
                        "decision": existing.decision.value,
                        "reason": body.get("reason"),
                        "message": existing.summary,
                        "case_id": existing.case_id,
                        "created": False,
                    }

            notice = Notice(
                notice_id=new_id("notice"),
                business_id=p.business.business_id,
                branch_text=p.business.branch,
                channel=NoticeChannel.STATUS_LOOKUP,
                received_at=now(),
                body=f"사업자 상태 조회: {verdict.message}",
            )
            case_id = store.accept_notice(notice, p.pass_id)
            decision = verdict.decision or Decision.HOLD
            case = Case(
                case_id=case_id,
                pass_id=p.pass_id,
                notice_id=notice.notice_id,
                decision=decision,
                reasons=[reason or ReasonCode.EXECUTION_FAILED],
                summary=verdict.message,
                created_at=now(),
                checklist=_checklist_for(reason),
                supersedes_case_id=previous_id,
            )
            store.save_case(case)
            store.put_doc(ACTIVE_DOC, p.pass_id, {"case_id": case_id, "key": doc_key})
            store.record(
                RecordKind.NOTICE_RECEIVED,
                f"사업자 상태 조회({lookup.source}): {lookup.status or '실패'}",
                case_id,
            )
            store.record(RecordKind.DECIDED, f"{decision}: {verdict.message}", case_id)
            store.set_run(case_id, "done")
            store.emit(case_id, ProgressStep.CASE_DONE, decision.value)
            store.put_doc(
                SCAN_DOC,
                doc_key,
                {
                    "case_id": case_id,
                    "decision": decision.value,
                    "reason": reason.value if reason else None,
                },
            )
            return {
                "pass_id": p.pass_id,
                "biz_reg_no": lookup.biz_reg_no,
                "status": lookup.status.value if lookup.status is not None else None,
                "lookup_ok": lookup.ok,
                "decision": decision.value,
                "reason": reason.value if reason is not None else None,
                "message": verdict.message,
                "case_id": case_id,
                "created": True,
            }


def scan_business_status(
    store: InMemoryStore,
    provider: StatusProvider,
    as_of: date | None = None,
    pass_id: str | None = None,
) -> dict:
    """이용권들의 사업자 상태를 점검한다. pass_id가 있으면 그 이용권만 본다.

    돌려주는 값은 JSON으로 바로 쓸 수 있는 dict:
    {"as_of", "checked", "created", "results": [...]}
    """
    day = as_of or now().date()
    with store.lock:
        if pass_id is not None:
            p = store.get_pass(pass_id)
            if p is None:
                raise KeyError(pass_id)
            targets = [p]
        else:
            targets = sorted(store.list_passes(), key=lambda x: x.pass_id)
        checked = [p for p in targets if p.business.biz_reg_no and not p.is_settled()]
    results = [_scan_one(store, p, provider, day) for p in checked]
    source = getattr(provider, "source", None)
    return {
        "as_of": day.isoformat(),
        "checked": len(checked),
        "created": sum(1 for r in results if r["created"]),
        "provider_source": source,
        # 가짜 명부(source=fake)는 로컬·테스트 시연용이다. 실제 국세청 조회로 표시하지 않는다
        "live_lookup": source not in (None, "fake"),
        "results": results,
    }

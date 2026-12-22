"""Gmail → 공지 수집 (Wave 4 / 08).

메일 목록에서 이용권(선결제) 공지 후보를 골라 기존 공지 파이프라인에 그대로 연결한다:
  공지 후보 판별 → 이용권 매칭 → Notice(channel=email, source_trust) 접수 → notice_graph.run

- source_trust: 업체 도메인에서 직접 온 메일은 "official", 문자 전달·개인 메일은 "sms"
- 같은 message_id는 다시 동기화해도 중복 사건을 만들지 않는다 (docs kind=`gmail_sync`)
- 공지가 아닌 메일(광고·이벤트)은 ignored, 맞는 이용권이 없으면 unmatched
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.approval.store import KST as _CLOSE_ZONE
from app.approval.store import new_id
from app.approval.store import now as kst_now
from app.graph import notice_graph
from app.schemas import Notice, NoticeChannel, NoticeSourceTrust

GMAIL_SYNC = "gmail_sync"
DOC_STATE = "state"

_NOTICE_RE = re.compile(
    r"운영\s*(?:을|이|의)?\s*(?:종료|중단)|영업\s*종료|폐업|휴업|승계|양도|문\s*닫|환불|이용\s*중단",
    re.IGNORECASE,
)
_FREEMAIL_DOMAINS = {
    "gmail.com",
    "naver.com",
    "daum.net",
    "hanmail.net",
    "nate.com",
    "kakao.com",
    "outlook.com",
    "hotmail.com",
    "yahoo.com",
    "icloud.com",
    "example.local",
}


def looks_like_notice(text: str) -> bool:
    return bool(_NOTICE_RE.search(text or ""))


_DKIM_PASS = re.compile(r"dkim=pass[^;]*?header\.(?:i=@?|d=)([a-z0-9.\-]+)", re.I)


def dkim_aligned(sender_domain: str, authentication_results: str) -> bool:
    """수신 서버의 DKIM 서명 도메인이 보낸이 도메인과 같거나 상위 도메인인지."""
    for d in _DKIM_PASS.findall(authentication_results or ""):
        d = d.lower().strip(".")
        if sender_domain == d or sender_domain.endswith("." + d):
            return True
    return False


def source_trust_for(
    sender: str, subject: str, authentication_results: str | None = None
) -> NoticeSourceTrust:
    """메일은 신뢰할 수 없는 외부 입력이다. 공식(official)은 업체 도메인 + DKIM 정렬일 때만.

    From 머리글만으로는 공식으로 보지 않는다(위조 가능) → 인증 결과가 없거나 맞지 않으면
    community(공식 근거 없음 → HOLD 쪽). 문자 전달·개인 메일은 sms.
    """
    raw = f"{sender or ''} {subject or ''}".lower()
    if "sms" in raw or "mms" in raw or "[문자]" in raw or "문자전달" in raw or "문자 전달" in raw:
        return NoticeSourceTrust.SMS
    match = re.search(r"@([a-z0-9.\-]+)", sender or "")
    if not match:
        return NoticeSourceTrust.SMS
    domain = match.group(1).strip(">.")
    if domain in _FREEMAIL_DOMAINS or domain.endswith(".local"):
        return NoticeSourceTrust.SMS
    if not dkim_aligned(domain, authentication_results or ""):
        return NoticeSourceTrust.COMMUNITY
    return NoticeSourceTrust.OFFICIAL


def match_pass(store, text: str, pass_id: str | None = None):
    """메일에 맞는 이용권. pass_id를 주면 그 이용권만 본다."""
    if pass_id is not None:
        return store.get_pass(pass_id)
    best = None
    best_score = 0
    for p in store.list_passes():
        score = 0
        if p.business.name and p.business.name in text:
            score += 1
        if p.business.branch and p.business.branch in text:
            score += 2
        if score > best_score:
            best, best_score = p, score
    return best


def _state(store) -> dict[str, Any]:
    hit = store.get_doc(GMAIL_SYNC, DOC_STATE)
    if hit is None:
        return {"messages": {}}
    body = hit[1]
    if not isinstance(body.get("messages"), dict):
        return {"messages": {}}
    return {"messages": dict(body["messages"])}


async def sync_gmail(
    store,
    provider,
    access_token: str,
    *,
    pass_id: str | None = None,
    query: str | None = None,
    max_messages: int = 20,
    deps: dict[str, Any] | None = None,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """메일을 읽어 공지 후보를 공지 파이프라인에 넣는다. 결과 요약(GmailSyncResponse 모양)."""
    deps = deps or {}
    messages = provider.list_gmail_messages(access_token, query=query, max_results=max_messages)
    state = _state(store)
    seen: dict[str, Any] = state["messages"]
    moment = now_dt or kst_now()
    candidates: list[dict[str, Any]] = []
    counts = {"created": 0, "duplicates": 0, "ignored": 0, "unmatched": 0}

    for msg in messages:
        message_id = str(msg.get("message_id") or "")
        subject = str(msg.get("subject") or "")
        sender = str(msg.get("sender") or "")
        body = str(msg.get("body") or "")
        text = f"{subject}\n{body}"
        trust = source_trust_for(sender, subject, str(msg.get("authentication_results") or ""))
        received_at = _parse_dt(msg.get("received_at"))
        base = {
            "message_id": message_id,
            "subject": subject,
            "sender": sender,
            "received_at": received_at.isoformat() if received_at else None,
            "source_trust": trust.value,
        }
        if message_id in seen:
            counts["duplicates"] += 1
            prev = seen[message_id]
            candidates.append(
                {
                    **base,
                    "status": "duplicate",
                    "pass_id": prev.get("pass_id"),
                    "notice_id": prev.get("notice_id"),
                    "case_id": prev.get("case_id"),
                    "decision": prev.get("decision"),
                    "notice_type": prev.get("notice_type"),
                }
            )
            continue
        if not looks_like_notice(text):
            counts["ignored"] += 1
            candidates.append({**base, "status": "ignored", "reason": "not_a_notice"})
            continue
        target = match_pass(store, text, pass_id)
        if target is None:
            counts["unmatched"] += 1
            candidates.append({**base, "status": "unmatched", "reason": "no_matching_pass"})
            continue

        received_at = received_at or moment
        notice = Notice(
            notice_id=new_id("notice"),
            business_id=target.business.business_id,
            branch_text=target.business.branch,
            channel=NoticeChannel.EMAIL,
            received_at=received_at,
            body=body or subject,
            source_trust=trust,
        )
        with store.lock:
            case_id = store.accept_notice(notice, target.pass_id)
        await notice_graph.run(
            store,
            case_id,
            notice.notice_id,
            target.pass_id,
            0.0,
            deps.get("classifier"),
            deps.get("writer"),
            deps.get("evidence"),
            deps.get("personal_model"),
        )
        case = store.get_case(case_id)
        decision = str(case.decision.value) if case is not None else None
        notice_type = (
            str(case.classification.notice_type.value)
            if case is not None and case.classification is not None
            else None
        )
        seen[message_id] = {
            "message_id": message_id,
            "pass_id": target.pass_id,
            "notice_id": notice.notice_id,
            "case_id": case_id,
            "source_trust": trust.value,
            "decision": decision,
            "notice_type": notice_type,
            "subject": subject,
            "sender": sender,
            "synced_at": moment.isoformat(),
        }
        counts["created"] += 1
        candidates.append(
            {
                **base,
                "status": "created",
                "pass_id": target.pass_id,
                "notice_id": notice.notice_id,
                "case_id": case_id,
                "decision": decision,
                "notice_type": notice_type,
            }
        )

    with store.lock:
        store.put_doc(
            GMAIL_SYNC,
            DOC_STATE,
            {"messages": seen, "updated_at": moment.isoformat()},
        )
    return {
        "provider": getattr(provider, "name", "unknown"),
        "checked": len(messages),
        **counts,
        "candidates": candidates,
    }


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return None
    closed = _CLOSE_ZONE
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=closed)

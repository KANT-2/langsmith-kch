"""Read-only adapter for the #16/#19 event contracts.

Call with server-loaded, schema-validated objects and authenticated owner, never
request body fields. No writes, transport, or inferred financial facts.
"""

from datetime import datetime
from hashlib import sha256
from zoneinfo import ZoneInfo

from .personal_policy import Plan, evaluate

KST = ZoneInfo("Asia/Seoul")


def deadline_facts(
    event,
    loan,
    profile,
    *,
    authorized_owner_id: str,
    declined_cycles=(),
    responded_cycles=(),
    sent_cycles=(),
    default_tone_confirmed=False,
    payment_check_required=False,
    paid_claim_pending=False,
    memories=(),
) -> dict:
    """Verify scope, version/hash, source and time against the current agreement."""
    owner = authorized_owner_id
    if not owner or any(
        value != owner
        for value in (
            event.owner_id,
            event.ref.owner_id,
            loan.owner_id,
        )
    ):
        raise PermissionError("owner mismatch")
    if profile is not None and profile.owner_id != owner:
        raise PermissionError("profile owner mismatch")
    if event.kind != "deadline" or event.ref.kind != "loan" or event.ref.ref_id != loan.loan_id:
        raise ValueError("event agreement mismatch")
    if event.source_kind not in {"internal", "replay"}:
        raise ValueError("deadline must originate from server or replay")
    if (event.source_kind == "replay") != bool(event.replay_id):
        raise ValueError("replay mismatch")
    if loan.due_on is None or loan.principal is None:
        raise ValueError("deadline requires verified terms")
    # #19 hash binds terms version and source namespace; reject stale events.
    prefix = f"replay:{event.replay_id}|" if event.replay_id else "live|"
    offset = None
    for days in (0, 3):
        source_ref = f"deadline:{loan.loan_id}:{loan.due_on}:D-{days}"
        key = f"{prefix}{owner}|loan:{loan.loan_id}|{loan.due_on}|t{loan.terms_version}|D-{days}"
        digest = sha256(key.encode()).hexdigest()
        if (
            event.source_ref == source_ref
            and event.payload_hash == digest
            and event.event_id == f"deadline-{digest[:16]}"
        ):
            offset = days
            break
    if offset is None:
        raise ValueError("deadline identity or terms version mismatch")
    if not isinstance(event.as_of, datetime) or event.as_of.utcoffset() is None:
        raise ValueError("as_of requires timezone")
    if event.occurred_at.utcoffset() is None:
        raise ValueError("occurred_at requires timezone")
    if (loan.due_on - event.occurred_at.astimezone(KST).date()).days != offset:
        raise ValueError("deadline trigger date mismatch")
    if event.occurred_at > event.as_of:
        raise ValueError("future trigger")
    preferences = (
        []
        if profile is None
        else [
            p for p in profile.preferences if p.ref.kind == "loan" and p.ref.ref_id == loan.loan_id
        ]
    )
    if len(preferences) > 1 or any(p.ref.owner_id != owner for p in preferences):
        raise PermissionError("preference scope mismatch")
    p = preferences[0] if preferences else None
    confirmed = bool(p and p.confirmed_at and p.confirmed_at <= event.as_of)
    # No catch-up for old reminders; the mere arrival of D0 isn't evidence.
    facts = {
        "owner_id": owner,
        "authorized_owner_id": owner,
        "agreement_id": loan.loan_id,
        "kind": "deadline",
        "principal": loan.principal,
        "due_on": loan.due_on.isoformat(),
        "terms_version": loan.terms_version,
        "interest_kind": str(loan.interest.kind),
        "interest_basis": loan.interest.basis_ref,
        "as_of": event.as_of.isoformat(),
        "completed": loan.status == "completed",
        "inactive": loan.status != "active",
        "preference": {
            "confirmed": confirmed,
            "goal": p.goal if confirmed else None,
            "reminder_enabled": p.reminder_enabled if confirmed else None,
            "reminder_days": p.reminder_days if confirmed else None,
            "tone": p.tone if confirmed else None,
        },
        "confirmed_default_tone": (
            profile.default_tone if profile and default_tone_confirmed is True else None
        ),
        "declined_cycles": list(declined_cycles),
        "responded_cycles": list(responded_cycles),
        "sent_cycles": list(sent_cycles),
        "payment_check_required": (
            payment_check_required is True
            and offset == 0
            and event.as_of.astimezone(KST).date() >= loan.due_on
        ),
        # 증빙 없는 '갚았다' 응답이 이 약속 버전·상환 버전에서 아직 풀리지 않았는가 (S14-E2)
        "paid_claim_pending": paid_claim_pending is True,
        "trigger_offset": offset,
        # Wave 2 / 02b: 확인된 기억만 구조화된 사실로 넘긴다 (미확인 기억은 버림)
        "confirmed_memories": _confirmed_memories(memories),
        "profile_context": _profile_context(profile, default_tone_confirmed),
    }
    return facts


def _confirmed_memories(memories) -> list[dict]:
    out: list[dict] = []
    for m in memories or ():
        if isinstance(m, dict):
            if m.get("confirmed_at") is None:
                continue
            out.append(
                {
                    "memory_id": m.get("memory_id"),
                    "tier": str(m.get("tier")),
                    "scope": str(m.get("scope")),
                    "kind": m.get("kind"),
                    "content": m.get("content"),
                }
            )
            continue
        if getattr(m, "confirmed_at", None) is None:
            continue
        out.append(
            {
                "memory_id": m.memory_id,
                "tier": getattr(m.tier, "value", str(m.tier)),
                "scope": getattr(m.scope, "value", str(m.scope)),
                "kind": m.kind,
                "content": m.content,
            }
        )
    return out


def _profile_context(profile, default_tone_confirmed: bool) -> dict:
    if profile is None:
        return {"profile_version": 0, "default_tone": None}
    quiet = getattr(profile, "quiet_hours", None)
    quiet_facts = None
    if quiet is not None:
        quiet_facts = {
            "enabled": quiet.enabled,
            "start": quiet.start.isoformat(),
            "end": quiet.end.isoformat(),
        }
    return {
        "profile_version": getattr(profile, "profile_version", 0),
        "default_tone": (
            getattr(profile, "default_tone", None) if default_tone_confirmed is True else None
        ),
        "quiet_hours": quiet_facts,
        "daily_notification_limit": getattr(profile, "daily_notification_limit", None),
    }


def evaluate_deadline(event, loan, profile, **kwargs) -> Plan:
    facts = deadline_facts(event, loan, profile, **kwargs)
    return evaluate(facts)

"""이용권 등록·수정·사용량·문서 인식 확정 (Wave 1 / 05).

판단·금액 계산은 기존 verify/graph가 하고, 여기서는 저장할 Pass를 검증·버전 관리만 한다.
- PATCH는 `expected_version`(지금 contract.version)과 다르면 409 stale. 성공하면 버전 +1
- 사용량은 0 미만·총 횟수 초과를 막는다. 사용량 기록은 계약 버전을 올리지 않는다
  (PR #49 선결제 기한 키가 `c{contract.version}`을 쓰므로 사용 기록으로 중복 이벤트가 생기면 안 됨)
- 문서 인식 초안은 `pass_intake` 문서로 저장하고, confirm 때 Pass로 확정한다
"""

import copy
from datetime import datetime

from pydantic import ValidationError

from app.approval.store import new_id, now
from app.schemas import (
    Business,
    Contract,
    IntakeConfirmIn,
    Member,
    Pass,
    PassCreate,
    PassPatch,
    Payment,
    Usage,
    UsageRecordIn,
)

PASS_INTAKE = "pass_intake"
KIND = "pass"


class RegistrationError(Exception):
    """의도한 거절 (HTTP 코드 + 화면 분기용 code + detail + extra)."""

    def __init__(self, status: int, code: str, detail: str, extra: dict | None = None) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra or {}


def _validation_detail(e: ValidationError) -> list[dict]:
    out = []
    for err in e.errors(include_url=False):
        out.append(
            {
                "loc": ".".join(str(x) for x in err.get("loc", ())),
                "msg": err.get("msg", ""),
                "type": err.get("type", ""),
            }
        )
    return out


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _build_pass(data: PassCreate, pass_id: str | None = None, owner: str = "me") -> Pass:
    pid = pass_id or data.pass_id or new_id("pass")
    member = (
        Member(
            member_id=(data.member.member_id if data.member and data.member.member_id else owner),
            display_name=(
                data.member.display_name if data.member and data.member.display_name else "나"
            ),
        )
        if data.member
        else Member(member_id=owner, display_name="나")
    )
    business = Business(
        business_id=data.business.business_id or new_id("biz"),
        name=data.business.name,
        branch=data.business.branch,
        biz_reg_no=data.business.biz_reg_no,
    )
    contract = Contract(
        product_name=data.contract.product_name,
        total_sessions=data.contract.total_sessions,
        price=data.contract.price,
        signed_on=data.contract.signed_on,
        expires_on=data.contract.expires_on,
        prepayment_guarantee=data.contract.prepayment_guarantee,
        clauses=data.contract.clauses,
        version=1,
    )
    payment = Payment(
        method=data.payment.method,
        amount=data.payment.amount,
        paid_on=data.payment.paid_on,
        card_label=data.payment.card_label,
        installment=data.payment.installment,
    )
    usage = Usage(
        used_sessions=data.usage.used_sessions,
        last_used_on=data.usage.last_used_on,
    )
    try:
        return Pass(
            pass_id=pid,
            member=member,
            business=business,
            contract=contract,
            payment=payment,
            usage=usage,
            resolutions=data.resolutions,
        )
    except ValidationError as e:
        raise RegistrationError(
            422, "invalid_pass", "이용권 값을 확인해 주세요", {"errors": _validation_detail(e)}
        ) from e


def _save_new(store, p: Pass) -> Pass:
    if store.get_pass(p.pass_id) is not None:
        raise RegistrationError(
            409, "pass_exists", f"이미 있는 이용권이에요: {p.pass_id}", {"pass_id": p.pass_id}
        )
    store.save_pass(p)
    return p


def create_pass(store, data: PassCreate, *, owner: str = "me") -> Pass:
    with store.lock:
        p = _build_pass(data, owner=owner)
        return _save_new(store, p)


def get_pass(store, pass_id: str) -> Pass:
    p = store.get_pass(pass_id)
    if p is None:
        raise RegistrationError(404, "not_found", f"이용권 없음: {pass_id}")
    return p


def update_pass(store, pass_id: str, patch: PassPatch) -> Pass:
    """부분 수정. expected_version이 지금 계약 버전과 다르면 409 stale."""
    with store.lock:
        cur = get_pass(store, pass_id)
        if patch.expected_version != cur.contract.version:
            raise RegistrationError(
                409,
                "stale",
                "이용권이 그새 바뀌었어요. 최신 내용을 확인해 주세요",
                {
                    "current_version": cur.contract.version,
                    "latest": cur.model_dump(mode="json"),
                },
            )
        updates = patch.model_dump(exclude_unset=True)
        expected = updates.pop("expected_version")
        merged = cur.model_dump()
        for section in ("member", "business", "contract", "payment", "usage"):
            value = updates.get(section)
            if isinstance(value, dict):
                merged[section] = _deep_merge(merged.get(section, {}), value)
        # 버전은 서버가 올린다. 계약서 조항이 바뀌면 version도 서버 값으로 덮는다.
        merged["contract"]["version"] = cur.contract.version + 1
        if expected is None:  # pragma: no cover - Pydantic이 먼저 막는다
            raise RegistrationError(422, "invalid_pass", "expected_version이 필요해요")
        try:
            new_pass = Pass.model_validate(merged)
        except ValidationError as e:
            raise RegistrationError(
                422,
                "invalid_pass",
                "수정한 이용권 값을 확인해 주세요",
                {"errors": _validation_detail(e)},
            ) from e
        store.save_pass(new_pass)
        return new_pass


def record_usage(store, pass_id: str, body: UsageRecordIn | None = None) -> Pass:
    """사용 기록. used_sessions(절대값) 또는 delta/sessions(증가분, 기본 1회)."""
    body = body or UsageRecordIn()
    with store.lock:
        cur = get_pass(store, pass_id)
        if body.expected_version is not None and body.expected_version != cur.contract.version:
            raise RegistrationError(
                409,
                "stale",
                "이용권이 그새 바뀌었어요. 최신 내용을 확인해 주세요",
                {
                    "current_version": cur.contract.version,
                    "latest": cur.model_dump(mode="json"),
                },
            )
        old_used = cur.usage.used_sessions
        if body.used_sessions is not None:
            new_used = body.used_sessions
        else:
            if old_used is None:
                raise RegistrationError(
                    422,
                    "invalid_usage",
                    "지금까지 사용 횟수를 모르면 먼저 절대값(used_sessions)으로 적어 주세요",
                )
            delta = body.delta if body.delta is not None else body.sessions
            if delta is None:
                delta = 1
            new_used = old_used + delta
        if new_used < 0:
            raise RegistrationError(
                422, "invalid_usage", "사용 횟수는 0 미만일 수 없어요", {"used_sessions": new_used}
            )
        total = cur.contract.total_sessions
        if total is not None and new_used > total:
            raise RegistrationError(
                422,
                "invalid_usage",
                f"총 {total}회를 넘겨 기록할 수 없어요",
                {"used_sessions": new_used, "total_sessions": total},
            )
        on = body.last_used_on or body.on or now().date()
        last = cur.usage.last_used_on
        if last is not None and last > on and (old_used is None or new_used >= old_used):
            on = last  # 지난 날짜의 이용을 뒤늦게 적어도 마지막 이용일은 되돌리지 않는다
        updated = cur.model_copy(update={"usage": Usage(used_sessions=new_used, last_used_on=on)})
        store.save_pass(updated)
        return updated


# ---------------- 문서 인식 초안 ----------------
def save_intake(store, intake: dict) -> None:
    with store.lock:
        store.put_doc(PASS_INTAKE, intake["intake_id"], intake)


def get_intake(store, intake_id: str) -> dict:
    hit = store.get_doc(PASS_INTAKE, intake_id)
    if hit is None:
        raise RegistrationError(404, "not_found", f"인식 초안 없음: {intake_id}")
    return hit[1]


def _confirm_draft(draft: dict, overrides: IntakeConfirmIn | None) -> dict:
    combined = copy.deepcopy(draft)
    if overrides is None:
        return combined
    ov = overrides.model_dump(exclude_unset=True)
    if isinstance(ov.get("draft"), dict):
        combined = _deep_merge(combined, ov["draft"])
    for section in ("member", "business", "contract", "payment", "usage"):
        if isinstance(ov.get(section), dict):
            combined[section] = _deep_merge(combined.get(section, {}), ov[section])
    if ov.get("pass_id"):
        combined["pass_id"] = ov["pass_id"]
    extras = {
        k: v
        for k, v in (overrides.model_extra or {}).items()
        if v is not None and k not in ("pass_id",)
    }
    if extras:
        combined = _deep_merge(combined, extras)
    return combined


def confirm_intake(
    store, intake_id: str, overrides: IntakeConfirmIn | None = None
) -> tuple[Pass, bool]:
    """추출 초안(+선택 수정값)을 실제 이용권으로 저장한다. (pass, 새로 만들었는지)"""
    with store.lock:
        cur = get_intake(store, intake_id)
        if cur.get("status") == "confirmed" and cur.get("pass_id"):
            existing = store.get_pass(cur["pass_id"])
            if existing is not None:
                return existing, False
        combined = _confirm_draft(cur.get("draft") or {}, overrides)
        try:
            payload = PassCreate.model_validate(combined)
        except ValidationError as e:
            raise RegistrationError(
                422,
                "missing_fields",
                "확정하기 전에 비어 있거나 잘못된 항목을 채워 주세요",
                {"errors": _validation_detail(e)},
            ) from e
        p = _build_pass(payload)
        _save_new(store, p)
        updated = {
            **cur,
            "status": "confirmed",
            "pass_id": p.pass_id,
            "confirmed_at": now().isoformat(),
        }
        store.put_doc(PASS_INTAKE, intake_id, updated)
        return p, True


def remaining_sessions(p: Pass) -> int | None:
    if p.contract.total_sessions is None or p.usage.used_sessions is None:
        return None
    return max(p.contract.total_sessions - p.usage.used_sessions, 0)


def _today() -> datetime:
    return now()

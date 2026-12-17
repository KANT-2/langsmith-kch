"""Read-only approval freshness guard; host must compare-and-commit atomically."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ApprovalSnapshot:
    owner_id: str
    agreement_id: str
    terms_version: int
    preference_version: int
    repayment_version: int
    artifact_hash: str

    def __post_init__(self):
        if not all(
            isinstance(v, str) and v for v in (self.owner_id, self.agreement_id, self.artifact_hash)
        ):
            raise ValueError("approval identity required")
        if any(
            type(v) is not int or v < 0
            for v in (self.terms_version, self.preference_version, self.repayment_version)
        ):
            raise ValueError("invalid version")


def approval_current(approved: ApprovalSnapshot, current: ApprovalSnapshot, *, owner_id: str):
    if not owner_id or approved.owner_id != owner_id or current.owner_id != owner_id:
        raise PermissionError("approval owner mismatch")
    return approved == current

"""Contract-level tests; real #19 integration exercised separately when installed."""

import unittest
from datetime import date, datetime
from hashlib import sha256
from types import SimpleNamespace as NS

from app.agents.personal_contract import evaluate_deadline


def objects(offset=3, enabled=True, days=3, replay=None, as_of=None):
    due = date(2027, 1, 25)
    owner = "owner"
    pref_ref = NS(kind="loan", ref_id="loan", owner_id=owner)
    prefix = f"replay:{replay}|" if replay else "live|"
    digest = sha256(f"{prefix}{owner}|loan:loan|{due}|t1|D-{offset}".encode()).hexdigest()
    stamp = datetime.fromisoformat(f"2027-01-{25 - offset:02d}T00:00:00+09:00")
    event = NS(
        owner_id=owner,
        ref=pref_ref,
        kind="deadline",
        source_kind="replay" if replay else "internal",
        replay_id=replay,
        source_ref=f"deadline:loan:{due}:D-{offset}",
        payload_hash=digest,
        event_id=f"deadline-{digest[:16]}",
        occurred_at=stamp,
        as_of=as_of or stamp,
    )
    loan = NS(
        owner_id=owner,
        loan_id="loan",
        due_on=due,
        principal=1000000,
        terms_version=1,
        status="active",
        interest=NS(kind="none_explicit", basis_ref="signed"),
    )
    pref = NS(
        ref=pref_ref,
        confirmed_at=datetime.fromisoformat("2027-01-01T09:00:00+09:00"),
        goal=None,
        reminder_enabled=enabled,
        reminder_days=days if enabled else None,
        tone="warm",
    )
    profile = NS(owner_id=owner, preferences=[pref], default_tone="plain")
    return event, loan, profile


class ContractTests(unittest.TestCase):
    def test_deadline_normal_and_replay(self):
        for replay in (None, "S14"):
            self.assertEqual(
                evaluate_deadline(*objects(replay=replay), authorized_owner_id="owner").decision,
                "ACTION",
            )

    def test_d0_no_automatic_claim(self):
        self.assertEqual(
            evaluate_deadline(
                *objects(offset=0, enabled=False), authorized_owner_id="owner"
            ).decision,
            "SILENT",
        )
        plan = evaluate_deadline(
            *objects(offset=0, enabled=False),
            authorized_owner_id="owner",
            payment_check_required=True,
        )
        self.assertEqual((plan.decision, plan.reason), ("HOLD", "payment_check_required"))
        self.assertIsNone(plan.artifact_kind)

    def test_off_or_d3_d0(self):
        self.assertEqual(
            evaluate_deadline(*objects(offset=0), authorized_owner_id="owner").decision, "SILENT"
        )

    def test_stale_version_and_cross_owner(self):
        event, loan, profile = objects()
        loan.terms_version = 2
        with self.assertRaises(ValueError):
            evaluate_deadline(event, loan, profile, authorized_owner_id="owner")
        with self.assertRaises(PermissionError):
            evaluate_deadline(event, loan, profile, authorized_owner_id="other")

    def test_late_event(self):
        event, loan, profile = objects(as_of=datetime.fromisoformat("2027-01-24T09:00:00+09:00"))
        self.assertEqual(
            evaluate_deadline(event, loan, profile, authorized_owner_id="owner").decision, "SILENT"
        )

    def test_unconfirmed_or_future_preference(self):
        event, loan, profile = objects()
        profile.preferences[0].confirmed_at = None
        self.assertEqual(
            evaluate_deadline(event, loan, profile, authorized_owner_id="owner").decision, "SILENT"
        )
        profile.preferences[0].confirmed_at = datetime.fromisoformat("2027-01-23T09:00:00+09:00")
        self.assertEqual(
            evaluate_deadline(event, loan, profile, authorized_owner_id="owner").decision, "SILENT"
        )

    def test_declined_cycle_stays_silent(self):
        plan = evaluate_deadline(
            *objects(),
            authorized_owner_id="owner",
            declined_cycles=[("owner", "loan", 1, "2027-01-25")],
        )
        self.assertEqual(plan.reason, "declined_this_cycle")

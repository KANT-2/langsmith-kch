"""Independent policy tests (no HTTP/DB/external models)."""

import unittest

from app.agents.personal_policy import cycle_key, evaluate

BASE = {
    "owner_id": "owner",
    "authorized_owner_id": "owner",
    "agreement_id": "loan",
    "kind": "deadline",
    "principal": 1000000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "signed-terms",
    "terms_version": 1,
    "as_of": "2027-01-22T09:00:00+09:00",
    "preference": {"confirmed": True, "reminder_enabled": True, "reminder_days": 3, "tone": "warm"},
}


class PolicyTests(unittest.TestCase):
    def test_reminder_tones(self):
        for tone, label in [
            ("warm", "가볍게 톡"),
            ("plain", "일정 확인"),
            ("coordinating", "편하게 조율"),
            (None, "일정 확인"),
        ]:
            with self.subTest(tone=tone):
                plan = evaluate(dict(BASE, preference=dict(BASE["preference"], tone=tone)))
                self.assertEqual(plan.decision, "ACTION")
                self.assertEqual(plan.recommendation, label)
                self.assertEqual(len(plan.options), 3)

    def test_tone_reason_line(self):
        """v1.4 09-2: 고른 말투의 이유 한 줄만 보여 주고, 사실 · 선택지는 그대로."""
        cases = [
            ({"tone": "warm"}, {}, "다정하게를 골라서"),
            ({"tone": "coordinating"}, {}, "조율하듯을 골라서"),
            ({"tone": None}, {"confirmed_default_tone": "warm"}, "기본으로 정해 둔 말투"),
            ({"tone": None}, {}, "아직 고르지 않아 담백하게"),
        ]
        for pref, extra, expected in cases:
            with self.subTest(pref=pref, extra=extra):
                plan = evaluate(dict(BASE, **extra, preference=dict(BASE["preference"], **pref)))
                self.assertEqual(plan.decision, "ACTION")
                self.assertIn(expected, plan.tone_reason)
                self.assertEqual(len(plan.options), 3)
        silent = evaluate(dict(BASE, preference=dict(BASE["preference"], reminder_enabled=False)))
        self.assertIsNone(silent.tone_reason)

    def test_timing(self):
        for ts, expected in [
            ("2027-01-21T15:00:00+00:00", "ACTION"),
            ("2027-01-18T09:00:00+09:00", "SILENT"),
            ("2027-01-25T09:00:00+09:00", "SILENT"),
        ]:
            self.assertEqual(evaluate(dict(BASE, as_of=ts)).decision, expected)
        self.assertEqual(
            evaluate(
                dict(
                    BASE,
                    as_of="2027-01-25T09:00:00+09:00",
                    preference=dict(BASE["preference"], reminder_days=0),
                )
            ).decision,
            "ACTION",
        )

    def test_refusal_scope(self):
        key = cycle_key("owner", "loan", 1, "2027-01-25")
        for k, reason in [
            ("declined_cycles", "declined_this_cycle"),
            ("responded_cycles", "already_responded"),
            ("sent_cycles", "duplicate_event"),
        ]:
            facts = dict(BASE, **{k: [key]}, preference=dict(BASE["preference"], tone="plain"))
            self.assertEqual(evaluate(facts).reason, reason)
            self.assertEqual(evaluate(dict(facts, agreement_id="different")).decision, "ACTION")

    def test_unconfirmed_preferences(self):
        self.assertEqual(
            evaluate(dict(BASE, preference={"reminder_enabled": True})).reason, "reminder_off"
        )

    def test_owner_mismatch(self):
        with self.assertRaises(PermissionError):
            evaluate(dict(BASE, authorized_owner_id="other"))

    def test_correction_precedes_duplicate(self):
        plan = evaluate(dict(BASE, correction_verified=True, semantic_duplicate=True))
        self.assertEqual(plan.reason, "correction_received")
        self.assertTrue(plan.invalidate_previous)
        replay = evaluate(dict(BASE, correction_verified=True, exact_duplicate=True))
        self.assertEqual(replay.reason, "duplicate_event")
        self.assertFalse(replay.invalidate_previous)
        self.assertEqual(
            evaluate(dict(BASE, older_than_latest=True, correction_verified=True)).decision,
            "SILENT",
        )

    def test_hold_has_no_artifact(self):
        for changes in [
            {"interest_kind": "unknown"},
            {"principal": None},
            {"evidence_conflict": True},
            {"kind": "loan_response", "choice": "paid_claim"},
            {"matching_uncertain": True},
        ]:
            plan = evaluate(dict(BASE, **changes))
            self.assertEqual(plan.decision, "HOLD")
            self.assertTrue(plan.checklist)
            self.assertIsNone(plan.artifact_kind)

    def test_goals_do_not_change_facts(self):
        facts = dict(BASE, kind="loan_response", choice="reschedule")
        for goal in ("deadline_matters", "flexible"):
            data = dict(facts, preference={"confirmed": True, "goal": goal})
            before = repr(data)
            self.assertEqual(evaluate(data).decision, "ACTION")
            self.assertEqual(repr(data), before)

    def test_dedup_and_silence(self):
        for change in [
            {"exact_duplicate": True},
            {"semantic_duplicate": True},
            {"completed": True},
            {"related": False},
            {"all_routes_resolved": True},
        ]:
            self.assertEqual(evaluate(dict(BASE, **change)).decision, "SILENT")

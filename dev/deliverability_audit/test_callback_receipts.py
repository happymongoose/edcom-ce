import unittest
from callback_receipts import CallbackLedger

class CallbackLedgerTests(unittest.TestCase):
    def test_success_and_known_rejection_are_separate(self):
        ledger = CallbackLedger()
        self.assertTrue(ledger.record("finish", {"attempt_id": "a", "outcome": "rejected"}))
        self.assertTrue(ledger.record("finish", {"attempt_id": "b", "outcome": "sent"}))
        self.assertEqual((ledger.summary()["sent"], ledger.summary()["rejected"]), (1, 1))

    def test_identical_replays_do_not_duplicate_terminal_receipts(self):
        ledger = CallbackLedger()
        doc = {"attempt_id": "a", "outcome": "sent"}
        self.assertTrue(ledger.record("finish", doc))
        self.assertFalse(ledger.record("finish", dict(reversed(list(doc.items())))))
        self.assertEqual(ledger.summary()["sent"], 1)
        self.assertEqual(ledger.summary()["replayed_finishes"], 1)

    def test_conflicting_outcome_is_rejected(self):
        ledger = CallbackLedger()
        ledger.record("finish", {"attempt_id": "a", "outcome": "sent"})
        with self.assertRaises(ValueError):
            ledger.record("finish", {"attempt_id": "a", "outcome": "rejected"})

    def test_admission_binding_cannot_change_on_replay(self):
        ledger = CallbackLedger()
        doc = {"attempt_id": "a", "recipient": "one@example.test"}
        ledger.record("admission", doc)
        doc["recipient"] = "other@example.test"
        with self.assertRaises(ValueError):
            ledger.record("admission", doc)

    def test_missing_identity_and_invalid_outcome_are_rejected(self):
        for kind, doc in [("finish", {"outcome": "sent"}), ("finish", {"attempt_id": "a", "outcome": "invalid"}), ("bad", {"attempt_id": "a"})]:
            with self.subTest(kind=kind, doc=doc):
                with self.assertRaises(ValueError):
                    CallbackLedger().record(kind, doc)

    def test_unknown_is_retained_for_fail_closed_acceptance(self):
        ledger = CallbackLedger()
        ledger.record("finish", {"attempt_id": "a", "outcome": "unknown"})
        self.assertEqual(ledger.summary()["unknown"], 1)
        self.assertEqual(ledger.summary()["sent"], 0)

if __name__ == "__main__":
    unittest.main()

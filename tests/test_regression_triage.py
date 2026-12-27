import copy
import pathlib
import sys
import unittest
from skills_auditor.feedback import prepare_feedback, RECEIPT_SCHEMA

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from regression_triage import triage


class RegressionTriageTest(unittest.TestCase):
    def setUp(self):
        self.report = prepare_feedback(stage="upgrade", code="preservation_failed", outcome="failed",
                                       host="codex", domain="delivery", previous_version="0.14.4",
                                       target_version="0.15.0", note="redacted synthetic note")
        self.receipt = {"schema_version":RECEIPT_SCHEMA,"report_id":self.report["report_id"],
                        "received_at":"2026-12-27T10:00:00Z","status":"accepted"}

    def test_synthetic_receipt_never_claims_user_or_resolution(self):
        r = triage(self.report, "synthetic_control", self.receipt)
        self.assertEqual(r["origin"],"synthetic_control")
        self.assertEqual(r["user_count"],"not_measured")
        self.assertEqual(r["triage_state"],"needs_reproduction")
        self.assertEqual(r["priority"],"potential_critical")
        self.assertEqual(r["receipt_state"],"receipt_present_not_resolution")
        self.assertNotIn("redacted synthetic note",str(r))
        self.assertNotIn("nonce",str(r))

    def test_receipt_mismatch_and_tampering_refused(self):
        wrong = dict(self.receipt, report_id="0"*64)
        with self.assertRaises(ValueError):
            triage(self.report, "synthetic_control", wrong)
        changed = copy.deepcopy(self.report)
        changed["report"]["previous_version"]="0.13.0"
        with self.assertRaises(ValueError):
            triage(changed, "synthetic_control")

    def test_unreceived_and_unknown_versions_not_verified(self):
        report=prepare_feedback(stage="install",code="other",outcome="question")
        row=triage(report,"operator_reviewed_report")
        self.assertEqual(row["receipt_state"],"unverified")
        self.assertEqual(row["classification"],"unclassified")
        self.assertEqual(row["triage_state"],"needs_reproduction")


if __name__ == "__main__":
    unittest.main()

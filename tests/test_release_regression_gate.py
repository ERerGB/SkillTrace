import copy
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import release_regression_gate as gate


class NoRegressionsTest(unittest.TestCase):
    def setUp(self):
        self.identity = {"version": "0.15.0", "commit": "a"*40, "wheel_sha256": "b"*64}
        self.ledger = gate.read(ROOT/"docs/compatibility/regression-ledger-v1.json")
        self.contract = gate.read(ROOT/"docs/compatibility/public-contract-v1.json")
        rows = []
        for name, rule in gate.EXCEPTIONS.items():
            row = {"version":rule["baseline"],"sha256":"c"*64,"transition":"upgrade",
                   "status":"PASS","checks":[{"name":n,"status":"PASS"} for n in sorted(rule["checks"])]}
            if name == "catalog-legacy":
                row["compatibility_findings"] = [{"id":"legacy-catalog-plan","status":"DEFERRED"}]
            rows.append(row)
        self.reports = [{"status":"PASS","release_readiness":"PASS",
                         "candidate_version":self.identity["version"],"candidate_commit":self.identity["commit"],
                         "candidate_sha256":self.identity["wheel_sha256"],"rows":copy.deepcopy(rows)} for _ in range(2)]
        self.issue = {"issue":gate.REPO+"99999","classification":"regression","severity":"major",
                      "state":"reproduced","good_version":"0.12.0","good_wheel_sha256":"c"*64,
                      "bad_version":"0.14.0","bad_wheel_sha256":"d"*64,
                      "host":"cli","verification_checks":[]}

    def evaluate(self):
        return gate.evaluate(self.ledger,self.contract,self.reports,self.identity)

    def test_bounded_empty_registry_does_not_claim_no_real_user_reports(self):
        self.ledger["reports"] = []
        r = self.evaluate()
        self.assertEqual(r["status"],"PASS_BOUNDED")
        self.assertEqual(r["tracked_public_cases"],0)
        self.assertIn("private inbox review",r["scope"])

    def test_missing_exception_or_failed_historical_refusal_blocks(self):
        self.ledger["reviewed_exceptions"].pop()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.setUp()
        self.reports[1]["rows"][0]["checks"].pop()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_catalog_deferred_does_not_become_fixed(self):
        self.reports[0]["rows"][1]["compatibility_findings"][0]["status"]="PASS"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_wrong_candidate_or_missing_platform_fails(self):
        self.reports[0]["candidate_commit"]="f"*40
        with self.assertRaises(ValueError):
            self.evaluate()
        self.setUp(); self.reports.pop()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_open_or_unconfirmed_regression_blocks(self):
        self.ledger["reports"]=[self.issue]
        self.assertEqual(self.evaluate()["status"],"BLOCKED")
        self.issue["classification"]="suspected"; self.issue["state"]="triage"
        self.assertEqual(self.evaluate()["status"],"BLOCKED")

    def test_verified_fix_requires_named_comparable_two_platform_evidence(self):
        self.ledger["reports"]=[self.issue]
        self.issue["state"]="verified"
        with self.assertRaises(ValueError):
            self.evaluate()
        self.issue["verification_checks"]=["scope verify foreign-private-read-denied"]
        with self.assertRaises(ValueError):
            self.evaluate()
        self.issue["verification_checks"]=["regression 99999 synthetic control"]
        self.reports[0]["rows"][0]["checks"].append({"name":self.issue["verification_checks"][0],"status":"PASS"})
        with self.assertRaises(ValueError):
            self.evaluate()
        self.reports[1]["rows"][0]["checks"].append({"name":self.issue["verification_checks"][0],"status":"PASS"})
        self.assertEqual(self.evaluate()["verified_regressions"], [self.issue["issue"]])

    def test_semantic_requires_explicit_review_separate_from_hard_gate(self):
        self.ledger["reports"]=[self.issue]
        self.issue["classification"]="semantic_experiment"; self.issue["state"]="reviewed"
        self.assertEqual(self.evaluate()["reviewed_other"], [self.issue["issue"]])
        self.issue["state"]="triage"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_no_private_payload_or_duplicate_public_issue(self):
        self.ledger["reports"]=[dict(self.issue, note="private detail")]
        with self.assertRaises(ValueError):
            self.evaluate()
        self.ledger["reports"]=[self.issue, self.issue]
        with self.assertRaises(ValueError):
            self.evaluate()


if __name__ == "__main__":
    unittest.main()

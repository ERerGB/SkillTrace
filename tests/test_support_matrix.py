import copy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from compatibility_plugin_matrix import checked_history, classify, sha, WRAPPER
from support_matrix import checked_mixed, checked_launch, checked_windows, STATUS_LABELS, markdown


class SupportMatrixTests(unittest.TestCase):
    def setUp(self):
        self.history=checked_history()
        self.mixed=json.loads((ROOT/"docs/compatibility/observed-mixed-plugin-candidate.json").read_text())
        self.identity={"version":self.mixed["candidate_version"],
                       "commit":self.mixed["candidate_commit"],
                       "wheel_sha256":self.mixed["candidate_wheel_sha256"]}
        self.wrapper=sha(ROOT/WRAPPER)

    def test_mixed_receipt_checks_exact_identity_and_case_coverage(self):
        # The checked-in receipt is immutable historical evidence, not the
        # current CI receipt. Bind it to the exact historical prefix it covers.
        # Production checked_mixed still requires the full current ledger.
        count=len(self.mixed["historical_wheels"])
        historical=self.history[:count]
        self.assertEqual(self.mixed["historical_wheels"],
                         [{"version":row["version"], "sha256":row["wheel_sha256"]} for row in historical])
        checked_mixed(self.mixed,self.identity,historical,self.wrapper)
        if count < len(self.history):
            with self.assertRaisesRegex(ValueError,"history differs"):
                checked_mixed(self.mixed,self.identity,self.history,self.wrapper)
        damaged=copy.deepcopy(self.mixed);damaged["rows"].pop()
        with self.assertRaisesRegex(ValueError,"coverage"):
            checked_mixed(damaged,self.identity,historical,self.wrapper)
        with self.assertRaisesRegex(ValueError,"not bound"):
            checked_mixed(self.mixed,{**self.identity,"wheel_sha256":"0"*64},historical,self.wrapper)

    def test_exit_zero_does_not_prove_capture(self):
        indexed={row["version"]:row for row in self.history}
        row=next(r for r in self.mixed["rows"] if r["wrapper_source"]=="candidate" and r["core"]=="0.12.0" and r["capture"]==1 and r["product"]==1)
        self.assertEqual(classify(row,indexed)["capture_expectation"],"unsupported_capture")
        self.assertEqual(classify(row,indexed)["status"],"PASS_BOUNDED")
        self.assertEqual(classify({**row,"log_lines":1},indexed)["status"],"BLOCKED")
        old=next(r for r in self.mixed["rows"] if r["wrapper_source"]=="0.12.0" and r["core"]=="candidate" and r["capture"]==1 and r["product"]==0)
        self.assertEqual(classify(old,indexed)["capture_expectation"],"off")
        self.assertEqual(classify({**old,"printed_event":True},indexed)["status"],"BLOCKED")

    def test_windows_reference_is_not_transferable(self):
        ref=json.loads((ROOT/"docs/compatibility/unreleased-windows-reference.json").read_text())
        receipt=ref["receipt"]
        identity={"version":"0.15.0","commit":ref["source_commit"],"wheel_sha256":receipt["wheel"]["sha256"]}
        checked_windows(receipt,identity,identity)
        with self.assertRaisesRegex(ValueError,"exact candidate"):
            checked_windows(receipt,identity,self.identity)
        damaged=copy.deepcopy(receipt)
        damaged["checks"]=[r for r in damaged["checks"] if r["name"]!="managed-plan-refusal"]
        with self.assertRaisesRegex(ValueError,"incomplete"):
            checked_windows(damaged,identity,identity)

    def test_bilingual_labels_distinguish_unknown_and_verified(self):
        self.assertNotEqual(STATUS_LABELS["unknown"],STATUS_LABELS["supported_verified"])
        self.assertNotEqual(STATUS_LABELS["unsupported"],STATUS_LABELS["deferred"])
        rows={"candidate":self.identity,"python_requires":">=3.9","candidate_components":{"plugin":"skill-trace","plugin_version":"0.4.2","root_skill":"skills-auditor"},
              "mixed_controls":57,"statuses":[{"id":"x","status":"unknown","scope_en":"not executed","scope_zh":"未执行","evidence":"none"}]}
        self.assertIn("not executed",markdown(rows,"en"))
        self.assertIn("未执行",markdown(rows,"zh-CN"))

    def test_shipped_launch_provenance_is_not_terminal_version(self):
        launch=json.loads((ROOT/"docs/compatibility/observed-shipped-launch-candidate.json").read_text())
        identity={"version":launch["candidate_version"],"commit":launch["candidate_commit"],
                  "wheel_sha256":launch["candidate_wheel_sha256"]}
        checked_launch(launch,identity,self.history)
        stale=next(r for r in launch["shipped_launch_controls"] if r["case"]=="legacy-wrapper-stale-0120-1")
        self.assertEqual(stale["log_lines"],1)
        self.assertIn("unsupported stale",stale["boundary"])
        bad=copy.deepcopy(launch)
        bad["shipped_launch_controls"][0]["interpreter_matches"]=False
        with self.assertRaisesRegex(ValueError,"provenance differs"):
            checked_launch(bad,identity,self.history)

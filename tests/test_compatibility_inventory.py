import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compatibility_inventory as ci
from compatibility_parser_probe import parser_tree, compare_parser_reports
from compatibility_matrix import bounded_failures, EXPECTED_BEHAVIOR
from compatibility_declaration_probe import EXTENSIONS, INVALID, fixtures
from compatibility_contract import verify as verify_contract
from compatibility_cli_contract import normalize_action, inventory as cli_inventory
import argparse


class InventoryTests(unittest.TestCase):
    def test_checked_in_inventory_binds_every_ledger_row(self):
        ledger = json.loads(ci.LEDGER.read_text())
        report = json.loads((ci.ROOT / "docs/compatibility/pinned-wheel-inventory.json").read_text())
        self.assertEqual(len(report["historical_versions"]), len(ledger))
        for expected, observed in zip(ledger, report["historical_versions"]):
            self.assertEqual({k: observed[k] for k in expected}, expected)
        self.assertEqual(report["adjacent_deltas"],
                         [ci.compare(a, b) for a, b in zip(report["historical_versions"], report["historical_versions"][1:])])

    def build(self, root, version, name="skills-auditor"):
        wheel = root / ("skills_auditor-" + version + "-py3-none-any.whl")
        with ZipFile(wheel, "w") as z:
            info = "skills_auditor-" + version + ".dist-info/"
            z.writestr(info + "METADATA", "Name: " + name + "\nVersion: " + version +
                       "\nRequires-Python: >=3.9\nRequires-Dist: example>=1\n")
            z.writestr(info + "entry_points.txt", "[console_scripts]\nskills-audit = skills_auditor.cli:main\n")
            z.writestr("skills_auditor/cli.py", "sub.add_parser('audit')\nsub.add_parser(dynamic)\n")
            z.writestr("skills_auditor/schemas/test.json", "{}")
        return wheel, {"version": version, "kind": "release", "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}

    def test_pinned_inventory_and_changed_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wheel, first = self.build(root, "0.12.0")
            _, second = self.build(root, "0.12.1")
            report = ci.collect(root, [first, second])
            row = report["historical_versions"][0]
            self.assertEqual(row["literal_parser_registrations"], [["skills_auditor/cli.py", "audit"]])
            self.assertEqual(row["console_scripts"], {"skills-audit": "skills_auditor.cli:main"})
            self.assertEqual(row["requires_dist"], ["example>=1"])
            other = dict(row, version="0.12.1", schema_files={**row["schema_files"], "skills_auditor/schemas/test.json": "different"})
            self.assertEqual(ci.compare(row, other)["changed_schema_files"], ["skills_auditor/schemas/test.json"])
            wheel.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                ci.collect(root, [first, second])

    def test_historical_identity_is_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            wheel, item = self.build(Path(tmp), "0.12.0", name="different")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                ci.inventory(wheel, item)

    def test_removed_entries_not_silent(self):
        original = {"version": "0.12.0", "console_scripts": {"x": "pkg:main"}, "literal_parser_registrations": [["a.py","x"]], "schema_files": {"a.json":"sha"}}
        new = {"version": "0.12.1", "console_scripts": {}, "literal_parser_registrations": [], "schema_files": {}}
        delta = ci.compare(original, new)
        self.assertEqual(delta["missing_console_scripts"], ["x"])
        self.assertEqual(delta["missing_parser_registrations"], [["a.py","x"]])
        self.assertEqual(delta["missing_schema_files"], ["a.json"])


class ParserCompatibilityTests(unittest.TestCase):
    def parser(self, *, extra_choices=(), required=False, removed=False):
        p = argparse.ArgumentParser()
        subs = p.add_subparsers(dest="command", required=True)
        cmd = subs.add_parser("plan" if not removed else "different")
        cmd.add_argument("operation", choices=["install", "update", *extra_choices])
        cmd.add_argument("--target")
        if required:
            cmd.add_argument("--required-new", required=True)
        return {"version": "0.12.0", "wheel_sha256": "a"*64, "parser_paths": parser_tree(p)}

    def test_additive_choices_not_confused_with_removal(self):
        old = self.parser()
        result = compare_parser_reports(old, self.parser(extra_choices=["restore"]))
        self.assertFalse(result["missing_paths"])
        self.assertFalse(result["review_findings"])
        self.assertTrue(result["additive_changes"])
        result = compare_parser_reports(old, self.parser(removed=True))
        self.assertEqual(result["missing_paths"], ["plan"])
        self.assertTrue(result["review_findings"])

    def test_new_required_parameter_requires_review(self):
        result = compare_parser_reports(self.parser(), self.parser(required=True))
        self.assertEqual([x["reason"] for x in result["review_findings"]], ["new-required-action"])

    def test_common_mode_behavior_failure_and_known_strict_boundary(self):
        rows = {key: ({"status": "accepted", "unchanged": True, "result_preserves_content": True}
                      if key in ("old_minimal", "old_override") else
                      {"status": "refused", "unchanged": True, "exit_code": 3, "code": "workspace_input"}) for key in fixtures()}
        sample = {"candidate_behavior": EXPECTED_BEHAVIOR,
                  "records": [{"label": "0.12.0", "wheel_sha256": "a"*64,
                               "strict_consumer": {"old_input_valid": True, "extended_input_valid": False,
                                                   "extension_acceptance": {k: False for k in EXTENSIONS}},
                               "declaration_observations": {"wheel_sha256": "a"*64, "observations": rows}}],
                  "comparisons": [{"baseline": "0.12.0", "parser": {"missing_paths": [], "review_findings": []},
                                   "behavior_controls_match": {k: True for k in EXPECTED_BEHAVIOR}}]}
        self.assertEqual(bounded_failures(sample), [])
        bad = {**EXPECTED_BEHAVIOR, "fixture_unchanged": False}
        self.assertEqual(bounded_failures({**sample, "candidate_behavior": bad}), ["candidate-common-mode-behavior"])
        sample["comparisons"][0]["behavior_controls_match"]["invalid_flag"] = False
        self.assertEqual(bounded_failures(sample), ["0.12.0:behavior-delta-needs-review"])


    def test_contract_anchors_and_classification_are_checked(self):
        result = verify_contract()
        self.assertEqual(result["status"], "PASS_BOUNDED")
        self.assertGreaterEqual(result["entries"], 14)
        self.assertEqual(result["candidate_names"]["root_skill"], "skills-auditor")


    def test_cli_surface_normalization_only_optional_positionals(self):
        positional = {"kind":"_StoreAction","flags":[],"nargs":"*","required":True}
        self.assertFalse(normalize_action(positional)["required"])
        self.assertTrue(normalize_action({**positional,"nargs":"+"})["required"])
        self.assertTrue(normalize_action({**positional,"flags":["--target"]})["required"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pins = [{"version":"0.12.0","sha256":"a"*64},{"version":"0.12.1","sha256":"b"*64}]
            for pin in pins:
                (root / ("parser-"+pin["version"]+".json")).write_text(json.dumps(
                    {"version":pin["version"],"wheel_sha256":pin["sha256"],"parser_paths":{"plan":[{**positional, "required":pin["version"]=="0.12.0"}]}}))
            result = cli_inventory(root,pins)
            self.assertEqual(len(result["paths"]["plan"]["variants"]),1)
            pins[1]["sha256"]="c"*64
            with self.assertRaisesRegex(ValueError,"not bound"):
                cli_inventory(root,pins)

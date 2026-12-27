import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compatibility_inventory as ci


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

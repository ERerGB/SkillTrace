"""Public cloud acceptance contract: only stable test IDs and local entries."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CloudTestIndexTests(unittest.TestCase):
    def test_index_has_unique_bounded_test_contracts(self):
        index = json.loads((ROOT / "docs/cloud-test-index.json").read_text())
        self.assertEqual(index["schema_version"], 1)
        ids = set()
        for row in index["groups"]:
            self.assertEqual(set(row), {
                "id", "issues", "purpose", "execution", "entry",
                "evidence_scope", "trigger",
            })
            name = row["id"]
            self.assertRegex(name, r"^[a-z][a-z0-9-]+$")
            self.assertNotIn(name, ids)
            ids.add(name)
            self.assertTrue(row["purpose"])
            self.assertTrue(row["issues"])
            self.assertTrue(all(type(i) is int and i > 0 for i in row["issues"]))
            self.assertEqual(row["execution"], "external-staging")
            self.assertIn(row["evidence_scope"], {
                "historical-staging", "staging-verified", "staging-prototype",
            })
            self.assertIn(row["trigger"], {"operator", "explicit-model"})
            path = ROOT / row["entry"]
            self.assertTrue(path.resolve().is_relative_to(ROOT) if hasattr(path, "is_relative_to")
                            else str(path.resolve()).startswith(str(ROOT) + "/"))
            self.assertTrue(path.is_file(), row["entry"])
        self.assertTrue({"collection-baseline", "collection-handoff",
                         "collection-reads", "collection-resume",
                         "cross-ai", "cross-environment", "cross-cli-journeys"} <= ids)

    def test_native_reads_are_not_unconditionally_run(self):
        rows = json.loads((ROOT / "docs/cloud-test-index.json").read_text())["groups"]
        rows = {r["id"]: r for r in rows}
        self.assertEqual(rows["collection-reads"]["trigger"], "explicit-model")
        for name in ("collection-handoff", "collection-reads", "collection-resume"):
            self.assertEqual(rows[name]["evidence_scope"], "staging-prototype")

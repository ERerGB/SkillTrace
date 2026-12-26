"""Evolution helps compare a selection and cannot approve an effect."""
from copy import deepcopy
import unittest

from skills_auditor.domains import evolution
from skills_auditor.lifecycle.common import LifecycleError


class SelectionComparisonTests(unittest.TestCase):
    def test_independent_source_and_entry_changes(self):
        version = {"snapshot": {"source_tree_sha256": "a" * 64}}
        original = deepcopy(version)
        for changed in (True, False):
            for moved in (True, False):
                inspection = {"source_tree_sha256": ("b" if changed else "a") * 64}
                result = evolution.compare_selection(version, inspection, "nested" if moved else ".")
                self.assertEqual(result.source_changed, changed)
                self.assertEqual(result.entry_changed, moved)
                self.assertEqual(result.unchanged, not changed and not moved)
                self.assertFalse(hasattr(result, "plan_id"))
        self.assertEqual(version, original)
        self.assertEqual(set(evolution.__all__), {"compare_selection", "SelectionComparison"})

    def test_missing_basis_and_invalid_entries_fail_closed(self):
        good = {"source_tree_sha256": "f" * 64}
        for value in ({}, None, {"source_tree_sha256": ""}, {"source_tree_sha256": "x" * 64}):
            with self.assertRaises(LifecycleError):
                evolution.compare_selection({"snapshot": value}, good, ".")
            with self.assertRaises(LifecycleError):
                evolution.compare_selection({"snapshot": good}, value, ".")
        with self.assertRaises(LifecycleError):
            evolution.compare_selection({"snapshot": good}, good, "../other")

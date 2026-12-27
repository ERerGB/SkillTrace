"""Gate incomplete cases without treating observed parser findings as lifecycle success."""
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location("runtime_replicas", Path(__file__).with_name("runtime-replicas.py"))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ResultExitTests(unittest.TestCase):
    def test_passed_lifecycle_with_observed_alias_conflict(self):
        row = {"status": "observed", "replicas": [{"status": "passed"}],
               "recursive_discovery_dry_run": {"diagnostic_class": "alias_conflict"}}
        self.assertEqual(runner.result_exit({"repositories": [row]}), 0)

    def test_incomplete_and_failed_are_distinct(self):
        for row in ({"status": "unverified"}, {"status": "observed", "replicas": []},
                    {"status": "observed", "replicas": [{"status": "unverified"}]},
                    {"status": "observed", "replicas": [{"status": "passed"}],
                     "large_resource_case": "unverified"}):
            self.assertEqual(runner.result_exit({"repositories": [row]}), 2)
        self.assertEqual(runner.result_exit({"repositories": [{"status": "observed",
                         "replicas": [{"status": "failed"}]}]}), 1)

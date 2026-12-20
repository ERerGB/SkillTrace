import copy
import unittest

from prepare_evidence import prepare


def inputs():
    row = {"cohort_date": "2026-10-01", "traffic_scope": "organic", "content_revision": "rev1",
           "first_actual_audit": "yes", "completed_stage_mask": "1010", "completed_stage_path": "install>actual_audit",
           "eligible_matured_journeys": 12, "eligible_matured_actual_audit_reported_journeys": 10,
           "eligible_matured_actual_audit_completed_journeys": 8}
    snapshot = {"schema_version": "skills-auditor-guide-stats/v1", "status": "healthy",
                "generated_at": "2026-10-16T01:01:00Z", "next_cursor": None,
                "export_query": {"endpoint": "journeys", "from": "2026-10-01", "to": "2026-10-14"},
                "watermark": {"generation": "g1", "refreshed_at": "2026-10-16T01:00:00Z"},
                "rows": [row]}
    history = {"schema_version": "skills-auditor-guide-coverage-evidence/v1", "data_kind": "synthetic",
               "content_revision": "rev1",
               "collection_checked_at": "2026-10-16T01:00:00Z", "collection_status": "healthy",
               "days": [{"cohort_date": "2026-10-01", "status": "healthy", "known_test_excluded": True},
                        {"cohort_date": "2026-10-02", "status": "healthy", "known_test_excluded": True}]}
    return snapshot, history


class PrepareEvidenceTests(unittest.TestCase):
    def test_maps_mature_eligible_fields_and_excludes_other_scope_and_revision(self):
        snapshot, history = inputs()
        snapshot["rows"] += [{**snapshot["rows"][0], "traffic_scope": "synthetic"},
                             {**snapshot["rows"][0], "content_revision": "rev2"}]
        result = prepare(snapshot, history, "2026-10-01", "2026-10-03", "rev1")
        self.assertEqual(result["days"][0]["eligible_journeys"], 12)
        self.assertEqual(result["days"][0]["actual_audit_completed_journeys"], 8)
        self.assertEqual(result["days"][1]["eligible_journeys"], 0)
        self.assertIsNone(result["days"][2]["eligible_journeys"])
        self.assertEqual(result["data_kind"], "synthetic")

    def test_health_check_between_refresh_and_export(self):
        snapshot, history = inputs()
        history["collection_checked_at"] = "2026-10-16T01:00:30Z"
        result = prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")
        self.assertLess(result["refreshed_at"], result["collection_checked_at"])
        self.assertLess(result["collection_checked_at"], result["generated_at"])

    def test_duplicate_partial_or_unhealthy_exports_are_not_combined(self):
        for mutate in (lambda s: s["rows"].append(copy.deepcopy(s["rows"][0])),
                       lambda s: s.update(next_cursor="more"),
                       lambda s: s.update(status="stale")):
            snapshot, history = inputs(); mutate(snapshot)
            with self.assertRaises(ValueError):
                prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")

    def test_different_stage_orders_with_same_completed_stages_are_distinct_rows(self):
        snapshot, history = inputs()
        snapshot["rows"].append({**snapshot["rows"][0], "completed_stage_path": "actual_audit>install"})
        result = prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")
        self.assertEqual(result["days"][0]["eligible_journeys"], 24)
        self.assertEqual(result["days"][0]["actual_audit_completed_journeys"], 16)

    def test_health_failure_preserves_missing_count_instead_of_trusting_present_rows(self):
        snapshot, history = inputs(); history["days"][0]["status"] = "partial"
        result = prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")
        self.assertIsNone(result["days"][0]["eligible_journeys"])
        self.assertEqual(result["days"][0]["status"], "partial")

    def test_wrong_query_scope_or_revision_cannot_fabricate_healthy_zero_days(self):
        snapshot, history = inputs()
        snapshot["export_query"]["to"] = "2026-10-01"
        with self.assertRaises(ValueError):
            prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")
        snapshot, history = inputs(); history["content_revision"] = "rev2"
        with self.assertRaises(ValueError):
            prepare(snapshot, history, "2026-10-01", "2026-10-14", "rev1")


if __name__ == "__main__":
    unittest.main()

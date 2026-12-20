"""Planning-tool regressions: synthetic counts never authorize a live experiment."""

import copy
import unittest
from datetime import date, timedelta

from feasibility import analyze, required_per_arm, stable_assignment, wilson_interval


def evidence():
    start = date(2026, 10, 1)
    return {
        "schema_version": "skills-auditor-first-audit-feasibility/v1",
        "data_kind": "observed",
        "generated_at": "2026-10-16T01:00:00Z",
        "collection_checked_at": "2026-10-16T01:00:00Z",
        "collection_status": "healthy",
        "report_window_hours": 24,
        "days": [
            {"cohort_date": (start + timedelta(days=i)).isoformat(),
             "status": "healthy", "known_test_excluded": True,
             "eligible_journeys": 1000,
             "actual_audit_reported_journeys": 800,
             "actual_audit_completed_journeys": 200}
            for i in range(14)
        ],
    }


def run(data, **overrides):
    args = {"minimum_useful_effect": .1, "minimum_report_coverage": .7,
            "max_enrollment_days": 28, "as_of": "2026-10-16T01:30:00Z"}
    args.update(overrides)
    return analyze(data, **args)


class PlanningMathTests(unittest.TestCase):
    def test_wilson_known_interval_and_zero_denominator(self):
        low, high = wilson_interval(50, 100)
        self.assertAlmostEqual(low, .4038315304, places=8)
        self.assertAlmostEqual(high, .5961684696, places=8)
        self.assertIsNone(wilson_interval(0, 0))
        self.assertAlmostEqual(wilson_interval(0, 10)[1], .2775327999, places=8)

    def test_required_sample_matches_hand_calculated_normal_formula(self):
        self.assertEqual(required_per_arm(.2, .1), 294)
        self.assertEqual(required_per_arm(.5, .05), 1565)
        self.assertGreater(required_per_arm(.2, .05), required_per_arm(.2, .1))

    def test_invalid_math_inputs_are_not_silently_coerced(self):
        for baseline, effect in [(0, .1), (1, .1), (.9, .2), (.2, 0), (.2, float("nan"))]:
            with self.subTest(baseline=baseline, effect=effect), self.assertRaises(ValueError):
                required_per_arm(baseline, effect)
        for successes, total in [(2, 1), (-1, 2), (True, 2)]:
            with self.assertRaises(ValueError):
                wilson_interval(successes, total)

    def test_controlled_assignment_is_stable_and_not_inferable_from_outcome(self):
        assignment = stable_assignment("synthetic-run-1", "test-seed", "controlled-v1")
        self.assertEqual(assignment, stable_assignment("synthetic-run-1", "test-seed", "controlled-v1"))
        groups = [stable_assignment(f"synthetic-{i}", "test-seed", "controlled-v1") for i in range(1000)]
        self.assertGreater(groups.count("control"), 400)
        self.assertLess(groups.count("control"), 600)
        self.assertTrue(set(groups) == {"control", "example"})


class FeasibilityTests(unittest.TestCase):
    def test_sufficient_observed_traffic_only_proposes_preregistration(self):
        result = run(evidence())
        self.assertEqual(result["recommendation"], "candidate_for_preregistration")
        self.assertFalse(result["launch_authorized"])
        self.assertEqual(result["observation"]["unknown_actual_audit_outcomes"], 2800)
        self.assertEqual(result["observation"]["completion_report_rate"], .2)
        self.assertNotIn("actual_failure_rate", result["observation"])

    def test_synthetic_fixture_cannot_become_real_traffic_evidence(self):
        data = evidence(); data["data_kind"] = "synthetic"
        result = run(data)
        self.assertIn("synthetic_input", result["blockers"])
        self.assertEqual(result["recommendation"], "more_evidence_required")

    def test_stale_health_and_missing_observations_are_not_zeros(self):
        data = evidence(); data["days"][4]["eligible_journeys"] = None
        data["days"][4]["status"] = "unavailable"
        result = run(data)
        self.assertIsNone(result["observation"])
        self.assertIsNone(result["planning"])
        self.assertIn("missing_counts", result["blockers"])
        data = evidence(); data["collection_checked_at"] = "2026-10-15T23:00:00Z"
        self.assertIn("collection_check_stale", run(data)["blockers"])

    def test_unhealthy_nonconsecutive_short_and_immature_windows_block(self):
        data = evidence(); data["days"][3]["status"] = "stale"
        self.assertIn("unhealthy_cohort_days", run(data)["blockers"])
        data = evidence(); del data["days"][3]
        result = run(data)
        self.assertIn("nonconsecutive_days", result["blockers"])
        self.assertIn("less_than_14_days", result["blockers"])
        data = evidence(); data["days"][-1]["cohort_date"] = "2026-10-15"
        self.assertIn("immature_cohort_days", run(data)["blockers"])

    def test_no_journeys_and_boundary_baseline_do_not_invent_sample_sizes(self):
        data = evidence()
        for row in data["days"]:
            for name in ("eligible_journeys", "actual_audit_reported_journeys", "actual_audit_completed_journeys"):
                row[name] = 0
        result = run(data)
        self.assertIn("no_eligible_journeys", result["blockers"])
        self.assertIsNone(result["planning"])
        data = evidence()
        for row in data["days"]: row["actual_audit_completed_journeys"] = 0
        self.assertIn("boundary_baseline", run(data)["blockers"])

    def test_low_reporting_coverage_and_small_traffic_are_separate_limits(self):
        data = evidence()
        for row in data["days"]:
            row.update(eligible_journeys=10, actual_audit_reported_journeys=8,
                       actual_audit_completed_journeys=2)
        self.assertEqual(run(data)["recommendation"], "structured_usability_comparison")
        data = evidence()
        for row in data["days"]: row["actual_audit_reported_journeys"] = 200
        self.assertIn("report_coverage_below_threshold", run(data)["blockers"])

    def test_duplicate_days_bad_counts_and_future_timestamps_rejected(self):
        for mutate in (
            lambda d: d["days"].append(copy.deepcopy(d["days"][0])),
            lambda d: d["days"][0].update(eligible_journeys=True),
            lambda d: d["days"][0].update(actual_audit_completed_journeys=900),
            lambda d: d.update(generated_at="2026-10-17T01:00:00Z"),
            lambda d: d.update(generated_at="2026-10-16T01:00:00"),
        ):
            data = evidence(); mutate(data)
            with self.subTest(data=data), self.assertRaises(ValueError): run(data)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Offline planning for #33. Reads aggregate evidence; never assigns live traffic."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist

SCHEMA = "skills-auditor-first-audit-feasibility/v1"
COUNT_FIELDS = ("eligible_journeys", "actual_audit_reported_journeys",
                "actual_audit_completed_journeys")


def finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return value


def count(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def timestamp(value, name):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a timezone-aware ISO timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be a timezone-aware ISO timestamp") from exc
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must use UTC")
    return result


def wilson_interval(successes, total, alpha=.05):
    """Two-sided Wilson score interval; no fabricated rate when denominator is zero."""
    count(successes, "successes"); count(total, "total")
    finite_number(alpha, "alpha")
    if successes > total or not 0 < alpha < 1:
        raise ValueError("invalid successes, total or alpha")
    if total == 0:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2)
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def required_per_arm(baseline, effect, alpha=.05, power=.8):
    """Equal-allocation, two-sided independent-proportions normal approximation."""
    for name, value in (("baseline", baseline), ("effect", effect), ("alpha", alpha), ("power", power)):
        finite_number(value, name)
    alternative = baseline + effect
    if not (0 < baseline < alternative < 1 and 0 < alpha < .5 and .5 < power < 1):
        raise ValueError("require 0 < baseline < baseline + effect < 1, 0 < alpha < .5, .5 < power < 1")
    pooled = (baseline + alternative) / 2
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)
    numerator = (z_alpha * math.sqrt(2 * pooled * (1 - pooled))
                 + z_power * math.sqrt(baseline * (1 - baseline) + alternative * (1 - alternative))) ** 2
    return math.ceil(numerator / (effect * effect))


def stable_assignment(unit_id, seed, experiment_id):
    """Controlled-test fixture only. Never called by the service or a CLI live route."""
    if any(not isinstance(v, str) or not v or len(v) > 256 for v in (unit_id, seed, experiment_id)):
        raise ValueError("bounded nonempty unit_id, seed and experiment_id required")
    payload = json.dumps([experiment_id, unit_id], separators=(",", ":")).encode()
    digest = hmac.new(seed.encode(), payload, hashlib.sha256).digest()
    return "control" if digest[0] < 128 else "example"


def analyze(data, *, minimum_useful_effect, minimum_report_coverage, max_enrollment_days=28,
            as_of=None, alpha=.05, power=.8):
    """Validate mature organic cohorts and return planning evidence, not launch approval."""
    finite_number(minimum_useful_effect, "minimum_useful_effect")
    finite_number(minimum_report_coverage, "minimum_report_coverage")
    finite_number(alpha, "alpha"); finite_number(power, "power")
    count(max_enrollment_days, "max_enrollment_days")
    if not (0 < minimum_useful_effect < 1 and 0 < minimum_report_coverage <= 1
            and max_enrollment_days > 0 and 0 < alpha < .5 and .5 < power < 1):
        raise ValueError("invalid planning parameters")
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA:
        raise ValueError(f"schema_version must be {SCHEMA}")
    if data.get("data_kind") not in ("observed", "synthetic"):
        raise ValueError("data_kind must be observed or synthetic")
    if type(data.get("report_window_hours")) is not int or data["report_window_hours"] != 24:
        raise ValueError("report_window_hours must be 24")
    now = timestamp(as_of, "as_of") if as_of else datetime.now(timezone.utc)
    generated = timestamp(data.get("generated_at"), "generated_at")
    refreshed = timestamp(data.get("refreshed_at", data["generated_at"]), "refreshed_at")
    checked = timestamp(data.get("collection_checked_at"), "collection_checked_at")
    if generated > now or checked > generated or refreshed > generated:
        raise ValueError("future generation/check timestamp or check newer than export")
    statuses = {"healthy", "stale", "unavailable", "partial"}
    if data.get("collection_status") not in statuses:
        raise ValueError("invalid collection_status")
    rows = data.get("days")
    if not isinstance(rows, list):
        raise ValueError("days must be an array")
    blockers = []
    if data["data_kind"] == "synthetic": blockers.append("synthetic_input")
    if now - refreshed >= timedelta(hours=2): blockers.append("watermark_stale")
    if now - checked >= timedelta(hours=2): blockers.append("collection_check_stale")
    if data["collection_status"] != "healthy": blockers.append("collection_unhealthy")
    if len(rows) < 14: blockers.append("less_than_14_days")
    days, totals = [], [0, 0, 0]
    complete = True
    for row in rows:
        if not isinstance(row, dict): raise ValueError("each day must be an object")
        try:
            day = date.fromisoformat(row["cohort_date"])
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError("cohort_date must be YYYY-MM-DD") from exc
        if day.isoformat() != row["cohort_date"]: raise ValueError("cohort_date must be YYYY-MM-DD")
        days.append(day)
        # Every journey issued during the day has aged 24h only at day+2 midnight.
        mature_at = datetime.combine(day + timedelta(days=2), datetime.min.time(), timezone.utc)
        if mature_at > refreshed: blockers.append("immature_cohort_days")
        if row.get("status") not in statuses: raise ValueError("invalid day status")
        if row["status"] != "healthy": blockers.append("unhealthy_cohort_days")
        if row.get("known_test_excluded") is not True: blockers.append("test_exclusion_unverified")
        values = [row.get(key) for key in COUNT_FIELDS]
        if any(v is None for v in values):
            blockers.append("missing_counts"); complete = False
            continue
        values = [count(value, key) for key, value in zip(COUNT_FIELDS, values)]
        if not values[2] <= values[1] <= values[0]:
            raise ValueError("completed <= reported <= eligible required for every cohort")
        totals = [a + b for a, b in zip(totals, values)]
    if len(set(days)) != len(days): raise ValueError("duplicate cohort dates")
    days.sort()
    if any(b - a != timedelta(days=1) for a, b in zip(days, days[1:])):
        blockers.append("nonconsecutive_days")
    observation, planning = None, None
    if complete:
        eligible, reported, completed = totals
        interval = wilson_interval(completed, eligible, alpha)
        coverage_interval = wilson_interval(reported, eligible, alpha)
        observation = {
            "cohort_days": len(days), "eligible_mature_journeys": eligible,
            "actual_audit_reported_journeys": reported,
            "actual_audit_completed_journeys": completed,
            "unknown_actual_audit_outcomes": eligible - reported,
            "completion_report_rate": completed / eligible if eligible else None,
            "completion_report_rate_interval": interval,
            "any_report_coverage": reported / eligible if eligible else None,
            "any_report_coverage_interval": coverage_interval,
            "eligible_journeys_per_day": eligible / len(days) if days else None,
        }
        if not eligible:
            blockers.append("no_eligible_journeys")
        else:
            if coverage_interval[0] < minimum_report_coverage:
                blockers.append("report_coverage_below_threshold")
            baseline = completed / eligible
            if baseline in (0, 1): blockers.append("boundary_baseline")
            elif baseline + minimum_useful_effect >= 1: blockers.append("effect_exceeds_probability_range")
            else:
                per_arm = required_per_arm(baseline, minimum_useful_effect, alpha, power)
                scenarios = []
                # Maximum of this symmetric normal formula is at pooled probability .5.
                # Include it if inside the interval; endpoints show baseline uncertainty.
                candidates = sorted(set([interval[0], baseline, interval[1]]
                    + ([.5 - minimum_useful_effect / 2]
                       if interval[0] <= .5 - minimum_useful_effect / 2 <= interval[1] else [])))
                for candidate in candidates:
                    valid = 0 < candidate < candidate + minimum_useful_effect < 1
                    scenarios.append({"baseline": candidate,
                        "per_arm": required_per_arm(candidate, minimum_useful_effect, alpha, power) if valid else None})
                conservative = max(s["per_arm"] for s in scenarios if s["per_arm"] is not None)
                if any(s["per_arm"] is None for s in scenarios): blockers.append("effect_invalid_in_baseline_interval")
                daily = observation["eligible_journeys_per_day"]
                planning = {
                    "method": "two_sided_equal_allocation_normal_approximation",
                    "alpha": alpha, "power": power,
                    "minimum_useful_effect_absolute": minimum_useful_effect,
                    "minimum_report_coverage_lower_bound": minimum_report_coverage,
                    "per_arm_at_point_estimate": per_arm,
                    "baseline_sensitivity": scenarios,
                    "per_arm_for_planning": conservative,
                    "total_for_planning": 2 * conservative,
                    "estimated_enrollment_days": math.ceil(2 * conservative / daily),
                    "final_report_wait_hours": 24,
                    "max_enrollment_days": max_enrollment_days,
                }
    recommendation = "more_evidence_required"
    if not blockers and planning:
        recommendation = ("candidate_for_preregistration"
            if planning["estimated_enrollment_days"] <= max_enrollment_days
            else "structured_usability_comparison")
    return {
        "schema_version": "skills-auditor-first-audit-planning-result/v1",
        "data_kind": data["data_kind"], "evaluated_at": now.isoformat(),
        "launch_authorized": False, "recommendation": recommendation,
        "blockers": sorted(set(blockers)), "observation": observation, "planning": planning,
        "interpretation": [
            "Completion-report rate measures received self-reports, not verified audit completion.",
            "No report means unknown actual outcome, not an audit failure.",
            "Journeys are opt-in flows, not unique people; repeated flows and automation may remain.",
            "Intervals and sample estimates assume independent units; no identity deduplication proves this.",
            "Reporting coverage does not establish representativeness of people who did not opt in.",
            "Projected enrollment assumes future eligible traffic matches this observed window.",
            "A registered experiment and controlled assignment verification are still required.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--minimum-useful-effect", type=float, required=True,
                        help="Absolute increase in completion-report probability (0.05 = 5 percentage points)")
    parser.add_argument("--minimum-report-coverage", type=float, required=True,
                        help="Required lower confidence bound for any actual-audit report coverage")
    parser.add_argument("--max-enrollment-days", type=int, default=28)
    parser.add_argument("--as-of", help="UTC timestamp for reproducible offline replay; defaults to current UTC")
    parser.add_argument("--alpha", type=float, default=.05)
    parser.add_argument("--power", type=float, default=.8)
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.evidence.read_text(encoding="utf-8"))
        result = analyze(data, minimum_useful_effect=args.minimum_useful_effect,
                         minimum_report_coverage=args.minimum_report_coverage,
                         max_enrollment_days=args.max_enrollment_days, as_of=args.as_of,
                         alpha=args.alpha, power=args.power)
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

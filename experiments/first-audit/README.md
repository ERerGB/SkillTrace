# First-audit experiment preparation

This directory prepares [issue #33](https://github.com/ERerGB/skills-auditor/issues/33).
It does not enable public assignment, contact participants, or collect telemetry.
See the [experiment protocol](../../docs/first-audit-experiment.md) and the
[preregistration template](preregistration.md).

Run the standard-library tests from the repository root:

```bash
python3 -m unittest discover -s experiments/first-audit -p 'test_*.py' -v
```

Replay the **synthetic** example:

```bash
python3 experiments/first-audit/feasibility.py \
  experiments/first-audit/synthetic-evidence.json \
  --minimum-useful-effect 0.10 --minimum-report-coverage 0.70 \
  --max-enrollment-days 28 --as-of 2026-10-16T01:30:00Z
```

The numbers and dates in this fixture test the calculator; they are not measured
traffic or proposed business thresholds. The result always has
`launch_authorized: false`. The synthetic input additionally has the
`synthetic_input` blocker. Real evidence must be collected after #32 is healthy.

## Evidence input

The calculator deliberately consumes a reviewed aggregate evidence file, not
arbitrary request counts or private journey records. It makes no network calls.
Its schema is `skills-auditor-first-audit-feasibility/v1`:

| Field | Meaning |
| --- | --- |
| `data_kind` | `observed` or `synthetic`; never relabel test traffic as observed |
| `generated_at` | UTC export timestamp |
| `collection_checked_at` | UTC time of the latest actual collection/aggregation health check; copying an old export does not update it |
| `collection_status` | `healthy`, `stale`, `unavailable` or `partial` |
| `report_window_hours` | Exactly `24` |
| `days` | Consecutive UTC journey-issuance cohorts, including healthy days with zero eligible journeys |
| `days[].cohort_date` | `YYYY-MM-DD`; one row per complete UTC cohort day |
| `days[].status` | Health throughout that cohort's issuance and 24-hour report windows; it is not inferred from a current healthy status |
| `days[].known_test_excluded` | True only after controlled/known-test traffic is excluded |
| `days[].eligible_journeys` | Mature organic opt-in flows explicitly eligible for a first actual audit |
| `days[].actual_audit_reported_journeys` | Those eligible flows with any actual-audit report received inside 24 hours |
| `days[].actual_audit_completed_journeys` | Those eligible flows with at least one completed actual-audit report inside 24 hours |

All counts refer to the same eligible, mature cohort, not all requests, all
reports or all consented journeys. Unknown eligibility is excluded and must be
reported separately in the evidence publication. Missing counts are `null`, not
zero. Counts must satisfy `completed <= reported <= eligible`. A failed report
followed by a completed retry counts once as reported and once as completed.
The entire UTC day is mature only at midnight two days after `cohort_date`.

Use `prepare_evidence.py` to select organic rows of one frozen content revision,
sum `eligible_matured_journeys`,
`eligible_matured_actual_audit_reported_journeys` and
`eligible_matured_actual_audit_completed_journeys` across the other dimensions
exactly once, and attach corresponding historical health evidence:

```bash
python3 experiments/first-audit/prepare_evidence.py \
  /path/to/complete-journeys-export.json /path/to/coverage-history.json \
  --from 2026-10-01 --to 2026-10-14 --content-revision FROZEN_REVISION \
  > /path/to/reviewed-evidence.json
```

The command's dates are illustrative. Replace them with the observation window.
The export is the complete single-watermark JSON emitted by the documented
[statistics client](../../docs/install-guide-api.md#standard-library-consumer).
The separately reviewed coverage-history JSON has this shape (example only):

```json
{
  "schema_version": "skills-auditor-guide-coverage-evidence/v1",
  "data_kind": "synthetic",
  "content_revision": "FROZEN_REVISION",
  "collection_checked_at": "2026-10-16T01:00:00Z",
  "collection_status": "healthy",
  "days": [
    {
      "cohort_date": "2026-10-01",
      "status": "healthy",
      "known_test_excluded": true
    }
  ]
}
```

Each day's coverage must cover its issuance day and the following report day.
Include a reference to the health/operational evidence in the published record.
Do not call a date healthy merely because its current export is readable. An
absent historical day becomes unavailable with null counts, even when the API
has some rows for that date. A healthy covered date with no rows becomes zero.
The adapter requires the client's `export_query` to cover all selected dates
and the historical evidence to name the selected content revision. It rejects
duplicate rows and unfinished or unhealthy exports; it does
not infer missing eligibility or convert synthetic evidence into observed data.

Preserve API schema,
source revision, export watermarks, exclusions and the query window in the
published evidence record. The current health response alone cannot establish
14 healthy historical days. If historical coverage or first-audit eligibility
is unavailable, leave the evidence incomplete and report the gap; do not fill
it from ordinary request totals.

## Calculation and interpretation

The primary planning quantity is **received completion reports / eligible mature
journeys**, not verified completion. The tool also reports any-report coverage
and the number with unknown actual outcomes. Coverage is checked against the
explicit threshold using its lower confidence bound. Coverage does not establish
that people who opted in represent everyone who viewed the guide.

Intervals use the two-sided [Wilson score method](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm).
Sample size uses the equal-allocation, independent-proportions normal
approximation with a two-sided alpha (default .05) and power (default .80):

```text
p1 = p0 + minimum_useful_effect
pbar = (p0 + p1) / 2
n_per_arm = ceil((z_(1-alpha/2) * sqrt(2*pbar*(1-pbar))
                 + z_power * sqrt(p0*(1-p0) + p1*(1-p1)))^2 / (p1-p0)^2)
```

This is a planning approximation, without continuity correction. It is not a
guarantee of achieved power or an exact small-sample test. Boundary estimates of
zero or one require more evidence. Baseline sensitivity uses the Wilson interval
endpoints and the formula's maximum at pooled probability .5 when inside that
interval. The largest valid estimate is used for traffic planning. If the chosen
effect is impossible anywhere in the interval, the tool reports a blocker.

Projected enrollment assumes the future daily eligible flow count matches the
observed window and assumes independent flows. Multiple flows by one person
cannot be deduplicated without identity and weaken that assumption. Enrollment
days exclude the final 24-hour reporting wait. Freeze the horizon before launch;
do not stop when a promising result appears. No feasibility result launches a
test, chooses a winner, or closes #33.

## Controlled examples and assignment

`variants.json` defines the single treatment addition. `actual-audit.sh` is the
candidate inline command block; run it with `sh` after reviewing it. It only
audits the user-selected existing directory. `demo.py` creates and cleans a
temporary synthetic skill for a demonstration shared by both variants:

```bash
python3 experiments/first-audit/demo.py
sh experiments/first-audit/actual-audit.sh
```

Neither sends a report. Neither applies fixes. The optional repair reference
must still require reviewing the exact plan and explicitly approving apply.

## Demonstration audit

Install the CLI, then run `python3 experiments/first-audit/demo.py` from a local
checkout. This creates a temporary, synthetic `demo-skill`, runs a read-only
audit, and removes its own fixture. Expect one skill with valid metadata. It is
the demonstration stage, not an audit of your own skills. The same demonstration
is available in both future guide variants and never sends a report automatically.

`stable_assignment()` is an offline HMAC fixture for testing repeatable 50/50
assignment. It accepts a run ID, fixed test seed and experiment ID. It is not
imported by the service. A future live implementation needs a private seed,
server-issued unit, persisted assignment before outcome, and the controlled
checks in the preregistration; this fixture alone does not establish deployment
correctness or balanced live samples.

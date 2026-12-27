# First-audit example experiment preparation

[Issue #33](https://github.com/ERerGB/skills-auditor/issues/33) depends on the
measurement and coverage evidence in
[issue #32](https://github.com/ERerGB/skills-auditor/issues/32). This is preparation,
not a launched experiment. No existing traffic snapshot establishes first-audit
completion or experimental feasibility.

The installation guide and statistics belong to Skills Auditor. OSS Traffic Ops
may read the versioned aggregate APIs for path analysis. It does not define the
outcome, identify visitors across sites or supply missing journey observations.

## Separate journey stages

Installation, a synthetic demonstration, an actual read-only audit and a reviewed
repair closure answer different adoption questions. Measure each independently.
A person can skip the demo, find no issues during an actual audit, or have no
repair to perform. These cases do not mean failure. Failure followed by a
successful retry remains visible as separate attempts but contributes only one
completed journey for that stage. Unreported outcomes remain unknown.

For #33 the primary candidate is a **received actual-audit completion report**
within a 24-hour, explicitly opted-in journey. Report only after auditing the
intended skills directory and understanding the result. Metadata findings may
produce a nonzero exit status while still completing a useful audit. Empty or
wrong directories do not demonstrate inspection of the intended skills.

Install, demo and repair completion reports are secondary. A repair closure
requires reviewing the proposed changes, explicitly approving apply and checking
verification. The experiment never treats viewing a command, fetching a guide,
opening a next hop or running `--version` as actual-audit completion.

## Before deciding on a live comparison

Collect at least 14 consecutive healthy UTC cohort days. Every included journey
must have its full 24-hour reporting opportunity. Publish the observation dates,
guide revision, eligibility definition, organic/synthetic separation, health
history, source/aggregate agreement and counts of unknown eligibility and missing
reports. A current healthy endpoint cannot prove past coverage.

Use the [offline calculator](../experiments/first-audit/README.md) with an explicit
minimum useful absolute effect, report-coverage requirement and maximum enrollment
window. It reports sample needs, baseline uncertainty and projected enrollment
time; it cannot approve launch. No-cookie flows and people who decline consent
remain visible only as aggregate requests, not an invented journey denominator.

Participation and reporting are self-selected. Even high reporting coverage among
opted-in journeys does not establish coverage of all users. Assignment randomizes
only eligible opted-in flows; a positive result is about their completion reports.
Repeated flows by one person, unrecognized automation and reporting behavior limit
interpretation and the independence assumption behind interval estimates.

## Variant and decision preparation

Freeze the then-current guide as control. The treatment adds one runnable
actual-audit example from [variants.json](../experiments/first-audit/variants.json).
Both arms use the same installation, consent, eligibility and reporting flows.
Common demonstration and repair references stay identical. Do not add reminders
or a different feedback prompt to only one arm.

Complete the [preregistration](../experiments/first-audit/preregistration.md) before
launch: baseline, practical effect, allocation unit, sample needs, horizon,
primary/secondary outcomes, analysis and outage rules. Validate assignment and
measurement in an isolated deployed environment. Keep public assignment disabled
until these prerequisites and the launch decision are recorded. The offline
assignment fixture only tests deterministic behavior; it is not a deployed test.

## Structured usability comparison

If eligible traffic or reporting coverage is insufficient, use this bounded
comparison instead of claiming a statistically powered online result:

1. Recruit six consenting adults who have not completed an actual Skills Auditor
   audit; report their relevant host experience and selection method without
   publishing identities. Participation and recruitment are a separate action;
   no messages are sent by this preparation work.
2. Assign three to the frozen control and three to the example using a recorded,
   balanced random allocation. Each participant sees only one variant for the
   primary task, avoiding learning from one version before trying the other.
3. Use the same task: install if needed, choose their actual skill directory,
   perform a read-only audit, and explain one finding or why no issue was found.
   Limit the attempt to 30 minutes. Do not require repairing skills. Keep any
   temporary demo optional and record when it was used.
4. Record whether the participant completed the task without help, completion
   time, assistance, command errors and the exact point of confusion. A moderator
   may observe locally with consent; publish coded notes and aggregate evidence,
   not paths, files, accounts, screen recordings or raw audit output. If privacy
   prevents observation, mark completion as self-reported rather than observed.
5. Ask the same brief questions after the task: what the command inspected, what
   the result meant, and what they would do next. Demonstrate the optional report
   control afterward, so a moderator reminder does not alter the primary task.
6. Report all six outcomes and any recruitment shortfall, without significance
   claims or a conversion-rate winner. Use repeated observable problems to revise
   the example. Archive versions and state what greater traffic, eligibility and
   reporting coverage would justify a future randomized test.

Agent simulations and fixture runs are engineering checks, not substitutes for
these participants. This preparation does not recruit them or mark #33 complete.

## Prepared artifacts and validation

The experiment directory contains the calculator, strict aggregate input contract,
synthetic fixture, standard-library tests, offline assignment fixture, candidate
example and common temporary demonstration. Run:

```bash
python3 -m unittest discover -s experiments/first-audit -p 'test_*.py' -v
```

Validation covers missing/stale/immature observations, duplicate or inconsistent
cohorts, boundary baselines, report coverage, traffic shortage, repeatable test
assignment and known statistical calculations. Synthetic validation is labeled
separately from production evidence. #33 stays open until an authorized real
comparison has completed and its evidence is published.

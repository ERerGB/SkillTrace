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

## Production feasibility observation, 2026-11-20

At the 13:07:24 UTC refresh, the production health, daily, and journey endpoints
returned healthy snapshots. The UTC cohort export for November 20 contained
zero organic journeys, zero mature eligible journeys, and zero eligible
actual-audit reports. Completion rate, reporting coverage, and their intervals
are undefined with an empty denominator. This launch-day snapshot supplies
neither a full cohort day nor the 14 consecutive mature days required for planning.

Public assignment stays disabled. Review the [deployment coverage](install-guide-coverage.md)
and subsequent refresh history before estimating sample size. If eligible traffic
remains insufficient, use the structured comparison above and record the actual
participants, outcomes, and uncertainty before making a product decision.

## Production feasibility review, 2026-12-01

**Use the six-person structured comparison.** The production aggregates contain
zero recorded eligible organic journeys. The calendar allows at most nine mature
full cohort days, and their historical health is unverified. Public assignment
still requires a separate decision. [Structured walkthrough record](../experiments/first-audit/walkthrough-2026-12-01.zh.md)

### What production recorded

Read-only queries against the production `skills-auditor-guide` D1 database
covered November 20 through December 1 inclusive, ending at the December 1
08:07:23.860 UTC refresh. The query grouped `guide_daily` by scope, record type
and route or report stage, and `guide_cohorts` by issuance date, scope, revision
and eligibility. Both queries used the stored aggregates underlying the v1 API.
The content revision on every returned row was
`d7edfbffe556d17eab6f8ae8dd5fb9b59572aa38`.

| Persisted observations through the watermark | Organic (unmarked) | Known synthetic |
| --- | ---: | ---: |
| HTTP requests | 4 | 33 |
| Opted-in journeys | 0 | 2 |
| Journeys with unknown first-audit eligibility | 0 | 2 |
| Mature eligible journeys | 0 | 0 |
| Mature eligible journeys with any / completed actual-audit report | 0 / 0 | 0 / 0 |
| Accepted stage reports across all eligibility classes | 0 | 5 |

The four unmarked requests were one guide request on November 20 and two entry
requests plus one guide request on November 29. Without a consented journey,
their eligibility and audit outcomes are unknown. The two synthetic journeys
were issued on November 20. Their five reports comprised two install, one demo,
one actual audit and one repair. The 832 historical redirect requests mentioned
in #32 have no first-audit eligibility observation. [Issue #32 coverage discussion](https://github.com/ERerGB/skills-auditor/issues/32#issuecomment-7247448354)

The generation was `547f7afb-b69b-4412-82ca-81ca94b4d71c` before and after
the aggregate read. Event and report high-water IDs were 37 and 14. Stored source
and aggregate HTTP counts agreed at 37 each. Refresh age was under two hours
at review. This reconciles requests already persisted. The production schema
did not contain `guide_refresh_history`, and the reviewed #32 evidence supplied
no equivalent per-refresh history or independent record of capture failures
for the full window. Daily coverage and missed captures therefore remain unknown.

### UTC maturity and sample decision

November 20 was a partial deployment day. November 21–29 are the nine full
issuance days old enough for even their last journey to have had 24 hours to
report. November 30 matures on December 2 at 00:00 UTC. The earliest possible
14-day run from deployment is November 21–December 4, maturing December 6 at
00:00 UTC, **conditional on evidence of health through the December 5 report
day**. Reaching that date alone cannot certify the run. [Deployment observations](install-guide-coverage.md)

Among recorded eligible organic journeys, zero lack a report because the
denominator itself is zero. Both the completion-report rate and any-report
coverage are 0/0. Their Wilson intervals, a baseline-derived sample per arm
and a projected enrollment duration are undefined. No daily zeros were imputed
for missing coverage, and the calculator's synthetic thresholds were not used.
Reconsider when a single guide revision has 14 consecutive documented healthy
cohorts with full reporting windows, known tests excluded, and enough mature
eligible traffic to estimate a baseline. Set the useful effect, minimum
coverage and maximum enrollment horizon on practical grounds, then check that
the coverage lower bound and projected sample satisfy those choices using the
[calculator](../experiments/first-audit/README.md).

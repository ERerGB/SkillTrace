# First-audit comparison preregistration

Status: **template, not registered; public assignment remains disabled**.
Fill all fields from reviewed #32 evidence before a launch decision. Preserve
the completed version and source commit before collecting experiment outcomes.

| Required field | Value to record before launch |
| --- | --- |
| Experiment ID and owner | Pending |
| Source commit and guide baseline hash | Pending |
| Public guide URL, control and treatment content hashes | Pending |
| Fourteen consecutive healthy observation dates | Pending, with coverage evidence link |
| Organic eligible mature journeys; completion and any-report counts | Pending |
| Baseline completion-report rate and Wilson interval | Pending |
| Smallest useful absolute improvement and practical rationale | Pending; choose independently of desired sample size |
| Minimum acceptable reporting coverage and rationale | Pending; it does not remove self-selection bias |
| Sample size per arm and baseline sensitivity | Pending; attach calculator input, output and command |
| Enrollment start, fixed end, maximum duration and final report cutoff | Pending; cutoff is 24 hours after last assignment |
| Controlled assignment/measurement verification | Pending; exact environment, revision and evidence |
| Applicable healthy-data and privacy checks | Pending |
| Launch decision | Not made |

## Registered design

- **Unit:** one explicitly opted-in, server-issued journey. Before assignment,
  ask whether the person has not yet completed an actual audit and intends to
  try their first. Only an explicit yes is eligible. Unknown/no remain outside
  the randomized analysis. This is self-reported eligibility, not identity
  verification. A repeat guide request with the same live journey retains its
  assignment; expired/new journeys may belong to a previous participant.
- **Assignment:** 1:1 control versus example, once before variant exposure and
  before any outcome, persisted for that journey. Use the same consent and
  eligibility prompt in both arms. No UA-based assignment. Do not assign on
  report submission. No publicly queryable seed or variant override.
- **Intervention:** freeze the current guide as control. Treatment adds only
  `actual-audit.sh` and its reading guidance from `variants.json`. Installation
  paths, stage controls, optional common demo, direct references and voluntary
  reporting prompts remain identical.
- **Primary outcome:** at least one `actual_audit` completed self-report received
  within 24 hours of assignment, per eligible assigned journey. Denominator is
  all eligible assigned journeys, not only reporters or next-hop requests.
  No report contributes no observed completion report; its actual outcome stays
  unknown. This estimates an effect on reports, not verified audit completion.
- **Secondary:** installation/demo/repair completion reports, any actual-audit
  report coverage, skipped/not-needed reports, and time to first completed
  actual-audit report among reporters. Report conditional timing separately;
  it does not measure time for missing reports. No composite success score.
- **Analysis:** publish assigned denominators, reported counts, completion
  counts, unknown counts, Wilson intervals and the difference between arms.
  Use a preregistered two-sided two-proportion test and a Wilson/Newcombe
  difference interval at 95% confidence. Treat the point estimate as meaningful
  only if at least the chosen minimum useful effect; require the lower interval
  bound above zero before declaring evidence in favor. A failed threshold means
  inconclusive/no demonstrated useful improvement, not proof of equivalence.
- **Quality gates:** check assignment persistence, exposure/report joins,
  sample-ratio mismatch, duplicates, 24-hour maturity and source/aggregate
  agreement. Known controlled traffic is excluded by environment or trusted
  synthetic marking. Spoofable UA classes alone cannot establish people or bots.
  Predeclare handling of remaining automation and repeat-flow uncertainty.
- **Stopping:** no optional stopping for success. At the fixed end, wait 24 hours,
  then analyze. An outage, privacy failure or broken assignment stops enrollment
  for safety and yields an inconclusive run; do not selectively drop affected
  users after seeing outcomes. A replacement run needs a new ID and plan.

## Controlled verification before launch

Use only isolated test resources and synthetic journeys. Verify 1:1 assignment
over a large fixed seeded fixture; revisit the same journey across HTML/JSON,
refreshes and retries; verify identical outcome prompts and installation URLs.
Exercise rejected consent, ineligible/unknown eligibility, absent reports, failed
then successful reports, idempotent and conflicting retries, expired credentials,
out-of-order stages, sink outage and late data. Confirm production has no test
records and the treatment is never selected by outcome or incoming UA. Offline
fixture success is separate from this deployed-runtime verification.

## When traffic does not support a randomized test

Run the structured protocol in the [experiment document](../../docs/first-audit-experiment.md#structured-usability-comparison).
Do not reduce the minimum useful effect or change the primary outcome merely
to obtain enough samples. Publish what observation volume, reporting coverage
and measurement repair would justify reconsidering a future randomized run.

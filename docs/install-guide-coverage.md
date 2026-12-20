# Installation guide coverage, November 2026

The first deployed revision was `d7edfbffe556d17eab6f8ae8dd5fb9b59572aa38` in both environments. Each Worker used its own D1 database. The release operator verified HTTPS, consent and authorization errors, four voluntary report stages, retry deduplication, conflicting retries, aggregate pagination, count reconciliation and a later scheduled refresh.

| UTC observation window | Worker deployment | Requests in manual snapshot | Journeys | Install / demo / actual audit / repair reports | Manual → scheduled refresh (UTC) |
| --- | --- | --- | --- | --- | --- |
| Nov 19, 22:17–22:30 | staging, `5a606034f3b64aa48f650972056b99d6` | 20 synthetic, 1 unmarked diagnostic HEAD | 1 synthetic | 1 / 1 / 1 / 1 synthetic | 22:18:21 → 22:29:55 |
| Nov 20, 07:17–07:29 | production, `08db572f0c424627be6c2f936b10df5f` | 33 synthetic | 2 synthetic | 2 / 1 / 1 / 1 synthetic | 07:18:35 → 07:28:45 |

The interrupted production probe accounts for the extra install report. Both environments recorded zero organic journeys or reports in these snapshots. Each hourly schedule was restored after accelerated cron verification. Runtime tests exercised automation hints, sink failures, timeouts, missing observations, retention and stale data. Production probes used healthy bindings.

Use the [production installation guide](https://skills-auditor-guide.me-lab.workers.dev/guide) or the [direct installation instructions](install.md). For experiment planning, collect organic eligible cohorts by issuance date and content revision. Review the 30-day refresh history for count mismatches and gaps across each issuance day and its following 24-hour reporting window. Successful refreshes alone cannot establish that every request was captured. Missing observations and known test traffic must be accounted for before preregistration.

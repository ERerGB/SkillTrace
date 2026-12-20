# Installation guide statistics API

The Skills Auditor project owns this read-only integration contract. OSS Traffic
Ops and other authorized consumers can retrieve aggregates without direct D1
access or receiving individual workflow credentials. This API does not attribute
a GitHub clone, star or account to a guide workflow.

The guide service is deployed independently of the Python CLI. Its public guide
is `/guide`, with an equivalent resource at `/guide.json`. The statistics paths
below are relative to that service's HTTPS origin. Use separate origins and
credentials for staging and production.

## Explicit voluntary reports

These public POST endpoints are separate from the read-only statistics API. They
must be invoked deliberately after the user chooses to participate; never add
them to an installer, audit command or background client. Send JSON bodies using
`Content-Type: application/json`, with at most 2,048 bytes and only documented
fields. Cookie-authenticated browser writes require the same service origin.

`POST /api/v1/journeys` accepts:

```json
{
  "consent": true,
  "first_actual_audit": "unknown",
  "request_id": "a4b04e09-fb43-4d3c-b2ad-867937f532f0"
}
```

`consent` must be exactly `true`. `first_actual_audit` is `yes`, `no` or `unknown`
(the default). Answer `yes` only when the user has not yet completed a real audit
and intends to try their first; this is self-reported eligibility. A new flow
returns HTTP `201` with `token`, `created_at`, `expires_at`, `linked: true` and
`evidence: "voluntary_self_report"`. Browsers also receive the secure HttpOnly
`__Host-guide_journey` cookie. Keep a tool client's token private and send it
only in the `X-Journey-Token` request header to this service. No token belongs in
a URL or command line.

Generate a fresh lowercase UUID v4 for `request_id` after explicit consent; the
example is not a reusable ID. This is a private, body-only retry key: retain it
for retries of the same consent payload, never put it in a URL or public log.
An unchanged retry can recover the same unexpired credential without adding a
new workflow to the denominator. A conflicting payload returns `409`; an expired
request ID returns `410`. The service stores its hash, not the body-only key, and
uses the separate deployment secret `JOURNEY_SECRET` for credential derivation.

When a still-valid credential is supplied again, consent returns HTTP `200`
with `reused: true` and the original expiry; it does not issue another token or
extend the 24-hour window. A consent request with a new request ID and no existing
credential is a new flow, not a deduplicated person. A lost initial token can only
be recovered with its original private request ID while unexpired; never from
identity or browser fingerprinting. Rotating `JOURNEY_SECRET` can prevent that
recovery (`409`, `consent_secret_rotated`), while existing valid credentials retain
their original lifetime.

`POST /api/v1/reports` requires the unexpired journey cookie or header and accepts:

```json
{
  "report_id": "d6e66154-1349-4d4f-8c10-9b77e591fa96",
  "stage": "actual_audit",
  "outcome": "complete",
  "package_version": "0.10.2"
}
```

The UUID above is illustrative; generate a fresh lowercase UUID v4 for each new
report, and preserve it when retrying that same report. `stage` is `install`,
`demo`, `actual_audit` or `repair`. `outcome` is `complete`, `failed` or `skipped`;
`not_needed` is accepted only for `repair`. `package_version` is 1–32 characters
from letters, digits, `.`, `+`, `_` and `-`. Do not attach paths, logs, notes or
other fields. Reports can arrive in any stage order.

After confirmed storage, a new report returns `201` and an identical retry
returns `200`, including the report ID, stage, outcome,
`evidence: "voluntary_self_report"` and `independently_verified: false`.
Reusing a report ID for different content or another journey returns `409`
(`report_conflict`). A genuinely new attempt uses a new report ID.

Invalid input returns `400`, absent/expired consent `401`, cross-origin writes
`403`, oversized JSON `413` and non-JSON content `415`. Participation/report
limits return `429`. Storage failure or timeout returns `503`; storage may still
complete after a timeout, so retry the unchanged report with the **same ID**.
Do not interpret an uncertain response as either acceptance or definite loss.
Once the journey expires, subsequent submissions cannot renew it; a new consent
flow does not retroactively extend the prior reporting window.

## Authentication and endpoints

Send `Authorization: Bearer <read-only token>`. The deployment stores this secret
as `STATS_TOKEN`; it is separate from the operational probe credential. Do not put
tokens in URLs, command arguments, source control, logs or reports. The guide's
workflow credential does not grant statistics access.

| GET endpoint | Result |
| --- | --- |
| `/api/v1/health` | Observation health, freshness, watermarks and coverage limits |
| `/api/v1/stats/daily` | UTC daily request and self-report aggregates, with distinct record types |
| `/api/v1/stats/journeys` | UTC consent-cohort aggregates for reported audit stages |

Both statistics endpoints accept inclusive UTC dates `from=YYYY-MM-DD` and
`to=YYYY-MM-DD`, a page size `limit` of at most 100, and an opaque `cursor` from a
preceding response. Keep the date range and page size unchanged while paging.
Do not construct or interpret cursors.

The statistics response uses this envelope; the row below is illustrative, not
production evidence:

```json
{
  "schema_version": "skills-auditor-guide-stats/v1",
  "generated_at": "2026-11-20T02:00:00.000Z",
  "status": "healthy",
  "from": "2026-11-19",
  "to": "2026-11-20",
  "watermark": {
    "generation": "example-generation",
    "source_event_id": 42,
    "source_report_id": 7,
    "refreshed_at": "2026-11-20T02:00:00.000Z"
  },
  "rows": [],
  "next_cursor": null
}
```

`generated_at` is the response time, not a promise that the data is current.
`watermark.refreshed_at` is the successfully committed aggregate refresh time;
source IDs bound the records included. `generation` identifies that snapshot.
Counts exclude later records until a subsequent refresh. Empty `rows` can mean
zero observations in a healthy covered window; it does not repair stale or
unavailable coverage.

All pages in an export must have the same watermark. A refresh can invalidate a
cursor, returning HTTP `409` with `error: "snapshot_expired"`. Discard the partial
export and restart from the first page; never append pages from different
generations. A consumer should bound both pages and restarts, then fail explicitly
if it cannot obtain a consistent snapshot.

## Counts and cohorts

Daily request rows distinguish date, known route, stage, representation, method,
response status, user-agent hint, prefetch hint, content revision and traffic
scope. A `count` counts persisted HTTP observations, including separate refreshes
and HTTP retries. `HEAD` is not a body fetch. A next-hop response is not proof
that the destination was reached.

Use `record_type` to keep `http_request` counts separate from `self_report`
counts. Self-report rows additionally distinguish stage and outcome. Their count
is the number of accepted unique report identifiers, not HTTP submission attempts
or completed workflows.

Journey rows use the date of explicit consent as `cohort_date`, with content
revision, traffic scope and `first_actual_audit` (`yes`, `no` or `unknown`). A
workflow is a consenting attempt, not a verified unique person. It matures at its
absolute 24-hour expiry. The consent answer is a self-reported eligibility hint.

The API separately counts workflows reporting installation, demonstration,
actual-audit and repair completion. It exposes actual-audit report coverage and
completed-stage combinations rather than assuming every workflow follows a
linear funnel. A workflow can report several attempts; a completion count counts
it once for that stage. A report of `not_needed` for repair is not repair failure
or verified repair completion.

`completed_stage_mask` uses installation, demonstration, actual audit and repair
positions. `completed_stage_path` preserves the order of first reported
completions. Per-stage `*_completion_seconds_total` sums elapsed time from consent
to first reported completion; divide by the matching completed-workflow count
only when that count is positive. These measure reported progression and timing,
not independently timed task execution.

For experiment preparation, use `eligible_matured_journeys` as the proposed
denominator and the corresponding
`eligible_matured_actual_audit_reported_journeys` and
`eligible_matured_actual_audit_completed_journeys` as coverage and reported
completion counts. Analyze only the intended environment, traffic scope and
content revision. The difference between eligible workflows and reporters is
**unknown outcome**, not evidence that their audits failed.

Raw request ratios, reported outcome rates and independently observed task
results are different measures. Joining daily aggregates to OSS Traffic Ops by
date or route can show co-occurrence; it cannot establish person-level or
cross-site causation.

## Health and failure handling

Health checks are authenticated and do not become ordinary guide visits. Health
is based on successful hourly source checks, atomic aggregate refresh and count
reconciliation. `latest_event_at` is separately reported and can be null when
there have been no ordinary events.

| Status | Consumer behavior |
| --- | --- |
| `healthy` | Interpret counts within their stated scope and watermark |
| `stale` | Preserve the last observation and its age; do not present it as current |
| `unavailable` | Preserve the reason and missing values; do not substitute zero counts |

Two hours without a successful refresh is stale. A missing successful refresh,
inconsistent counts or invalid future refresh time is unavailable. Health uses
HTTP `503` for stale or unavailable observations, while retaining a structured
health body. A transport error, unauthorized request, malformed response or
unsupported schema is a failed export, not an empty data set.

The health envelope includes the refresh watermark, source and aggregate counts,
latest event time, retention execution time, a reason, and a coverage statement.
Capture failures are reported through operational diagnostics independent of
the event database. Business-table counts alone cannot establish how many
requests were lost before persistence. Keep the health envelope with every
downstream report and distinguish missing operational evidence from measured
zero failure.

## Standard-library consumer

The repository includes [guide-stats-client.py](../scripts/guide-stats-client.py).
It runs on Python 3.9+ without installing the CLI or third-party dependencies.
Provision the read-only secret into the consumer's `GUIDE_STATS_TOKEN` environment
variable through its normal secret management mechanism; do not paste it into
the command below.

```bash
python3 scripts/guide-stats-client.py health \
  --base-url https://skills-auditor-guide.me-lab.workers.dev

python3 scripts/guide-stats-client.py daily \
  --base-url https://skills-auditor-guide.me-lab.workers.dev \
  --from 2026-11-19 --to 2026-11-20

python3 scripts/guide-stats-client.py journeys \
  --base-url https://skills-auditor-guide.me-lab.workers.dev \
  --from 2026-11-19 --to 2026-11-20
```

Replace the example dates with the intended observation window. `--token-env`
selects a different environment variable name. The client refuses redirects so
credentials cannot be forwarded to another origin, accepts at most 100 pages by
default, and restarts one expired snapshot once after discarding partial rows.
It validates the versioned envelope and preserves nulls and health status.

Successful output is one JSON object with all rows from one snapshot and an
additional `page_count`. Exit `0` means a healthy export; exit `2` means stale,
unavailable or failed. Structured health information remains on stdout for a
stale/unavailable health response. Failed statistics exports emit no partial
JSON. A scheduled consumer should replace its previous export only on a complete
successful result, and retain explicit health/error metadata when refresh fails.

The client also adds `export_query` with `endpoint`, `from` and `to`. Downstream
analysis must preserve this scope: a healthy date absent from a complete export
can count as zero only when the exported query and historical coverage both
include that date. An export of a different window is missing evidence.

## Compatibility and retention

Consumers must reject an unsupported `schema_version` rather than silently
reinterpret counts. Additional fields may be ignored, but known status and
watermark semantics must be preserved. Breaking field or meaning changes require
a new versioned contract.

Raw events and reports retain 30 full UTC days plus the current partial day; daily aggregates are
retained for 13 months. Workflow credentials expire after 24 hours and are
cleaned within another 24 hours. The aggregates may therefore outlive the raw
evidence. The API does not export raw events, per-workflow credentials or local
audit artifacts. See the [guide measurement contract](install-guide.md) for the
consent and evidence boundaries.

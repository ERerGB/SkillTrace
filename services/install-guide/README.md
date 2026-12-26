# Installation guide service

Owned by Skills Auditor, independently deployable from its Python CLI. The service
serves `/guide` and `/guide.json`, records request facts and explicit next-hop
requests, and accepts voluntary reports for installation, demonstration, actual
audit and reviewed repair. It does not run commands or add CLI telemetry.

## Local verification

Requires Node 24+; use the checked-in package lock:

```sh
npm ci
npm test
npm run build
npm run preview
```

Preview binds `127.0.0.1:8789`, with isolated, in-memory D1 and clearly local fixture
keys. No production resources are bound. Stop it with Ctrl-C; data is discarded.
`PORT` can select another local port. Open `/guide` to exercise the actual forms.

Tests use Cloudflare's Vitest plugin and workerd with local D1. The pinned workerd
version is `1.20261118.1`; compatibility date is `2026-11-18`, the verified runtime
ceiling, rather than claiming tests cover newer runtime behavior. Tests cover
requests vs HEAD, explicit consent, CSRF, unknown paths/UA minimization, duplicate
and conflicting reports, consent response-loss recovery, expired credentials,
independent/matured probes, stage paths and durations, pagination generation
changes, unavailable/stale observations, retention across UTC boundaries,
monotonic atomic refreshes and failed/uncertain writes.

## Deployment contract

`deployment.json` describes the bundle, separate staging/production names,
bindings and hourly cron. `scripts/build.mjs` produces `dist/worker.js`, a single
ES module with no runtime package dependencies. Apply
the SQL migrations in filename order to this service's own empty D1 database; the test
suite applies the same migration. There are no changes to the legacy redirect DB.

Provision each environment independently. Supply `DB`, `ENVIRONMENT` and
`CONTENT_REVISION`; provision three distinct secrets: `STATS_TOKEN`,
`PROBE_TOKEN` and `JOURNEY_SECRET`. Secrets are neither bundled nor committed.
Use the authenticated Cloudflare API deployment workflow described in the
[deployment procedure](../../docs/install-guide-deployment.md). No production deployment occurs
in npm scripts or tests. Read-only consumers use the
[versioned API contract](../../docs/install-guide-api.md).

`STATS_TOKEN` reads aggregate APIs and health. `PROBE_TOKEN` can invoke the private
POST `/api/v1/probe` refresh and mark controlled public requests using
`X-Probe-Token`; it is never exposed in the webpage. `JOURNEY_SECRET` derives
24-hour credentials from secret, body-only consent retry IDs. Rotation preserves
existing credentials but may prevent recovery of a lost pre-rotation consent
response (`409 consent_secret_rotated`). Browser retries reuse IDs in session
storage only after explicit submission; cookie lifetime never renews on browsing.

The successful consent event is associated with the new journey. Earlier
requests are never backfilled. The API returns only aggregate statistics, never
journey IDs, tokens, retry keys or raw events. The consent retry key is private:
like a bearer credential, knowing it permits recovery during its lifetime.

## Measurement and failure boundaries

A fresh successful hourly refresh proves D1 read/write and count conservation
for the recorded source watermark. It does not prove that every edge request
arrived, every write was captured, or that the public URL was reachable. Publish
external reachability checks and structured capture-failure logs alongside it.
No organic visits is compatible with healthy capture. No successful refresh is
`unavailable`; two hours without a successful refresh is `stale`. Successful
manual probes use the same refresh transaction and do not invent visitor events.

The refresh transaction includes source-bounded aggregates, retention and a
monotonic watermark guard. Read pages share a generation; a superseded cursor
returns `409 snapshot_expired`. The consumer discards partial pages and starts
over. Raw observations retain 30 complete UTC days plus the current partial day.
Journey rows needed to interpret reports remain until their expiry is outside
that window. Credentials are removed at the first successful hourly refresh
after expiry. Daily aggregates retain 13 calendar months. Failed maintenance
remains visible through stale health and logs; retention cannot be guaranteed
while storage is unavailable.

Daily `self_report` rows count distinct submitted reports by stage/outcome;
HTTP attempts remain separate. Cohort rows count flows, not unique people.
`completed_stage_path` orders the first successful report per stage; ties use
stage name because no finer temporal order was observed. Duration sums measure
seconds from consent to the first reported completion, not verified work time.
Eligibility is an explicit user answer. Mature flows are at least 24 hours old;
a full UTC cohort day matures only at midnight two days after its start.

Guide content fails open when event capture fails. A capture timeout is labeled
`unknown` because the write may later succeed; structured late outcomes are
logged when request lifetime permits. Reports never acknowledge success before
their write and readback succeed; retry the same report ID after an uncertain
response. There is no durable delivery queue or claim of lossless capture.

The service caps new consented flows at 1,000 per UTC day and reports at 64 per
flow; identical retries still work at either limit. These are storage guards,
not proof against automated traffic or replacements for deployment-level cost
monitoring. UA labels are claims, not human/AI identity verification. Automatic
invocation logs are disabled; persistent traces are disabled because raw request
paths may contain private data. Only bounded structured application messages are
intended for persistence.

References: [Workers testing](https://developers.cloudflare.com/workers/testing/vitest-integration/configuration/),
[Web Crypto](https://developers.cloudflare.com/workers/runtime-apis/web-crypto/),
[D1 migrations](https://developers.cloudflare.com/d1/reference/migrations/).

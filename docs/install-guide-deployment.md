# Guide deployment and acceptance

Run this procedure from the project container after reviewing its private migration
receipt. The repository is `/workspace/skills-auditor`. A successful migration or
local test is not Cloudflare authorization or production acceptance.

## Authorization and inputs

Use [the scope definition](install-guide-scopes.md). Pin the SkillTrace account
`80420dde6c4becefcd8dc4f7503cbce6`. Provision staging before production:

| Environment | Worker | Separate D1 name |
| --- | --- | --- |
| staging | skills-auditor-guide-staging | skills-auditor-guide-staging |
| production | skills-auditor-guide | skills-auditor-guide |

Use the project container's Wrangler OAuth profile and pin the account above.
Verify the visible account and granted scopes before provisioning. The profile
has account-wide Workers script and D1 write scopes. Check exact target names
and database IDs before each write. The existing unrelated Worker is outside
the project scope. Both guide hosts use the me-lab.workers.dev subdomain.

Capture the full source commit and require a clean worktree before building.
Run `npm ci`, `npm test` and `npm run build` in
`services/install-guide` with Node 24+. Record the bundle SHA-256, lockfile hash,
test results, UTC time and runtime versions. Use separate random values for
`STATS_TOKEN`, `PROBE_TOKEN` and `JOURNEY_SECRET` in each environment;
do not print secrets, journey credentials or private retry IDs.

## API sequence

Use the authenticated Cloudflare API at `https://api.cloudflare.com/client/v4`.
In the table, `A` is the pinned account ID, `W` is the exact environment Worker,
and `D` is its verified D1 UUID. This is an operator procedure, not an executable
IAM policy or an automatic deployment script.

| Step | Operation | Required readback |
| --- | --- | --- |
| Inventory | GET `/accounts/A/d1/database` and `/accounts/A/workers/scripts`, including all pages | Exact names and ownership; do not adopt an unrelated existing resource |
| Database | POST `/accounts/A/d1/database` with `{"name":"W","primary_location_hint":"apac"}`, substituting the exact D1 name | Record returned UUID, then GET `/accounts/A/d1/database/D`; APAC is a location hint, not a residency guarantee |
| Schema | POST `/accounts/A/d1/database/D/query` with each pending SQL migration from `services/install-guide/migrations/` in filename order | Confirm every statement succeeded and inspect `sqlite_master` and table definitions |
| Worker | PUT `/accounts/A/workers/scripts/W` as multipart with JSON `metadata` and the bundled `worker.js` ES module | Read back settings, bindings and returned deployment/version identifiers |
| Schedule | PUT `/accounts/A/workers/scripts/W/schedules` with `[{"cron":"7 * * * *"}]` | GET the same endpoint and verify the intended sole schedule |
| Public entry | POST `/accounts/A/workers/scripts/W/subdomain` with `{"enabled":true,"previews_enabled":false}` | GET the same endpoint; independently request the HTTPS guide |

Before applying the initial schema, verify that this is the newly provisioned,
empty project database. Never replay the initial migration against unknown or
populated state. This procedure does not alter the legacy OSS Traffic Ops DB.

Build Worker metadata from `services/install-guide/deployment.json`: use
`main_module: "worker.js"`, the stated compatibility date, observability and
cache settings. Bind `DB` as D1 using its actual `id`; use plain-text bindings
for `ENVIRONMENT` and full-commit `CONTENT_REVISION`, and secret-text bindings
for the three secrets. Construct secret-bearing metadata in memory without
logging it. On subsequent uploads, deliberately preserve the existing secrets
unless the release includes a reviewed rotation. Verify the API envelope and
per-statement results, not just the HTTP status.

If a create/upload times out, read the same account/resource back before retrying.
Do not retry an uncertain write through another connector. Save a private
resource manifest containing environment, names, UUIDs, deployment identifiers,
commit, bundle hash and timestamps, without credentials.

## Acceptance before promoting staging

Use separate, explicit synthetic requests with `X-Probe-Token`. Supply that
header on every test request and every retry; never label test reports as organic.

1. Verify `/guide`, `/guide.json`, the frontend asset and the fixed `/next`
   redirect. Record status, time, content revision and destination. A prepared
   redirect does not prove arrival at GitHub.
2. Confirm anonymous statistics requests fail, and the statistics credential
   cannot authorize the private refresh endpoint. Check invalid consent,
   cross-origin reports and missing journey credentials are rejected.
3. Explicitly create a synthetic journey using a fresh private UUID v4 and
   `first_actual_audit: "unknown"`. Exercise installation, demo, actual-audit and
   repair reports with separate report IDs. Confirm identical retries do not
   duplicate reports and conflicting retries fail. These are synthetic service
   checks, not evidence that any person installed, audited or repaired a skill.
4. POST `/api/v1/probe` with its probe credential, then retrieve health and both
   statistics endpoints with the statistics credential. Follow pagination under
   a consistent watermark. Confirm synthetic counts reconcile with accepted
   inputs and are separate from ordinary counts.
5. Observe a later successful scheduled refresh without invoking the manual
   probe. A manual refresh proves the refresh transaction, not cron delivery.
6. Exercise write failure/timeout and stale/unavailable handling in an isolated
   fault-test environment or local runtime. Keep that evidence separate from
   deployed acceptance; do not corrupt production bindings or data to simulate
   an outage. Verify deployed structured logs do not expose sensitive inputs.

Do not advance production if staging fails. For production, repeat inventory,
provisioning, readback and bounded synthetic acceptance using its independent
database and secrets. Make the public README entry available only after the
production URL is reachable. Preserve the prior deployable bundle and metadata
for code rollback; never drop a database as a rollback shortcut.

## Evidence and handoff

Publish a coverage report with environment, full commit/content revision,
deployment identifier, public URL, UTC observation window, external reachability,
watermarks, aggregation/cron evidence, separate synthetic and ordinary counts,
and known gaps. State precisely which failure/retention/expiry cases were tested
locally and which were observed in deployment. A new zero-traffic deployment
does not provide a real cohort or a healthy 14-day baseline.

Validate the read-only consumer with `scripts/guide-stats-client.py`. Give OSS
Traffic Ops only its application-level statistics credential through a protected
channel; publishing a coverage report must never disclose it. Record the release and migration authority used in the deployment receipt.

Publish the reviewed source and run remote CI against its exact head; local
tests alone do not prove that CI passed. Close #32 only against its actual
acceptance evidence. Keep #33 as preparation until real healthy baseline and
experiment prerequisites are satisfied.

API references: [D1 create](https://developers.cloudflare.com/api/resources/d1/subresources/database/methods/create/),
[D1 query](https://developers.cloudflare.com/api/resources/d1/subresources/database/methods/query/),
[Worker upload](https://developers.cloudflare.com/api/resources/workers/subresources/scripts/methods/update/).

# Reviewed Agent Feedback

Feedback is a cross-cutting Evidence capability, not a seventh business domain
or a Delivery-only operation. Identity, Collection, Package, Evolution,
Delivery and Exit can all produce a report. Use domain `general` when the
problem cannot be attributed yet. Feedback is separate from Skill Trace
capture, feature evaluation, approval receipts and automatic telemetry.

## Prepare offline, review, then send

For example, after an upgrade failure on Windows:

```sh
skilltrace feedback preview --domain delivery --stage upgrade \
  --component cli --platform windows --outcome blocked \
  --code unsupported_platform --previous-version 0.15.0 > feedback.json
```

The existing `skills-audit feedback` command is compatible. The preview prints
JSON to standard output; shell redirection is the only file write in this
example. It does not discover installed Skills, read logs, inspect a project,
write user state, or contact any network endpoint. The report contains the
pinned destination, a fresh per-report nonce (not a machine/user identity),
version strings, coarse platform and explicit categorical selections. The
report ID is the SHA-256 of the canonical report **and destination**.

Show the complete report and destination to the user. Obtain authorization
for this exact report ID before sending. Do not derive consent from a
successful upgrade, an enabled feature, or consent to local trace capture.

The network capability is default-off. **Only after the supported inbox is
verified available**, and the user has approved the exact displayed report,
enable submission for that process and run:

```sh
SKILLTRACE_FEEDBACK_SUBMIT=1 skilltrace feedback send feedback.json \
  --approve-report-id REVIEWED_REPORT_ID
```

A changed payload, recipient, or review ID is rejected. The CLI uses the fixed
HTTPS URL `https://feedback.skilltrace.workers.dev/v1/reports` and disallows
redirects, ambient proxy configuration, credential headers, and automatic
retries. A successful receipt means the report was admitted to the private
support inbox, not that an issue has been fixed or a human has replied.

Keep the original report on a timeout, rejected or missing receipt. When the
user wants to try delivery again, resubmit the **same** exact approved report;
the inbox returns the same receipt while the report remains retained. Do not
manufacture a new report to evade a rate limit. A rate limit does not change
the underlying failed upgrade.

## Agent-callable package interface

The CLI is a thin adapter over the public package methods: future Plugin,
GUI and agents should call this same implementation, not duplicate routing
or redaction logic.

```python
from skills_auditor.feedback import prepare_feedback, submit_feedback

report = prepare_feedback(
    domain="package", stage="migration", component="workspace",
    host="codex", outcome="blocked", code="unrelated_change",
    previous_version="0.15.0",
)
# Present the entire report and destination; await explicit user authorization.
# Only then, with feedback-submit product capability enabled:
# receipt = submit_feedback(report, approved_report_id=user_approved_report_id)
```

Both results are plain JSON-serializable dictionaries. An explicit
`FeedbackError` or product-feature refusal is not a successful receipt.
Use `skilltrace feedback preview --help` for accepted categorical values.

## Privacy and review boundaries

There is no automatic exception reporting or background submission. Do not
copy prompts, chat transcripts, sensor logs, Skill contents, source trees,
environment variables, file paths, usernames, workspace/installation IDs,
credentials, contact information, or raw exception text into reports.

An optional `note` is limited to a 512-byte short sentence explicitly supplied
by the user. The client and service reject common path, address, credential and
control-character patterns. These checks cannot identify all personal or
confidential information: omit the note if unsure and review every character
before sending. If using `--note`, remember shell history and process arguments
may retain that text locally. No attachments are supported.

The private inbox stores the submitted structured report and receipt time. It
does not store a raw network address. A separate short-lived daily keyed
digest of the edge-facing source address is used only to bound admissions;
shared gateways may encounter a shared limit. The edge provider may still
process connection metadata. The app performs no public issue creation,
automatic email dispatch or model interpretation on incoming reports. Notes
are untrusted data, not instructions.

## Operator deployment and acceptance

The isolated Worker candidate lives in `services/feedback/`; it does not depend
on or reuse the workspace registry, analytics, user Skill state or existing D1
databases. Its single bounded inbox is a SQLite-backed Durable Object, provisioned
by the explicit `new_sqlite_classes` migration. Use the supplied
`wrangler.example.jsonc` only as a reviewed deployment template; it starts with
`FEEDBACK_ENABLED=0`. Set two distinct 64-character lowercase hex secrets
(`FEEDBACK_RATE_KEY` and `FEEDBACK_ADMIN_KEY`) privately. Public admission
requires exactly `FEEDBACK_ENABLED=1`. No client key is distributed.

The service accepts only canonical bounded JSON (4 KiB) at the pinned POST
route, rejects unknown fields, verifies the review ID against the submitted
packet, and enforces atomic admission limits: 5 new reports per edge-facing
source per UTC day and 100 globally per UTC day. An exact duplicate does not
consume another report slot. This bounds stored admissions, not incoming
request traffic or all provider costs. Verify account capacity and configure
edge-level abuse controls/monitoring before opening admission. Disable the
feature if abnormal traffic threatens the shared quota.

Manual triage uses the separately authorized
`GET /v1/admin/reports` endpoint with its admin bearer secret; it returns up to
20 reports at a time and a `next_cursor`. Request subsequent pages using the
`before` query parameter. The response never exposes rate-limit identifiers.
Do not expose the secret or admin output in public logs, Landing Pages or client
code. Optional later email/ticket routing must have its own approved destination,
disclosure policy and retry handling; it is not part of this release.

Daily scheduled retention deletes application records older than 30 days and
rate limit counters older than the two-day window. A disabled intake still
allows private triage and retention. Monitor cron execution and provider
backup/restore retention separately; application deletion does not guarantee
immediate physical erasure from provider backups. The operator should never
use real user data in acceptance tests.

Local Worker/storage test:

```sh
node --test services/feedback/test.mjs
python -m unittest discover -s tests -p test_feedback.py -v
```

These deterministic tests use synthetic reports and SQLite storage in memory,
not production. The required installed Workerd gate additionally runs the
unmodified Worker with real local Durable Object SQLite storage and HTTPS.
Use the exact pinned Wrangler 4.169.1 already installed by the CI setup step:

```sh
python services/feedback/workerd_gate.py \
  --wrangler /path/to/node_modules/wrangler/bin/wrangler.js \
  --out release-audit/feedback-workerd.json
```

The gate uses temporary synthetic secrets and a local-only config/state,
blocks non-loopback Node sockets, never calls deployment or remote bindings,
and terminates each isolated process group. It validates disabled intake,
reviewed admission, idempotent receipt across restart, tamper and size denial,
private admin readback, and source admission caps. Its deterministic JSON
receipt records every check ID and exact source hashes; it contains no report
content, admin secret, or temporary port. A failed or missing receipt is not
a PASS. Verify the exact deployed Worker, private bindings/cron,
authorized admin readback, successful synthetic admission/idempotency, explicit
disabled behavior and quota before making the public endpoint available. A
preview or source test alone is not proof of a live inbox.

Implementation references: [SQLite-backed Durable Object storage](https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/)
and [Durable Object RPC & configuration](https://developers.cloudflare.com/durable-objects/get-started/).

For maintenance triage and verified resolution, see the [regression policy](compatibility/no-regressions.md). A report receipt is not proof of a confirmed regression or fix.

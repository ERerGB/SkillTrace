# Release readiness report (complete before tagging)

Copy this template into the release review/PR. Attach the generated Markdown
and JSON migration receipts from the exact built wheel. A blank, failed,
unknown or skipped required row is BLOCKED, not PASS.

| Field | Evidence |
|---|---|
| Candidate version / commit / wheel SHA-256 | |
| Prior stable version and affected historical schema versions | |
| Affected installed host environments / paths | |
| Persisted data and migration impact (none, compatible, explicit conversion) | |
| Published upgrade / migration / recovery guide | |

| Gate | Required evidence | Result (PASS / BLOCKED / justified N/A) |
|---|---|---|
| Source, coverage and distribution | Same commit; build, checks, smoke and installed E2E links | |
| Previous releases | Official wheel or pinned source-build SHA-256; same venv/state, direct and sequential paths; all baseline results | |
| Historical records | Existing IDs, approvals, snapshots, logs/settings, actual selected bytes | |
| Local edits and unmanaged installations | No loss, no unintended adoption or overwrite | |
| Explicit conversion and recovery | Preview, approval, idempotency, rollback and interrupted/conflict paths if affected | |
| Quiescent backup and recovery | Exact historical bounded backup gate; copied authority refused, original objects and new portable approved enrollment verified; no downgrade claim | |
| Native host compatibility | Exact identity, host discovery, observed transport content and tool-result receipt for affected host; unobservable is UNVERIFIED | |
| Existing Cloudflare test groups | Relevant staging receipt, candidate hash and baseline restored; no production mutation | |
| Upgrade instructions | User-readable steps and unsupported cases; no forced reinstall of Skills | |
| Deprecations and migration | English/Chinese version-specific notes, old method status/replacement/sunset, user/Agent steps and verification/rollback; explicit none when applicable | |
| Release log scan | Zero blocking diagnostics; candidate test/build JSON receipts, no private logs | |
| Candidate documentation | Matching version, exact commit/wheel hash, release archive, and preview manifest/page readback | |
| Regression and intake review | Exact candidate regression ledger PASS_BOUNDED; authorized private Feedback/advisory inbox and public Issues reviewed by maintainer, no untriaged blocking cases; safe links and fixes verified, queue owner and notification delivery verification distinguished | |
| Dependency and security review | Exact wheel/sdist declarations; observed release dependency closures and complete public advisory query; private disclosure route currently verified enabled; no automatic private data collection | |
| Exact artifact provenance | Full retained release payload, exact successful main CI run/attempt and trusted manifest signature, original bytes verified before tagging; CI eligibility not owner approval | |
| Published verification | Exact downloaded release assets and live English/Chinese docs manifest/page readback; prior revision retained | |
| Remaining gaps | Diagnostic PASS is insufficient: release-readiness PASS, no required compatibility blocker, data loss or unverified migration path | |

Decision: PASS / BLOCKED. Reviewer, date, exact candidate SHA-256:

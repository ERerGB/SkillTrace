# SkillTrace contributor instructions

## Mandatory release migration audit

Before every release (including patch releases), use the exact candidate wheel
and run the migration audit in [docs/releasing.md](docs/releasing.md#historical-data-and-installation-migration-gate).
A clean install or a source-only test does not prove upgrade compatibility.

- Review all changed persisted schemas, IDs, source/installation layouts, state
  stores, approved snapshots, preferences, logs, routing and recovery contracts.
- Refresh the pinned baseline ledger to include the latest published stable
  release and every affected supported historical schema/installation path, including pinned
  source-only version commits when no release asset exists.
  Document any removed support explicitly; never silently drop a failed baseline.
- Seed the old installed wheel with synthetic, representative histories, upgrade
  the same environment in place, and verify preserved records and actual selected
  bytes. Where conversion is necessary, exercise preview/approval, conversion,
  repeated execution and recovery without overwriting unmanaged content.
- Hosted Catalog is deferred and default-off. Keep the legacy 0.13 directory gap
  visible as DEFERRED only when the actual candidate proves default-off denial,
  no network or mutations, preserved installed bytes/IDs and offline lifecycle.
  Re-enabling it requires fresh compatibility evidence; do not remove historical
  baselines or treat an opt-in 404 as fixed.
- Add cases for any new persisted state, historical formats, or native host
  layout touched in the release. Test interrupted transactions, conflicting IDs,
  local edits, ambiguous sources and active leases where affected. Treat missing
  evidence or an unsupported required migration as a release blocker.
- Preserve the existing production and user's installed environments; only
  isolated fixtures and explicitly approved staging operations are permitted.
  Never use private user records or silently activate hooks, rewrite IDs, or
  change native Skill paths as part of testing.
- Produce the generated JSON/Markdown migration audit plus the completed
  [release readiness report](docs/release-audit-template.md) for the exact
  candidate commit and wheel digest. Link CI and staging evidence.
  Require migration readiness PASS as well as diagnostic test PASS. Do not tag,
  publish or call a release ready until the required checks pass, all relevant
  migration paths have evidence, and the decision is recorded.

## Product Feature Flag maintenance

Use the single offline registry in `skills_auditor/features.py` and
`skills-audit feature-flags status`. Register every product rollout feature
there with a stable key, environment/provider mapping, compatibility default,
scope and a documented retirement/review condition. The current registry is:

| Product capability | Environment | Default |
| --- | --- | --- |
| Hosted Catalog | `SKILLTRACE_HOSTED_CATALOG` | OFF |
| Experimental Handbook Pilot | `SKILLTRACE_HANDBOOK_PILOT` | OFF |
| Legacy route/dedup writes | `SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES` | ON (compatibility pending use/migration review) |
| Skill Trace Plug-in capture capability | `SKILLTRACE_PLUGIN` | ON (preserve existing consented users) |

Use literal `0` / `1`; invalid values fail closed. No remote dependency or
telemetry. Separate product availability from user preferences, host Hook trust,
local permission, approval, transaction/lease locks and privacy boundaries.
A feature flag is never authorization. Do not put managed routing, existing
resource-scope protections or recovery requirements behind a disabling bypass.

Before a release touching flags, test each default, explicit off and on,
malformed values, absent configuration, previously installed versions,
existing preferences, history, no unintended writes/network, and recovery/
inspection of retained data. Test direct APIs and installed CLI/hook boundaries,
not just UI visibility. Keep product OFF from deleting data, mutating user
consent, changing host trust, disabling privacy checks or enabling other
features. Do not silently remove or change legacy compatibility defaults.
Review flags that have outlived their purpose and document any decision to
retire one. See [Feature Flag contract](docs/feature-flags.md).

## Roadmap graph maintenance

Use [ROADMAP.md](ROADMAP.md) and `docs/roadmap/registry.json` as the canonical
planning model. When creating, triaging, closing, or changing the scope of an
Issue, register or update exactly one primary node and its typed relationships.
Distinguish external user Features and product runtime infrastructure from
internal research, delivery/CI infrastructure, and risk/history. Keep discovery
research separate from product Features. Keep the four lifecycle states
(planned, implementing, released, withdrawn) separate from research state and
priority. A merged PR is not a published release; link evidence and scope.
Do not silently remove historical or deferred entries, force every node into a
value axis, or turn a non-hard association or CI gate into a runtime dependency.

Classify user-side shared product infrastructure separately from internal
delivery infrastructure and direct user Features. Record cross-value,
conditional management-at-scale benefits using `scales`, not direct value
support or a hard dependency (e.g. Collection across all three value axes).
Keep installed/version identity verification, internal deterministic delivery
checks and semantic effect evaluation separate.

For roadmap changes run `python scripts/roadmap.py check` and generate the
canvas with `python scripts/roadmap.py render --output /tmp/skilltrace-roadmap.html`.
Reconcile complete GitHub Issue coverage with an independently fetched snapshot
before presenting an updated overview; the registry is the source, not the HTML.

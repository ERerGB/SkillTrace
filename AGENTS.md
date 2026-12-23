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


## Mandatory release log and documentation gate

- Run the release log gate on isolated source, build, smoke, lifecycle E2E and
  historical migration test output. A zero exit code with a blocking warning,
  uncaught error or suspected credential is not PASS. Do not scan/upload private
  user runtime logs as release evidence. Investigate unexpected diagnostics,
  do not blanket-ignore warnings. Expected negative cases must be deterministic.
- Generate release documentation archive and manifest from the exact candidate
  commit and wheel. English/Chinese guide and release-index versions must agree.
  Validate the candidate documentation preview, then publish the same artifact
  and require public-site readback of its manifest, rendered page hashes and
  version/install commands before declaring the release complete.
- A docs signal, stale public site, missing preview/receipt, or semantic model
  answer is not release evidence. Affected runtime-native tests must establish
  deterministic identity, version and observed native/tool read receipts; model
  quality belongs in a separate repeated evaluation report.

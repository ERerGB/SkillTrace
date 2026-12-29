# SkillTrace contributor instructions

## Product value alignment — read before planning and execution

Read the [product values](docs/product-values.md) ([简体中文](docs/zh-CN/product-values.md))
before planning, research, design, implementation, evaluation or review. Use
the decision questions in that document in the existing Issue or work record
when choosing or materially changing scope. Current value centers on user
control of self-defined critical production steps. The first concrete problem
is carrying forward accepted work and exploring new possibilities across model
changes without prematurely sacrificing either. Read the candidate creator-facing
comparison canvas as a hypothesis, not an implementation or release mandate.
Final public wording remains under review.
Users define purpose, valuable elements and critical steps; actual end-user
evaluation, not our assumed ranking, establishes content value. Keep the
creator's approval of behavior changes distinct. Separate product value,
supporting capability, research, delivery governance and evidence; favor
the smallest meaningful case without unsupported scope expansion. Do not
treat technical or benchmark success as real satisfaction. These principles do not replace or
weaken the engineering, security, compatibility and release gates below.

## Agent maintenance lifecycle — retain completed engineering guarantees

Use the existing maintenance workflow, not a parallel release process. For
a change to any external behavior: (1) identify the affected historical
contract and Issue before editing; (2) choose the minimal implementation and
test scope; (3) run the applicable deterministic checks on exact artifacts;
(4) review regressions and unverified boundaries; (5) update the affected
release notes, migration guide and evidence; (6) keep the Issue, commit and
receipt linked. The [maintainer entry point](SKILL.md#maintainer-release-acceptance)
routes to the existing acceptance groups and release gate.

For each completed engineering Issue, preserve its verified guarantee in the
appropriate existing lifecycle location: this file holds mandatory policy,
the relevant Skill entry routes the maintainer to reusable execution
instructions, and CI holds enforceable checks. Link the single authoritative
contract/runner instead of copying it into multiple prompt files. A partial
milestone may add its verified sub-gate, but must not advertise the entire
Issue as complete. Record any explicit unsupported/deferred cases; do not
silently expand the supported host or method surface. Do not turn a
maintainer-only release check into a mandatory scan on ordinary user tasks.

## No-regressions and intake-to-fix lifecycle

Follow [the regression and Feedback-to-fix policy](docs/compatibility/no-regressions.md).
Compare exact supported old and failing workflows; keep reviewed security
corrections and deferred capabilities distinct from verified regressions.
Prioritize authorization, data integrity, recovery and unavailable workflows.
Preserve the original authorized private intake; do not auto-publish report
payloads or treat receipt/synthetic cases as user adoption or resolution.
Require exact candidate regression fixtures and reviewed ledger with no open
suspected/confirmed cases, and a separate maintainer review of private
Feedback/advisories and public Issues before tagging. Link a verified fix,
receipt and release note to the sanitized issue. Do not promise notification
delivery from an enabled private-report setting or restore unsafe behavior.

For changes to the experimental pinned-Git Collection detector, keep the
installed CLI default-OFF, exact source binding, no-fetch and stale-review
controls, and separate tree presence, selected blob readback and semantic
completeness. Missing objects or partial graph evidence must never be
promoted to runtime readiness. Multi-package graph reviews must bind the exact
observation and distinguish source locator claims, selected scope, full regular
blob readback, explicit active relations and prerequisite verification. Missing
required nodes, ambiguous versions or cycles cannot release their dependents.
Logical receipt reuse may retain only internally generated in-process evidence;
current Git object availability and the graph review must always be independently
re-verified. Keep cold comparison, generation/membership changes, both reverse
edge sets and the no-stale-release controls. Reuse counts are not saved reads.
See [the bounded contract](docs/feature-flags.md#pinned-git-collection-inspection-79-partial-experimental).
The fixed research corpus is separate from the deterministic product tests;
a partial product slice must not claim the whole #79 acceptance. Literal
baseDir inline references are root-anchored review candidates only; never treat
command text, fenced examples or runtime variable expansion as approval. Explicit
reviewed local relations must verify exact contained source bytes, forbid duplicates
and activate only from selected parents; they are not automatic detection.

For changes to legacy route or Claude project-inventory behavior, keep
the installed-wheel root Skill link archive regression and Claude hook
project-scope tests in the existing CLI smoke/E2E suite. Do not widen an
ambiguous routing or scan boundary to make a test pass. Preserve user
approval and capture settings. Native Claude plugin metadata validation,
installed deterministic hook execution, and actual native dispatch/inference
are distinct evidence scopes; report each honestly.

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
- Require the stable/candidate process-boundary audit row on both Linux and
  macOS before every release: cooperating old reader across candidate
  activation, competing old writer denial, actual process death before
  activation and after commit before receipt return, coherent idempotent
  recovery. The release summary independently rejects incomplete receipts.
  Extend this floor for changed migration state and supported host contracts.
- Produce the generated JSON/Markdown migration audit plus the completed
  [release readiness report](docs/release-audit-template.md) for the exact
  candidate commit and wheel digest. Link CI and staging evidence.
  Require migration readiness PASS as well as diagnostic test PASS. Do not tag,
  publish or call a release ready until the required checks pass, all relevant
  migration paths have evidence, and the decision is recorded.


The [versioned public contract](docs/compatibility/public-contract-v1.json) classifies
stable external identities, compatibility-reviewed interfaces, internal and
experimental surfaces separately from actual coverage. Update the contract
and its evidence on an approved interface change; never silently upgrade
an internal facade to a public SDK promise. Version-gate newer workspace
declarations by upgrading the reader; do not strip identity, dependencies,
discovery intent or approval data to force an old consumer to accept it.

Follow the [backup and recovery guide](docs/compatibility/upgrade-recovery.md)
for release and migration review. Exact historical installed-wheel tests must
verify the quiescent synthetic backup manifest, corrupt/missing/partial and
stale-image refusal, interrupted staging, copied-workspace authority refusal,
original-object recovery and fresh target recovery from reviewed portable
bytes. Preserve new user edits and never revive revoked grants. A byte-identical
directory copy does not recreate inode-bound workspace authority. No generic
production restore or old-binary downgrade is certified by this fixture gate;
use the existing recovery/rollback paths and fresh exact approval instead.

The historical wheel inventory in `docs/compatibility/pinned-wheel-inventory.json`
must reproduce from the exact pinned baseline wheels in CI. Regenerate it when
updating the baseline ledger. This is static discovery, not a claim that all
registered commands or schema behavior are compatible.
When adding a pinned release baseline, regenerate the historical CLI contract
inventory from exact installed parser receipts as well as the static wheel
inventory. Optional positional requiredness is normalized by semantics, not
the private argparse implementation. Preserve all other action values.

Use the existing Linux historical migration lane to rerun the installed
parser and bounded read-only behavior matrix on the exact candidate;
non-additive parser changes, mismatched behavior, or rejected historical
inputs need explicit review before release. The strict older-consumer
rejection of newer fields remains a separately tracked compatibility gap.

After each verified publication, pin the downloaded public wheel SHA-256 in
`docs/release-migration-baselines.json` on a new follow-up branch; require the
normal CI (including same-version replay). Do not alter the immutable release
tag or assets. Branch CI is the pre-tag gate; the release-published workflow
checks shipped bytes and live documentation after publication. Do not trigger a
duplicate tag-push migration run whose latest stable can race publication.

## Mandatory component and host support matrix

Use the [versioned component matrix](docs/compatibility/support-matrix.md) and
exact installed mixed-wrapper gate. Keep CLI wheel, standalone Skill source,
plugin version/source, host, OS/architecture and registry protocol independent.
Upgrade core first if hook capture is unsupported; zero hook exit is not proof
of capture. Verify the actual hook interpreter and resolved core (including
marketplace checkout override), not just the terminal CLI version, and both
consent/product gates; old wrapper plus old core may not recognize new
product flags. The isolated shipped-command probe is not native dispatch.
Never widen support from historical or different candidate
receipts, a wheel filename, synthetic hook evidence, or unverified outcomes.

The release contract CI generates candidate-bound EN/ZH support matrices from
per-OS installation/migration evidence, exact native transport, mixed wrapper
controls, and native Windows receipts when that bounded capability is present.
Retain these with release evidence; explicitly preserve unverified,
unsupported, deferred and experimental boundaries.

## Mandatory dependency and private disclosure gate

Follow the [security and dependency guide](docs/security.md) and
[private reporting policy](SECURITY.md). Every candidate records its exact
wheel/sdist declarations and actual observed CI dependency closures by
runtime/test/build profile. Preserve the historical declaration inventory;
never infer old resolved versions from today's installation. Query public
advisories for observed dependency versions only. Known findings, missing
or incomplete scan evidence, or a disabled/unverified private disclosure
channel block main attestation, preview and release acceptance. A clean
bounded scan is not a proof of safety; never use public Feedback for
embargoed vulnerability details or automatically submit reports.

## Mandatory exact release artifact and provenance gate

Use the [release provenance guide](docs/compatibility/release-provenance.md).
The release contract summary must retain the complete candidate payload and
its hash manifest from the same exact successful CI run. Main push CI must
attest that manifest before publication; branch hash evidence is not an
attestation. Preview, publish and verify the actual same payload, never a
rebuild or hand-edited readiness receipt. Verify the exact originating CI
attempt and trusted workflow signature before publication, then all live
assets and documentation after authorized publication. Missing or extra
assets, wrong identity or absent attestation/retained evidence block release.
The CI receipt is not owner approval or external staging/live evidence.

## Mandatory release log and documentation gate

- Run the release log gate on isolated source, build, smoke, lifecycle E2E and
  historical migration test output. A zero exit code with a blocking warning,
  uncaught error or suspected credential is not PASS. Do not scan/upload private
  user runtime logs as release evidence. Investigate unexpected diagnostics,
  do not blanket-ignore warnings. Expected negative cases must be deterministic.
- Document affected old public methods/commands in both version-specific release
  notes, distinguishing supported compatibility aliases, deprecated methods,
  removals and platform limits. Include replacement, sunset or explicitly
  no scheduled sunset, migration, verification and rollback. If none changed,
  say so. Required nonempty sections are enforced by the source docs gate.
- Generate release documentation archive and manifest from the exact candidate
  commit and wheel. English/Chinese guide and release-index versions must agree.
  Validate the candidate documentation preview, then publish the same artifact
  and require public-site readback of its manifest, rendered page hashes and
  version/install commands before declaring the release complete.
- A docs signal, stale public site, missing preview/receipt, or semantic model
  answer is not release evidence. Affected runtime-native tests must establish
  deterministic identity, version and observed native/tool read receipts; model
  quality belongs in a separate repeated evaluation report.

## Mandatory Branding Hard Gate

- Use SkillTrace for the public product name. The Python distribution, CLI,
  Skill/Plugin/marketplace identifiers, schema names, URL aliases and analytics
  keys remain stable; a rename requires separate migration evidence.
- In branch CI run the deterministic source check. Before publishing verify
  the exact candidate's generated docs preview; after publishing verify all
  rendered public document titles and the four public landing pages, including
  the actual copyable stable wheel URL, canonical repository, correct current
  license claims and social metadata.
- The production landing hosts must continue offering the previously published
  stable release until a new wheel is public. Stage the new landing artifact
  before release, promote the matched public version after publication, then
  require the live gate before marking the release complete. Do not silently
  alter an old tag or archived release artifact to make branding pass.
- Missing coverage or an unavailable site is BLOCKED, not PASS. Keep evidence
  in the existing release audit; use private previews without real user data.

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
| Feedback network submission | `SKILLTRACE_FEEDBACK_SUBMIT` | OFF (only after verified inbox readiness; exact report approval required) |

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

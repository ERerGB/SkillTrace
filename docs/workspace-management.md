# Skills across workspaces and environments

See [Grok Build integration](grok-environments.md) for explicit opt-in and the distinction
between a Grok model in Cursor, Grok Build CLI and Grok Bot's shared cloud computer.

`skills-audit workspace` manages a reviewed collection across local projects or
existing SSH connections. It is independent of Potology. Codex, Cursor CLI,
Claude Code and Grok Build use their native project Skill directories. Existing integration and
lifecycle v1 commands remain available; nothing adopts an old installation silently.

## Reuse scope: the Rule of Three

Keep project-specific Skills in their owning project's versioned source. A second
project's concrete need is a reason to inspect and explicitly adapt or deliver a
fixed version; it does not by itself justify extracting a generic Skill or adding
a centralized catalog. Each project retains its own SOP and authorization scope.

Consider a shared abstraction only after at least three independent, observed
requirements expose a stable common part. Repeated invocations of one Skill do
not count as independent requirements. The third requirement triggers a design
review, rather than automatic promotion: extract only the demonstrated common
behavior and keep project differences explicit. Record the examples in ordinary
planning evidence; no reuse counter or telemetry service is needed.

For `container-workspace-operations`, Magpie is the existing implementation and
Potology is the second requested use case. Generic extraction and a new central
catalog are deferred. The existing workspace bindings, fixed-version delivery
and reviewed installation workflow remain in scope; they do not require moving
Skill authorship into a central service.

Hosted Catalog is paused by default; see the [historical/opt-in catalog guide](workspace-catalog.md). Local workspace version management does not require hosting.

## Identity and storage

| Identity | Binding |
| --- | --- |
| Environment | Operator ID, explicit instance generation and target-local runtime fingerprint |
| Workspace | Environment, workspace ID, concrete path and directory device/inode |
| Agent platform | `codex`, `cursor`, `claude-code`, or explicitly selected `grok` |
| Installation | Workspace/platform/Skill mapping to a lifecycle installation ID |
| Release | Git commit or explicitly marked local snapshot, content/permission hashes and relative entrypoint |

The same path in two environments is never one installation. Fingerprints detect
accidental runtime replacement; they are not remote cryptographic attestation.
Replacing an instance requires explicit enrollment with a new state directory and
generation. Old grants are not transported to the replacement. Registered native
Skill roots must keep their enrolled canonical resolution inside the workspace;
later redirection blocks planning, application, verification and recovery. Internal
aliases are supported when they resolve to the physical root enrolled at setup.

Commit a [workspace declaration](../config/skills-auditor.workspace.example.json)
to each project. Its `sources` records contain source kind, pinned commit,
credential-free repository URL, package selection, required files, relative Skill
entrypoints and supported platforms. `baseline` selects source IDs; `overrides`
selects an explicit replacement entry or `null` to exclude one Skill. Different
versions should use different source IDs. Two baselines defining the same alias
block unless an override resolves it.

Source `root`, SSH alias, interpreter path, Potology tool/state paths, environment
bindings and workspace paths live in the private controller registry. Source
declarations take precedence over corresponding source-binding metadata. Older
binding-only configurations are supported, but should move portable source
metadata into the repository. No credential material belongs in either shared
declarations or release provenance.

Controller defaults to `$XDG_STATE_HOME/skills-auditor/workspaces` (otherwise
`~/.local/state/skills-auditor/workspaces`). A target has its own dedicated state
directory, disjoint from workspace and source trees. Controller plans, retained
releases and per-target results remain private. Target candidates, immutable
snapshots, local lifecycle grants, journals and registrations remain target-local.
Identical content is reused within that environment, across installations.

## Prepare local bindings

These explicit setup commands save private bindings and prepare empty native
directories. They do not activate a Skill. Example paths must be replaced with
existing directories; use a dedicated persistent state location.

```bash
skills-audit workspace environment add laptop --provider local \
  --generation laptop-v1 --state-dir /private/state/skills-auditor-node
skills-audit workspace source add baseline --root /sources/skills \
  --kind git --commit FULL_40_CHARACTER_COMMIT \
  --include skills --include scripts --include templates \
  --require-file scripts/check.py --require-file templates/report.md \
  --entry review=skills/review
skills-audit workspace register project-a --environment laptop \
  --path /work/project-a --declaration /work/project-a/skills-auditor.workspace.json
skills-audit workspace status
```

Use `--kind local` without `--commit` for an uncommitted snapshot. The plan labels
it `uncommitted_snapshot: true` and fixes its content hash. Editing the original
does not edit the active snapshot. A Git source is read directly from the pinned
object; dirty working-tree files, checkout hooks and filters do not enter it.
Git objects must already be available locally; this command does not fetch or
provision connectivity. Git submodules must be materialized and explicitly selected.

Select the complete dependency layout. For an entry `skills/review`, the whole
selected package is retained and the native link points inside its snapshot.
`../../scripts/check.py` therefore keeps its meaning. Declare external helper and
template files with `required_files`/`--require-file`; each must be present in the
selected fixed package. This is explicit dependency acceptance, not automatic
analysis of arbitrary code dependencies. Escaping, absolute, dangling and cyclic
links, malformed metadata and plugin packages block capture. Executable bits are
part of the content contract. Packets have a 64 MiB decoded payload bound and the
wire request is bounded separately; split large collections into smaller sources
and workspace plans.

## Review, apply and verify

```bash
skills-audit workspace plan project-a project-b --plan-out reviewed.json
skills-audit workspace apply reviewed.json --approve-plan-id REVIEWED_PLAN_ID
skills-audit workspace verify project-a project-b
```

The saved plan contains each target's environment/workspace generation, effective
selection, project exceptions, source hashes, before/after lifecycle versions,
migration scope and retained previous version. Planning may stage candidates and
persist verification evidence, but does not grant approval or change active links.
Any blocked target prevents applying that aggregate plan. Select an independent
healthy subset explicitly if it needs a separate review.

Apply rechecks controller bindings, declarations, source content, target directory
identity, environment generation, unchanged installations, lifecycle preconditions
and native discovery conflicts. It executes the saved child plans without
rediscovering the selection. Each target checks free space before candidate
staging and again before activation, reserving space for snapshots and evidence.
Capacity estimates count shared snapshot payloads once per validated content
identity, while reserving filesystem and transaction evidence space for each
installation. Capacity failure stops before installation changes on that target.
Other targets may already have completed; no cross-environment atomicity is promised.

User-level, project-level, parent repository and compatibility Skill roots are
checked for same-name entries, including nested packs and broken shadows. A
separate pointer to equal content is still an independently addressed installation
and requires an explicit migration decision. Native precedence never silently
chooses between different copies. Unsupported source/platform combinations block.
An entry discovered inside a selected, currently owned package is the same entry
as its selected flat alias only when both resolve to that exact immutable
directory. Independent user or project pointers still require migration, even
when they resolve to the same snapshot. This distinction also applies during
explicit recovery of a partial workspace transaction.
`status` includes unmanaged native entries as `legacy_installations`, explicitly
marked unverified and requiring migration review; inventory never adopts them.

`verify` checks managed hashes, authorization, the effective installation view,
native-root conflicts and actual file readability. Its `native_discovery` field
remains `unverified` unless explicit native inspection is requested. Grok Build
supports `verify --native grok` for native catalog and actual Skill reads;
filesystem checks alone do not establish that a running client reloaded its
catalog. Complete acceptance with a fresh target CLI session:

1. Discover the selected Skill through the native catalog or slash invocation.
2. Have the client actually read its `SKILL.md` and selected dependency file.
   Resolve the entrypoint's physical path before interpreting outer relative
   package references: native clients may display the logical installation link.
3. Execute the declared bounded, read-only operation and retain successful output.

Record the client version and environment with the result. Cursor acceptance is
for Cursor CLI, not the desktop GUI. Missing or older clients stay unaccepted;
they are never automatically installed, upgraded or logged in by workspace apply.
Existing hooks, plugin trust and authorization remain under their native owner.

## Existing SSH and optional Potology

Install the same reviewed SkillTrace package on the target, or configure
`--python-path` to a complete pinned copy. No bootstrap, credentials or VPN setup
is hidden in registration:

```bash
skills-audit workspace environment add buildbox --provider ssh \
  --connection existing-ssh-alias --generation buildbox-v1 \
  --state-dir /home/coder/.local/state/skills-auditor-node \
  --python python3 --python-path /opt/reviewed/skills-auditor
skills-audit workspace register remote-project --environment buildbox \
  --path /workspace/project --declaration /work/declarations/remote.workspace.json
```

A source can belong to an enrolled execution environment as well. After
registering a workspace on `buildbox` above, bind its package without resolving
its path on the controller:

```bash
skills-audit workspace source add remote-baseline --environment buildbox \
  --root /workspace/skills-package --kind local \
  --include skills --include templates --require-file templates/report.md \
  --entry review=skills/review
```

`--environment` selects the source owner; `--root` is an absolute path there.
The registered provider captures the package and checks that environment's
runtime generation. Plans retain the private owner binding and source hashes;
apply captures again before any target changes. A changed or unreachable source
blocks application. Sources without `--environment` retain controller-local
behavior. Portable release exports contain selected bytes and provenance, without
owner addresses, machine paths or grants, so recovery can proceed after the
original source is unavailable.

SSH uses the native alias and its owner-local credential references, strict host
checking, batch mode and no agent/port forwarding. A bounded JSON worker accepts
only workspace protocol operations, not arbitrary shell instructions. Authentication
prompts or missing dependencies are reported, not replaced with another identity.

`--provider potology` additionally requires `--potology-tools`, `--potology-state`,
`--potology-target` and `--pairing`. The adapter asks the existing `potology-env.py`
for status, SSH routes and a validated connection vector. The target generation
must match; the selected pairing must belong to an owner-executable direct route
to that target. Delegated routes require execution by their owner and do not become
implicit ProxyJump routes. No core module imports Potology or reads its credentials.

## Failure, rollback and replacement recovery

```bash
skills-audit workspace recover reviewed.json
skills-audit workspace recover reviewed.json --mode resume \
  --approve-plan-id REVIEWED_PLAN_ID
skills-audit workspace rollback reviewed.json --plan-out inverse.json
skills-audit workspace apply inverse.json --approve-plan-id INVERSE_PLAN_ID
```

Controller and targets journal intent before effects. A lost response is uncertain,
not a clean failure or an automatic retry. `recover` inspects target journals and
stable child transaction IDs before explicit resume. Completed children are checked
without repeating pointer changes. Missing target journal plus existing child
effects requires investigation. Resuming a partial operation is an explicit action;
ordinary `apply` refuses it. Resume checks native discovery conflicts again before
pending children advance, preserving already completed siblings and any foreign
entries. Offline targets remain unknown while completed target results remain recorded. Partial compensation can use the existing per-installation
lifecycle recovery; aggregate rollback requires completed deployment evidence.

Rollback generates a fresh inverse plan selecting retained versions or disabling
new installations. It requires fresh approval. It does not delete payloads or
restore an old grant, and a superseded old apply cannot overwrite current state.
Re-enabling an excluded Skill whose version also changed is deliberately blocked:
review re-enable of the retained version first, then plan the update.

For rebuild recovery, retain the selected source bytes separately:

```bash
skills-audit workspace export-release reviewed.json --out portable.release.json
skills-audit workspace plan replacement-project --release portable.release.json \
  --plan-out replacement.json
skills-audit workspace apply replacement.json --approve-plan-id NEW_PLAN_ID
```

Re-enroll the replacement environment/workspace first. Exported release envelopes
contain fixed package files and provenance, without machine paths, target links or
grants. They work after the original source path disappears. Fresh target planning
validates hashes and dependencies and issues new local approvals only on apply.
Repeat planning should report zero changes after successful activation.

Use the source-bearing plan for the exact reviewed version, not a later
routing switch plan (which does not carry a source release). A focused upgrade
may preserve an independently approved local Skill, an excluded Skill, or a
different retained version. Its captured live-source packet is not a portable
image of that mixed production selection. Export now refuses focused plans
with unaligned or inactive preserved entries (`workspace_release_selection`);
an aligned, active preserved set can still be exported. Do not bypass the
refusal by extracting the packet from the private registry. Retain the
original objects and reviewed releases, and prepare a separately reviewed
complete source declaration, including any local approved package, before
rebuilding another workspace. An automatic portable export of an arbitrary
mixed active selection remains unsupported.

## Legacy migration and deferred plugins

Keep readable legacy installations until the new entry passes acceptance. An
occupied unmanaged entry blocks normal deployment. A clean, same-target legacy
integration receipt can be supplied with
`plan --legacy-receipt ENVIRONMENT=CONTROLLER_RECEIPT_FILE` for explicit lifecycle
migration. It must still verify against the actual target and exact whole-package
layout; it is evidence, never a transported authorization. Mismatched old layouts
need a separately reviewed migration rather than copying a lone `SKILL.md`.

One original legacy receipt may cover several selected entries. Planning
validates the complete receipt; each migration child keeps that original evidence
and rechecks its exact old pointer, source hash and common dependencies before
its own effects. A completed sibling does not invalidate the remaining children.
An unrelated or changed selected entry still blocks; recovery uses the recorded
child transactions rather than inventing a replacement receipt.

Tracked links, including the existing Magpie repairs, require a repository migration
commit/PR that identifies affected paths and records native acceptance before old
entries retire. Workspace apply does not commit, edit unrelated roots or remove
foreign shadow entries. Keep the previous delivery and its rollback evidence until
that migration is reviewed. Capacity or connectivity blockers do not authorize
cleanup of unrelated container data.

Plugin conversion, cross-environment installation/activation, native login/hook
trust, context synchronization and telemetry aggregation are excluded. The future
design is tracked in [issue #23](https://github.com/ERerGB/SkillTrace/issues/23).
Skill Trace access evidence, reuse counts and outcome assessment remain distinct;
this feature does not centrally collect any of them.

### Cursor project discovery

A Cursor workspace installation keeps a verified read-only package snapshot under
`.cursor/skills/.skills-auditor-local/snapshots/`. The selected name links to the
entry inside that directory. This preserves package-relative resources and lets
Cursor list the Skill. An existing installation adopts this layout on its next
reviewed plan and apply, including when the package bytes are unchanged.

For a project using Cursor with the shared Codex root `.agents/skills`, set
`"cursor_shared_discovery": true` in its workspace declaration. Plan and apply
as usual. Disabling the Skill removes its visible link. The ignored cache retains
package versions locally for reuse. The environment's registry continues to own
version history and approvals. Verification checks both the retained original
and the active project copy.

## Reversible workspace Runtime routing (candidate #81)

For a workspace with an approved default and a reviewed routed version, you
can temporarily return to the previous configuration without unenrolling,
changing capture consent, or deleting a Skill. The initial scope is one
workspace, not the entire machine. Both configurations must contain the same
active installation IDs, target paths and native layouts; first install,
enable, disable, move, catalog subscription changes and mixed deployments
cannot be used as routing baselines.

Prepare and approve a normal **version-only update** in one workspace, then
explicitly bind its completed plan. Its verified before-state is the OFF
baseline; its approved after-state is ON. No new model selection is performed.

```sh
skills-audit workspace routing bind project-a routed.json --approve-plan-id ROUTED_PLAN_ID
skills-audit workspace routing status project-a
skills-audit workspace routing plan project-a off --plan-out off.json
skills-audit workspace apply off.json --approve-plan-id OFF_PLAN_ID
skills-audit workspace routing status project-a
skills-audit workspace routing plan project-a on --plan-out on.json
skills-audit workspace apply on.json --approve-plan-id ON_PLAN_ID
```

The UI can present a single toggle backed by preview and approval. Both
transitions choose exact retained versions, not current source files or latest
releases. Each transition uses the existing managed lifecycle verification,
approval and recoverable transaction. No cross-entry global atomicity is
claimed. Do not switch while a target host is using the workspace. Reopen a
fresh host session; the CLI cannot remove instructions already read by an
in-flight generation, and host caching is not controlled by the profile.
Status is derived from current verified entries, not a saved preference bit;
any unrecognized configuration is reported as unknown. A new approved explicit
update can supersede a profile, which then needs re-binding. A disallowed,
missing or damaged retained snapshot cannot silently be substituted.

This first milestone does not change capture, provide per-Skill overrides,
switch models, take over native/plugin distribution, or leave management
(#67). It is independent from #69 model-specific optimization.

### Runtime selector refresh and safe switching boundary

Expanded #81 tests identified a difference between an on-disk configuration
and an Agent's effective selection. An existing App Server client can retain
the absolute resolved path to the previous immutable snapshot. If the
installation pointer changes and the client uses that previous selection in the
next turn, the selected instructions and a reference read via the native path
can disagree. In the tested same-thread fixture, a catalog force reload
(`skills/list forceReload`) and reselecting the current path produced the
correct combined marker without starting a new thread. This is evidence for
that host/test configuration, not a guarantee that every client supports reload
or that previous context is erased.

A future App/companion toggle should have explicit pending/effective/unknown
states: resolve the current Agent/workspace and active-turn boundary; queue
changes until all relevant in-flight work is safe; apply the reviewed
configuration; refresh and reselect native discovery; independently verify the
effective selection before displaying enabled/disabled as confirmed. Where
refresh or idle detection is unavailable, expose the need for a fresh session
instead of claiming a hot switch. The current CLI alone does not intercept host
turns or enforce an idle lease: the deterministic in-flight test intentionally
demonstrates mixed reads when bypassing the documented safe boundary. No
automatic wait/refresh, per-Skill picker or character UI is included in #81's
first implementation.

### Cooperating reader leases (0.14.1)

The optional host-adapter guard keeps a target-local, durable reader record
before skill resolution. It protects **cooperating runtime turns and Workspace
writers**, not all desktop processes. The guard deliberately never expires a
reader solely due to time, an agent disconnect or controller restart: none of
these proves that its tools stopped. Lease IDs and pending plans are visible in
routing status to support explicit recovery by an operator.

A host integration uses this order:

1. Acquire before native discovery: `workspace routing turn-begin WORKSPACE
   --platform codex --turn-id UNIQUE_TURN_ID`. If the result is `pending`,
   do not start the turn. The acquired lease lists expected installation IDs,
   versions and actual resolved paths for that platform.
2. Refresh the host catalog and select the current entries. Confirm the full
   lease-specific `INSTALLATION_ID=ABSOLUTE_SKILL_MD_PATH` set via
   `workspace routing turn-confirm WORKSPACE --lease-id LEASE_ID --selected
   ID=PATH` (repeat for each entry). Refuse stale, missing, ambiguous or
   different paths; this is host-reported native discovery evidence, not
   intercepted model context.
3. Run, then release only after the turn **and all tools** are terminal using
   `workspace routing turn-end WORKSPACE --lease-id LEASE_ID`. A new turn
   always obtains a new lease. If a host cannot prove its terminal boundary,
   keep the lease and resolve it explicitly, never expire it automatically.

When a reviewed routing plan is applied while readers remain, the result is
`pending` instead of changing native pointers. Pending blocks new cooperating
readers and unrelated Workspace writers. After the final reader releases,
resume the exact plan with:

```sh
skills-audit workspace recover off.json --mode resume --approve-plan-id OFF_PLAN_ID
skills-audit workspace routing status project-a
```

A queued plan that has no target journal/effects can be cancelled by
`skills-audit workspace routing cancel project-a PENDING_NODE_PLAN_ID` using
the guard's pending ID from status. Cancelled approval cannot silently replay.
If a switch started, use the existing reviewed transaction recovery instead of
cancel. A partially executed switch keeps the guard until recovery completes.

Before reporting a switch effective for a host, re-resolve its current native
catalog and confirm the new lease. The CLI status describes verified installed
bytes and separately reports its reader/pending state. An idle verified
controller cannot establish whether a nonparticipating client has an in-flight
turn or cached prompt; such clients must be idle and use a fresh session. The
release includes the cooperating protocol and reference App Server test, **not
automatic interception of an arbitrary running Codex Desktop, a cross-root
inherited-scope lease, or the character UI**. Do not start a generation after
a pending or failed confirmation.

### Explicit model × thinking level profile replicas (0.14.3, #69)

In a Codex-only enrolled workspace, keep the same Skill logical and installation
identities while explicitly binding distinct retained, reviewed version sets to
exact host-reported model and reasoning-effort labels. A completed,
version-only workspace update is the approval source; the first update's
previous version set is the retained original. Later bindings extend the
history, not the original. A shared snapshot may be approved for multiple
profiles. Different profiles do not overwrite each other's historical
snapshots; a new revision of the same profile is appended.

```sh
# After reviewing and applying the existing workspace update:
skills-audit workspace routing bind-profile project-a update-a.json \
  --approve-plan-id UPDATE_A --model MODEL_A --effort low
# After separately reviewing/applying the second update:
skills-audit workspace routing bind-profile project-a update-b.json \
  --approve-plan-id UPDATE_B --model MODEL_A --effort medium
skills-audit workspace routing profile-plan project-a --model MODEL_A --effort low \
  --plan-out selection.json
skills-audit workspace apply selection.json --approve-plan-id SELECTION_PLAN_ID
skills-audit workspace routing status project-a
```

Choose a prior approved binding using `--revision COMPLETED_UPDATE_PLAN_ID`
on profile-plan and turn-begin. An unknown or missing exact model/effort does
not inherit an arbitrary model's copy. Use `--allow-default` on the plan and
turn-begin to explicitly choose the retained original for an unmatched,
nonempty exact profile, or `--use-default` to turn routing off deliberately
even for a known profile. Existing routing plan off restores the original;
generic routing plan on is ambiguous for a named profile set and refuses.
Do not infer aliases, latest provider revisions, or missing effort.

A cooperating host must acquire a lease with its reported profile before
discovery, refresh the native catalog, confirm both the actual reported model
and effort again along with exact selected paths, dispatch the turn, and
release after terminal tool/turn activity.

```sh
skills-audit workspace routing turn-begin project-a --platform codex --turn-id TURN \
  --model MODEL_A --effort low
skills-audit workspace routing turn-confirm project-a --lease-id LEASE \
  --model MODEL_A --effort low --selected INSTALL_ID=ABSOLUTE_SKILL_MD
skills-audit workspace routing turn-end project-a --lease-id LEASE
```

If the active set does not match, a new managed turn is refused until an exact
approved switch completes. Two incompatible profiles cannot mutate a shared
native pointer concurrently: the writer queues behind active leases and
new readers wait; after both readers end, resume the reviewed plan. Sessions
sharing a compatible set may coexist. Independent enrolled workspaces remain
isolated. An idempotent turn ID cannot be reused for another profile. The
cooperative guard is not global interception or automatic desktop host wiring,
and it does not guarantee that a provider alias identifies an immutable model
revision. Configuration is host-reported evidence, not provider attestation.
Separate per-session native roots/parallel incompatible sessions, optimization
and model selection are explicitly deferred.

Version 0.14.1's unlabelled pair remains supported; to migrate it, bind its
exact prior reviewed update first rather than replacing the baseline. This
first named-profile adapter rejects mixed-platform declarations and stale,
foreign, damaged or changed installation sets. Keep the existing explicit
approval and recovery flow. No native hosting or Collection is introduced.

## Leave one workspace and keep the native Skill

The supported first case is a local Codex-only workspace with a single original,
active standalone addition, including subsequent verified workspace updates.
Exit keeps only the currently approved installed version. Earlier versions
remain in history. Neither a retained predecessor nor newer source bytes can
replace the reviewed package. The controller and execution state
must be outside the project. Use the same private registry root throughout.
The example assumes the default registry. Store the review file privately.

```sh
skills-audit workspace status
skills-audit workspace leave example --keep-native --plan-out leave.json
# Inspect the host, workspace, Skill ID, version, actual links and package path.
skills-audit workspace apply leave.json --approve-plan-id FULL_LEAVE_PLAN_ID
skills-audit workspace status
```

The preview does not change enrollment or native paths. The command requires a
new output file. Use the full top-level plan ID shown during review. The nested
lifecycle step is bound to this handoff. Do not apply it separately.

The installed path stays at `.agents/skills/NAME`. Its link switches to a
complete, verified read-only package under `.agents/native-INSTALLATION_ID`
inside this project. This includes executable modes and in-package relative
resources. Keep that directory with the entry. Review copied files before
committing project changes. Absolute native links are local to this path.
A fresh filesystem reader can open it without the controller, managed store or
source. Native Agent loading and hook trust require separate host verification.

The membership record reports `left`. Its retained address and installation
history support explicit re-enrollment. Existing sync and reconnect plans do
not reactivate the retired installation. Sibling projects retain their own
entries. User files, existing native Skills, profiles and Trace preferences
are left alone. To stop capture separately use `skills-audit skill-trace disable`.

### Explicit return and interruption recovery

```sh
skills-audit workspace re-enroll example --plan-out return.json
skills-audit workspace apply return.json --approve-plan-id FULL_RETURN_PLAN_ID
skills-audit workspace recover return.json
skills-audit workspace recover return.json --mode resume --approve-plan-id FULL_RETURN_PLAN_ID
```

Return requires the same untouched native pointer, complete package and
retained version. It creates a new installation and grant for the same Skill
and version, retaining the independent copy. Review another fresh workspace
plan for subsequent changes. If the native copy was edited, keep it and
reconcile explicitly. The command will not overwrite it.

If interrupted, inspect the **original** plan with `workspace recover`. Resume
that same plan with its original approval. The journal records the pointer
step. Retry after a lost response returns the same receipt while it remains
current. An ambiguous or foreign staging directory is preserved for inspection.
The v1 registry, historical metadata and CLI remain readable without a bulk
migration. Older binaries cannot execute the new handoff plan. Use the new
binary for completion, recovery and re-enrollment. Finish recovery before
downgrading.

New leave previews show `grant_transition: revoke-before-switch`. Approval
authorizes permanent revocation of the old installation grant after the native
copy is verified and **before** the link changes. Both v1 authorization records
and the transaction's denial checkpoint are written together. An interruption
can leave the old link in place with its grant already revoked. Resume the
original transaction using the new CLI. Only an explicit re-enrollment can
grant access again. Old clients may still write failed attempts or report an
active link. They cannot finish an exit.

Regenerate unstarted leave previews from earlier drafts. Pending exits from
those drafts keep their original ordering. Do not use older clients during
that recovery as their checks may invalidate the grant before exit commits.
A changed or invalidated grant blocks recovery. A legacy registration or
an old active-set summary does not establish renewed ownership.

Remote or mixed installations, unknown activation histories, dependency
manifests, catalog membership, unsupported layouts, routing, active leases,
unknown owners, overlapping paths and discovery conflicts block handoff.
Disabling capture, leaving management and removing files are separate actions.

### Compare and leave a migrated native Skill

For one local project entry previously linked by Codex integration and then
explicitly migrated, compare the original against the **installed** package.
The live update source may already contain a third revision. It cannot select
the exit version. Run the first command, then choose one of the next two.

```sh
skills-audit workspace leave example --compare
skills-audit workspace leave example --restore-original --plan-out restore.json
skills-audit workspace leave example --keep-current --plan-out current.json
```

The comparison has no approval ID and selects nothing. It reports the host,
environment, workspace, target, discovery path, integration and migration
receipts, versions, directory identities, modes and file hashes. `changed_paths`
compares the two retained read-only trees. The separate observed inventory
shows the original writable modes. The historical digest covers child modes
and bytes. The root mode and inode are observed now and bound to the plan.

- `--restore-original` puts the verified link back at its original discovery
  path. It leaves the original physical files and their permissions intact.
  Keep that source available. Future user edits there affect the native Skill.
- `--keep-current` copies the complete active version into the project as
  described above. It leaves the original alone. After delivery neither the
  original nor the source of updates is required by the native copy.

Inspect the selected plan and apply **only that file** using
`skills-audit workspace apply FILE --approve-plan-id FULL_PLAN_ID`. The
installation receipt names the version that left management. The result
also reports the selected action, effective native entry and content hash.
The same recovery and grant revocation rules apply. Save plans privately
outside discovery and package directories.

If the receipt, location, physical files or permissions cannot be verified,
both choices stop. Preserve your edits and resolve the discrepancy separately.
No original is reconstructed from a normalized snapshot. Archived originals,
mixed selections and remote workspaces need separate review and are
unsupported here. Standalone additions still use `--keep-native`.

### Re-enroll the version you handed back

Keep the approved exit plan privately. For a migrated Skill, pass that exact
file to a separate return preview. Here `restore.json` is the approved exit
that restored the original. If you kept the installed package, use the
corresponding `current.json` instead.

```sh
skills-audit workspace re-enroll example --exit-plan restore.json --plan-out return.json
skills-audit workspace apply return.json --approve-plan-id FULL_RETURN_PLAN_ID
skills-audit workspace status
```

Check `migration_choice`, `native_entry`, `managed_entry` and `version_id`.
If the original was S1, the last managed package S2 and the source now S3,
restoring the original returns to S1. Keeping the installed package returns
to S2. The return plan shows the prior managed version as `exit_version_id`.
Source updates require another reviewed plan.

The return uses the verified retained package, preserves the native files
and creates a fresh installation and grant under the same Skill ID. It
requires the original, both retained versions, the exact native link, its
discovery parent and the selected complete package to remain verifiable.
A missing plan, replacement, edit, permission change or conflicting Skill
blocks adoption. Keep user edits and resolve discrepancies separately.
The old exit approval cannot authorize a return. Standalone returns keep
their existing command without `--exit-plan`.

Use the new CLI to inspect and resume the saved **return** plan after an
interruption. The return plan contains the exit evidence. An unrecognized
staging link is preserved for inspection. A completed historical receipt
cannot reactivate a superseded installation.

### Inspect an interrupted leave or return

Use the CLI that supports handoff inspection with the original registry and
the exact saved leave or return plan. Pause other writers. Keep the journal,
originals, retained packages and both directory entries in place.

```sh
skills-audit workspace status
skills-audit workspace verify example
skills-audit workspace recover return.json
```

During a handoff, status and verification report `incomplete` and exit 3.
Inspect `environments.<environment>.handoffs` and each verification target's
`results` for the current installation, version and authorization. On return,
the proposed installation has no grant yet. Ordinary planning stops before
source capture and writes no replacement plan. Check the transaction ID,
target and staging path. `needs_plan` requires the original plan for review.

`recover FILE` reads the journal and checks the plan against disk. Its
`status` describes the journal. Use `recovery.resolution` for the decision.

- `inspection_required` means a staging entry is occupied, unproven or
  replaced. Equal link text alone cannot prove ownership. Preserve the
  evidence and consult the workspace owner. Never run, move or remove an
  unknown entry based on its name.
- `blocked` means recovery cannot proceed on the available evidence. Check
  `reason`, `message` and `details` where present. Preserve changes, including
  edits to the original. Neither failure authorizes a new grant or plan.
- `resumable` means the original approval basis still matches. Only after
  reviewing the full ID and choice, use the command below. Resume rechecks
  the evidence under lock. For a leave, supply its own file and ID.
- `historical_receipt` records past completion. Check present membership and
  authorization separately. `not_started` has no journal to resume.

```sh
skills-audit workspace recover return.json --mode resume --approve-plan-id FULL_RETURN_PLAN_ID
```

Upgrade the CLI before inspection. Released v0.14.4 can report aggregate
`valid: true` for an uninstalled, individually invalid entry during return.
It cannot prove completion or resume this operation. Check the per-installation
result and grant with the newer CLI. Finish or resolve the interruption and
verify the intended membership before downgrading. An exit keeps its revoked
grant. Downgrading cannot restore it or authorize a return.

### Review a project with several Skills

To see which versions and native paths can be verified before leaving, run
the read-only eligibility check in a registered local Codex workspace.

```sh
skills-audit workspace --format text leave example --eligibility
```

The text summary precedes the JSON evidence. Omit `--format text` for JSON
alone. Inspect `entries` by `native_path` and scope. Names can repeat. For
example, a project might contain all three entries below.

| Entry | Individual choices | Evidence to review |
| --- | --- | --- |
| A migrated from V1 and updated to V2 | `keep-current` (V2) or `restore-original` (V1) | Active version, original entry, original status and both receipts. A newer source is not selected. |
| B installed separately | `keep-current` | Current installation, grant state and complete retained package. The existing single-Skill command calls this `--keep-native`. |
| C outside management or of unknown ownership | `leave-untouched` | The native path remains under the owner's control. A matching name or link cannot establish ownership. |

An empty choice list means the evidence is insufficient. Read `reasons`.
A changed or missing original blocks both migrated choices. An occupied
copy destination blocks keeping that copy. Same-name project, ancestor or
home entries can conflict without becoming selected. A redirected discovery
root, an overlapping workspace or an interrupted handoff needs separate
review. Unrecognized links and native plugin boundaries remain untouched.

Check `shared_with` for other references to the same retained package in
this local environment. Check `combination.dependencies` for declared Skill
edges and `combination.constraints` for shared paths, packages, unresolved
ownership and other restrictions. Undeclared runtime dependencies cannot be
inferred. This review describes the observed files and registry at inspection
time. It cannot reserve them.

**Combined exit is unavailable.** Individual choices convey no approval or
guarantee of safe execution together. This command creates no plan, grant,
receipt or recovery journal. It rejects `--plan-out` and cannot feed `apply`
or `recover`. For `incomplete`, return to the original handoff file with
`workspace recover FILE`. Preserve native edits, shared copies and Trace
history. Never chain individual exits to emulate a combined transaction.

### Why two individually available versions can conflict

The v1 dependency manifest can require a Skill UUID. A readable B1 and a
readable B2 with that UUID both satisfy that check. The manifest rejects
`version` and `active` fields. The eligibility report therefore holds both
ends of a declared dependency for review. It cannot certify version pairs.

The [selection regression](../tests/test_workspace_exit_selection.py) runs
with `python -m unittest tests.test_workspace_exit_selection` from the checkout.
It migrates A1 and B1, updates both and preserves a sibling using B1. Only
the test fixture binds a dependency to the digest of an entire frozen
package. The two B versions have identical `SKILL.md` files.

| Selected versions in the fixture | Result for the required dependency |
| --- | --- |
| A2 and B2 | A2 finds the exact B2 package. Optional and inactive pins do not block it. |
| A2 and B1, or A2 alone | A2 requires B2. A sibling's B1 cannot satisfy that requirement. |
| A1 and B1 | The retained A1 declaration requires B1. |
| A1 and B2 | A1 requires B1, even while the managed project runs A2. |

Both endpoints satisfy their respective requirements. A fresh host reading
between two independent pointer changes could see either conflicting pair.
Checking only the final versions cannot establish safe publication. Keep
combined execution disabled until the dependency contract and host visibility
during publication and recovery can both be verified.

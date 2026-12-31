# Internal business-domain contract

The six modules in [skills_auditor/domains](../skills_auditor/domains) expose
internal Python calls. A caller still needs the appropriate project owner
and existing permissions. None of these exports grants approval, proves
host invocation or establishes a public SDK.

## Which method should a caller use?

The six modules export 21 names including eight direct aliases, two
operation sets and one comparison type. Original import paths still work.

| Domain | Exported names and implementation | Existing caller and limits |
| --- | --- | --- |
| Identity | `observe_source_index` aliases `workspace.source_identity.source_index`. | `workspace identity index` reads pinned source evidence. `proposed_id` and `reviewed_relations` remain in the source module. No ownership grant. |
| Collection | `SelectedEntry`, `inspect_declared_dependencies` and `required_blockers` alias `workspace.dependencies.SelectedEntry`, `inspect` and `blockers`. | Workspace planning, rechecks, routing and exit review still use declared evidence. Opt-in `detect_git` and `preview_git_scope` read a pinned Git entry and explicit reviewed reference decisions; `preview_git_graph` observes explicitly pinned entries, separately checks regular package bytes, and orders verified reviewed dependencies; `CollectionVerificationSession` / `rebuild_git_collection` compare fresh reviewed source graphs with in-process logical receipt reuse only ([experimental boundary](feature-flags.md#pinned-git-collection-inspection-79-partial-experimental)). The graph/receipt APIs do not authenticate owners, infer complete scope, seal a graph, skip fresh source verification, materialize, install or execute. The separate experimental `prepare_git_handoff` adapter hands verified regular files to the existing Package transport validation and generates a Workspace declaration/release; Delivery still requires its own exact approval. `preview_native_handoff` prepares the selection and verifies existing native copied Skill directories without execution or managed installation. |
| Package | `capture_source_packet` aliases `workspace.sources.capture`. `inspect_artifact` and `verify_artifact` alias `lifecycle.snapshots.inspect_source` and `verify_snapshot`. `inspect_retained_protocol` validates the caller's selection and delegates to `Manager.protocol_relations`. | The controller and node capture standalone packets. The managed protocol CLI reads an exact retained version. A valid snapshot alone cannot establish the installation's authorization or current health. |
| Evolution | `compare_selection` returns `SelectionComparison` with `source_changed`, `entry_changed` and `unchanged`. | `Node.plan` compares reviewed source hashes and entrypoints. No edit merge, autonomous update, approved revision or plan is produced by this comparison. |
| Delivery | `read_cached_status` uses the existing lifecycle status reader. `read_workspace_status` aliases the workspace handoff inspector’s status reader. `OPERATIONS`, `plan`, `apply_reviewed`, `recover`, `verify` delegate managed work to `Manager.plan`, `apply`, `recover`, `verify`. | Lifecycle CLI and workspace node. Planning can observe damage. Verification can persist invalidation. Neither is a substitute for a package read. |
| Exit | `OPERATIONS` and `plan` restrict `Manager.plan` to `disable`, `archive`, `uninstall`. | CLI and node use the existing executor. Workspace handoff and retention have separate requirements. There is no combined exit approval or writer. |

Delivery planning covers `install`, `install-retained`, `migrate`, `update`,
`edit`, `enable`, `enable-from-source`, `move`, `rename` and `rollback`.
Renewal and revocation remain governance actions. Domain membership does
not make an operation available in every workspace or adapter.

## View installation status or verify now

To open a status page, use an explicit project root and installation ID.
These two callers use the same lifecycle status projection.

```sh
skills-audit lifecycle --project-root "$PROJECT" --format json status "$INSTALLATION"
```

```python
from skills_auditor.domains import delivery

status = delivery.read_cached_status(project_root, installation_id, max_age_seconds=300)
```

The reader opens the existing manager with `create=False` and closes it.
Constructing the default manager on an empty project would initialize state.
An unavailable repository gives an unverified context and the opening reason
such as `repository_missing`. An absent ID in an opened repository gives
`installation_unknown`. Neither case suggests that a Skill is safe to run.

Label the result **Cached observation**. Show `observed_at`, `freshness`,
`authorization_state` and `reason_codes`. At the same assessment time the
complete status object matches the CLI. The optional timezone-aware `now`
supports deterministic comparisons. A missing observation is unknown.
A previously valid active observation older than the policy warns (exit 4).
Revoked or invalidated authority blocks (exit 3). Even a fresh observation
(exit 0 for an active, approved installation) may predate a moved target.
Check workspace status separately for pending handoffs and recovery guidance.

**Verify now** is a separate user action. `lifecycle verify` and
`delivery.verify(manager, installation_id)` inspect the installed snapshot
and target, persist evidence and can invalidate authorization. Moving the
original source alone does not move a frozen installation. Opening a page
must never call verify, refresh preflight, renew a grant or resume a plan.

## Decide what to show during a workspace exit

An installation may still have a fresh observation after a leave transaction
starts. After staging, the same installation can report revoked authorization
and suggest renewal. A workspace view should ask for one recommendation
from the registered owner before displaying either action.

```python
from skills_auditor.domains import delivery
from skills_auditor.workspace.service import WorkspaceService

service = WorkspaceService(controller_root)
result = delivery.read_workspace_status(service, workspace, installation_id,
                                        saved_plan=original_plan_or_none)
```

Supply the original saved plan as decoded JSON, if available. The reader
never generates a replacement. It supports a single managed entry in a
registered local Codex workspace. Other scopes require review. It opens
existing state only, checks the workspace binding and installation mapping,
and rechecks the binding and database identity before returning.

| Resolution | Consumer behavior |
| --- | --- |
| `cached` | Show the installation's own `recommended_next_action`. An unrelated project's exit does not replace it. |
| `review` | Show only `next_step`. Preserve the files. A missing original plan, conflicting ownership, unproven stage or changed scope cannot establish recovery. |
| `review_recovery` | Show the matching transaction and phase. The existing exit inspector checked the exact original plan and current evidence. Ask the user to inspect recovery separately. This grants no approval and supplies no executable command. |
| `historical` | The installation left management. Its receipt does not establish current enrollment. |

The `cached` section contains the installation evidence without the CLI
schema tag or its competing recommendation. It is null when ownership
cannot be established. If denial already invalidated the projection,
`historical_observation` can retain the previous verification ID, timestamp
and grant ID when the completed verification still matches the pre-exit
installation. Never interpret that timestamp as a new observation.

This point-in-time read does not hold a lease. The existing workspace
recovery owner must recheck the original plan and approval at execution.
The CLI status payload and active verification behavior are unchanged.

## Read one frozen version

A user asking which resources a prior version declared needs the retained
entry even after a new version becomes active or the source moves. Use the
existing command with an explicit project and version.

```sh
skills-audit lifecycle --project-root "$PROJECT" --format json protocol "$VERSION" --resources codex
```

An independent Python consumer can make the same request. This is a
contract example for a future interface. No GUI is included.

```python
from skills_auditor.domains import package
from skills_auditor.lifecycle.engine import Manager

owner = Manager(project, create=False)
try:
    report = package.inspect_retained_protocol(owner, version_id, resources="codex")
finally:
    owner.repository.close()
```

Omit both selectors for generic Skill relationships. Use `claude_code=True`
for Claude Code frontmatter or `resources` for one of `codex`, `cursor`,
`dsh` and `grok-build`. A missing resource remains a `missing` observation
in the resource report. The inspector never runs the Skill.

| Evidence or request | Result |
| --- | --- |
| Valid version and selector | The same v1 JSON object as the managed CLI, including exact Skill ID, version ID and selected file. |
| String `"false"`, null boolean, unsupported host, conflicting selectors, absent owner or null version | The adapter raises `LifecycleError` with `invalid_arguments` before reading a package. Omitted `resources` defaults to `None`. The CLI retains its own parser diagnostics. |
| Missing version, contention or corrupt snapshot | Existing `record_missing`, `lock_contended` or `snapshot_corrupt` errors. No fallback to the active link or mutable source. |
| Malformed retained frontmatter | The adapter preserves the CLI's bounded `operation_failed` error. The legacy manager method still raises its original exception. |

The caller handles presentation. CLI errors include project navigation
context and exit status. Python callers consume the error code and details.
The manager still owns the registry lock, descriptor, store location,
version digest, whole snapshot, entrypoint and protocol parsing. The lock
implementation may create its coordination file if absent. No installation
verification, plan, grant, receipt, or activation is requested.

A business read can still need a writable filesystem. In a non-root Linux
control with V2 active, an initialized project returned V1 unchanged. A
writable copy at the same path without the registry lock created just that
lock and returned the same V1 report. With both file creation and writes to
existing files denied, the cold copy returned `lock_io_error`. Storage
access can also fail on open. Preserve permissions and report the error.
Never bypass the lock or substitute V2.

## Remaining surfaces and write authority

- `skills-audit protocol FILE` calls `protocol.inspect_document` or
  `protocol_resources.inspect_resources` on a supplied file. It has no
  retained version binding. `lifecycle inspect version` retrieves a historical
  record without verifying the package. Keep both distinct from the read above.
- `WorkspaceService.plan/apply/verify/rollback/recover` coordinates registered
  providers and target `Node` methods. The lifecycle manager owns managed
  effects, exact approval, locks, journal and receipt. `routing_node.plan`
  still calls `Manager.plan("rollback", ...)` directly. Profile selection
  and reader leases remain in `workspace.routing` and `routing_guard`.
- `WorkspaceService.leave_eligibility` and `handoff` retain their dedicated
  evidence checks. The handoff boundary uses `Manager.apply/recover` with
  checkpoints. Do not approximate leaving management by uninstalling.
  `plan_retention`, `apply_retention` and `recover_retention` own separate
  retention decisions. [Workspace controls](workspace-management.md) describe
  the supported single-Skill choices.
- `workspace.sources.source_spec/unpack/validate_tree/stage`,
  `lifecycle.snapshots.materialize/locked_store`, catalog
  `lint/encode/resolve/project_plan` and `WorkspaceService.export_release`
  remain specialized methods. There is no general package seal, import,
  export, native plugin installer or shared approval endpoint. Standalone
  capture still excludes native plugins. The hosted catalog stays gated.
- Unmanaged `sync` and `sync-discover` use `cli.apply_actions`. `route` and
  `dedup` use `apply_route` and `apply_dedup`. Reviewed integration uses
  `integration.apply_integration_plan` and its own receipt. These legacy
  writers have distinct guards and are not alternative managed executors.
- The [Skill Trace plugin](../plugins/skill-trace/skills/skill-trace/SKILL.md)
  uses `skill-trace check`, sensor audit and aggregation commands, plus
  explicitly scoped context and private resources. Its four Codex hooks use
  `sensor_hook.py` and the existing capability and consent checks. It has
  no package delivery or retained-protocol adapter. Native trust, Trace
  consent, private data and managed grants remain separate.

## Reproduce the contract checks

```sh
python -m unittest tests.test_domain_read_contract tests.test_domain_retained_protocol \
  tests.test_domain_evolution tests.test_domain_delivery tests.test_domain_exit tests.test_workspace_handoff
```

The [retained read tests](../tests/test_domain_retained_protocol.py) compare
the actual CLI handler and a separate caller, preserve the physical project
and state database, and exercise missing, malformed, locked and damaged
evidence. These deterministic checks do not assess model behavior.

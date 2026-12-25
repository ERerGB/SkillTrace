# Evolution proposal inputs and approval boundaries

A user comparing an installed Skill with a proposed revision needs to know what
will change, which local edits are at risk, and which workspace would be affected.
This maps existing operations at the [phase 1 boundary](business-domain-contract.md).
It adds no command, plan schema, migration, or writer.

## Read the basis for a proposal

| User question | Existing evidence | Limit |
| --- | --- | --- |
| Which workspace and installation am I comparing? | [Registry.read](../skills_auditor/workspace/registry.py) for the environment and workspace binding. [Manager](../skills_auditor/lifecycle/engine.py) with `create=False` for the installation, Skill, and retained version records. | Keep the environment generation, installation ID, revision, target, entrypoint, Skill ID, version, profile and authorization distinct. A name, path or hash cannot establish ownership. Stop on missing or ambiguous evidence. |
| Which revision and bytes are involved? | [Identity](../skills_auditor/domains/identity.py) for pinned source identity. [Package](../skills_auditor/domains/package.py) for `verify_artifact` of the retained snapshot and `inspect_artifact` of the candidate. | Compare `source_tree_sha256` only on equivalent selections. Preserve the native plugin exclusion and registered provider boundary. A verified artifact says nothing about current host discovery. |
| Can the selected entries be used together? | [Collection](../skills_auditor/domains/collection.py) for selected entries, declared dependencies and required blockers. [read_status](../skills_auditor/lifecycle/status.py) for cached observations. | Report stale, missing, blocked and unknown observations explicitly. No dependency inference or implicit refresh. |
| Will I lose edits? | Compare the original adopted basis, the user's current content and the proposed revision separately. Retain evidence for conflicts and unchanged files. | When the original basis or current edits cannot be established, leave the comparison unresolved. No automatic overwrite, grant, profile change or Trace consent change. |

The last row is a requirement for [customization carry-forward](https://github.com/ERerGB/SkillTrace/issues/68).
The tests below establish read and approval boundaries only. They do not implement
a three-way merge. A comparison may explain deltas, blockers and unknowns. It
cannot authorize a write or substitute a newer revision for the one reviewed.

## Where effects start

- [WorkspaceService.plan](../skills_auditor/workspace/service.py) with
  `preview=True` omits the executable plan ID. [Node.plan](../skills_auditor/workspace/node.py)
  can stage bytes and initialize managed state. Preview is unsuitable for a
  strictly read-only comparison. Lifecycle planning and verification can also
  record invalidation when they observe damage.
- Delivery retains the exact reviewed plan and existing controller → provider →
  node → lifecycle path. The controller checks the registry digest and reviewed
  declaration. An ordinary deployment may tolerate one new unreferenced local
  environment only when removing that entry and one revision reproduces the
  original registry digest. The new state directory must be an absent leaf
  below an existing directory. Both lexical and resolved paths must be
  disjoint from existing roots. The exception requires known local bindings
  and at most 32 environments in a registry of at most 1 MiB. Other
  changes require a new plan. The registry lock covers dispatch and resume.
  The per-installation control covers a different installation in one store.
- Under the lifecycle locks, `Manager.apply` checks the approval and transaction,
  then admission checks compare the installation revision and prior state,
  target and candidate before persisting new intent. A completed retry checks
  current health before returning the original receipt. Interrupted work uses
  explicit recovery. A historical receipt alone cannot authorize a new effect.
- The [legacy sync guard](../skills_auditor/lifecycle/guards.py) still rejects
  replacement of a recognized managed target. This check cannot classify every
  unknown path. Never fall back to a legacy write on missing managed evidence.

## Reproducible controls

Run from the repository root with the normal test dependencies installed.

```sh
python -m unittest discover -s tests -p '*evolution*.py' -v
```

[Lifecycle tests](../tests/test_evolution_authority.py) use synthetic installations
A and B sharing immutable S1. Reinstalling A at the same target with the same
parent inode, Skill ID, version and link gives A a new installation ID. The old
S1 → S2 plan fails while absent and after reinstall. A fresh plan needs its own
approval. Returning to S1 via rollback also fences the old plan within the same
installation. A lost response replays its receipt only while current. Changing
B independently leaves A's reviewed update usable.

[Workspace tests](../tests/test_workspace_evolution_basis.py) cover preview,
rejected rebinding and deselection followed by reactivation. When the reviewed
declaration, registry digest, source and path match again, the target still
rejects the old update. Resume reports an unknown target with `workspace_stale`.
A controller journal can record the failed attempt. The checks compare managed
records, active pointers, sibling content and local notes separately.

**Earlier synthetic Exit control.** Repeating an identical registration can reuse the binding.
Deselection and uninstall both remove a managed pointer. Neither demonstrates
[explicit keep-native exit and re-enrollment](https://github.com/ERerGB/SkillTrace/issues/67).
The [local keep-native path](workspace-management.md#leave-one-workspace-and-keep-the-native-skill) now covers one original addition with an explicit enrollment fence. Mixed selections and live Agent acceptance remain open. Preserve the separate
[lost-response contract](https://github.com/ERerGB/SkillTrace/issues/66).

Keep the exact-wheel mixed-reader and process-interruption gates for every
product candidate. For [#62](https://github.com/ERerGB/SkillTrace/issues/62),
score the existing successful journeys and the changed user requirement on
matched staging runs. Keep model and effort fixed, use independent run IDs and
temporary homes, and retain each trace, reply and workspace diff before cleanup.
Report per-task pass counts, missing evidence and path distributions separately
from these deterministic controls.

## Public Python comparison

[compare_selection](../skills_auditor/domains/evolution.py) compares two source
tree hashes and the selected entrypoint for one already identified Skill. The
workspace planner consumes the same comparison. An unchanged result still
requires the existing installation verification and layout checks. A changed
result is a proposal input only. No target path, grant, plan or approval is
produced.

## Managed Python entry points

- [Delivery](../skills_auditor/domains/delivery.py) offers `plan` for installation,
  update, enable, rollback and the other listed delivery operations. The owner
  is an explicitly scoped lifecycle Manager. Its `verify` operation can record
  damage. Workspace and profile changes must still enter through their controller
  for provider binding, declarations, reader leases and journal coordination.
- [Exit](../skills_auditor/domains/exit.py) offers `plan` for disable, archive
  and uninstall. It rejects unsupported detach, keep-native and retirement
  requests before reaching the owner. Renewal and revocation remain separate.
- Both use `delivery.apply_reviewed` and `delivery.recover`. Pass the exact
  approved plan ID and retain the transaction ID for recovery. The same
  lifecycle owner enforces admission and creates the receipt. The CLI keeps
  its existing commands and persisted formats.

The native handoff control in the lifecycle tests uses a **fixture-only** copy
and rename. A real uninstall removes the pointer. The fixture puts the saved
directory at that path. The real owner rejects the stale update and refuses
to overwrite the occupied directory. Only after the fixture moves the native
copy aside can a new installation reuse S1 and accept a newly approved update.
This exercises the safety checks without claiming a product detach operation.

## Mixed-version deployment approval

The single independent registration exception intentionally covers existing
sealed v1 deployment plans. Reconstructing the exact previous registry including
its revision proves that the only extra row is an unreferenced, uninitialized
local environment. The reviewed selection and destinations remain fixed. A new
executor accepts either producer's plan under these conditions. The older
executor rejects either producer's plan after any registry change. This
asymmetry preserves the old document format and never selects a new workspace.
Unknown plan shapes use exact registry matching.

[Publication tests](../tests/test_workspace_writer_membership.py) distinguish a
same-name entry in a sibling project from a new occupant at the reviewed target
after staging. The latter blocks replacement and resume even if comparing just
the registry would still pass. A failed attempt may leave recovery evidence
and a staged pointer. It creates no installation, grant or completed receipt.

# Safe upgrade, backup and recovery

Scope: [#112](https://github.com/ERerGB/SkillTrace/issues/112), historical 0.12.0 onward. The existing exact-wheel migration audit verifies direct and sequential upgrades, process interruption and bounded recovery. This guide is **not** a general production restore command or an automatic downgrade guarantee.

## Before an upgrade

1. **Identify the actual owner and scope.** Record the installed CLI version, exact wheel digest, standalone Skill source, plugin version, registry path, node generation and native workspace path. Use the [support matrix](support-matrix.md). Do not assume the terminal CLI is the core loaded by a hook.
2. **Quiesce and inspect.** Stop or wait for cooperating agents, writers, syncs and automatic activation. Inspect recorded pending plans and journals; do not start a replacement or downgrade during a transaction, active reader lease, or unresolved recovery. An unavailable host is unknown, not clean. If the prior reviewed plan is available, inspect using the existing recovery command.
3. **Preserve the originals.** Retain the exact prior wheel, declared source revision and the original physical workspace, controller registry (default location documented in [workspace management](../workspace-management.md)), target-local node state, approved package snapshots, native link text, local user modifications, private configured files, receipts and Trace preference/history. Inventory the explicit roots; do not copy a whole home directory indiscriminately. Keep backups separate from native discovery roots and with owner-only access, adequate space, appropriate encryption, and a content/permissions/link manifest. Do not follow native symlinks out of the selected roots. SQLite database, WAL and state must be captured consistently after quiescence. A file copy alone is not coherent if other processes can write.
4. **Export reviewed package bytes separately.** This produces a portable recovery input without transporting grants, runtime bindings, machine-specific links or credentials. Keep it private and do not overwrite older reviewed versions.

```bash
skills-audit --version
skills-audit workspace --registry-root ROOT status
skills-audit workspace --registry-root ROOT recover REVIEWED_PLAN.json --mode inspect
skills-audit workspace --registry-root ROOT export-release REVIEWED_PLAN.json --out PORTABLE_RELEASE.json
```

Use real operator-owned paths and an existing reviewed plan, not literal placeholder values. Not every installation has a workspace plan. An unavailable host or missing verified release bytes is a stop condition; do not manufacture source content. Do not transfer account credentials, host hook trust, private resource files or approvals to a different environment merely to restore a package.

## Recovery decision

| Observed condition | Action |
|---|---|
| Upgrade not committed; original objects intact; no interrupted operation | Keep them, inspect the exact installed candidate and receipts. A package-only reinstall is distinct from state replacement. |
| In-flight or partially applied plan | Preserve the original plan/journal and use reviewed explicit recovery. Do not issue a new plan or downgrade until outcome is known. |
| Active version needs rollback | Generate an inverse plan against retained reviewed versions, approve the exact new plan ID, then apply and verify. Never restore a revoked grant. |
| Original workspace directory was replaced or copied | Even identical bytes do not establish the original device/inode authority. Retain the image for passive inspection; use a fresh target and reviewed release, not copied active state. |
| Backup is missing, corrupt, partial, newer live edits are present, or identity is uncertain | Stop before changing the target. Preserve both sides, compare manifests, recover verified packages or use a newly reviewed plan. |
| Candidate introduced fields or state unknown to older CLI | Do not run that old CLI against newer live state. A previous wheel installed without error is not proof of backward state compatibility. Use the compatible reader and [directional contract](README.md). |

A backup image may contain old grants, but is not current authority. The product binds workspace identity to the actual path and device/inode; a new directory at the same path can legitimately be refused with `workspace_replaced`. Do not edit registration identities, replay approvals, delete journals or bypass the guard. If the exact original filesystem objects remain available, keep them as the existing workspace; never assume a byte copy recreates that identity.

## Fresh recovery using a retained release

After explicitly enrolling a replacement environment/workspace and restoring only reviewed user-owned source/content to an appropriate unbound directory, plan and approve the exact retained package for that new target. The old controller plan and old target receipt are evidence, not permission for the replacement. Use [workspace setup](../workspace-management.md) for the replacement.

```bash
skills-audit workspace --registry-root ROOT plan replacement-project --release PORTABLE_RELEASE.json --plan-out replacement.json
skills-audit workspace --registry-root ROOT apply replacement.json --approve-plan-id NEW_PLAN_ID
skills-audit workspace --registry-root ROOT verify replacement-project
```

For a mixed focused update ([#136](https://github.com/ERerGB/SkillTrace/issues/136)), the live source release can differ from the preserved installed version. An export that reports `workspace_release_selection` is not a failure to restore bytes: it prevents exporting the wrong selection. Keep the original reviewed objects and prepare a complete, explicitly reviewed declaration that includes the preserved version. Do not use an otherwise valid upstream release as a substitute for a user-approved local variant.

Verify installation/version identities, selected Skill and required reference bytes, and absence of unintended writes to original or sibling projects. New target installation identities and explicit approvals are expected. A portable release is not a complete user-data backup: independently retain and restore personal/unmanaged content, local private resources and reviewed configuration without transferring old credentials or host trust. Reconnect resources under the new owner and verify access separately.

## Deterministic release evidence

The existing migration job uses exact pinned wheels and a disposable synthetic registry, node state, home and native links. It verifies owner/mode/content/link manifests, refusal of missing/partial/corrupt images, interrupted same-filesystem staging with original-object recovery, copied-directory authority refusal, actual historical CLI verification on original objects, stale-image refusal after candidate changes, and fresh portable recovery with new approval and identities. The fixture is not a production restore utility. The process-boundary gate separately tests cooperating readers/writers and journal checkpoint process death. No general live multi-root atomic restore, hard power-loss survival, native GUI parity, cross-OS physical state transplant or old-binary downgrade of newer state is certified. Evidence is synthetic and excludes actual user data.

The release summary independently requires the bounded backup gate in every direct (or same-version) historical row and the oldest sequential route. See [release process](../releasing.md#historical-data-and-installation-migration-gate).

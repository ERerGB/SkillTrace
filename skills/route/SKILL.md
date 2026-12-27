---
name: skills-auditor-route
description: >
  Skills Auditor cycle 3 — plan-first Select-One routing per platform. Writes JSON traces under
  ~/.skills-auditor/traces/ and applies only with explicit authorization.
---

# Route differing Skill variants

Run `skills-audit skill-trace check`; disabled capture is normal. Report an enabled capture gap once and continue. Do not change capture or hook trust incidentally.

Use `skills-audit route --platform HOST --skills-dir ROOT --strategy archive` to plan selection among same-name variants. Scope to the actual host and inspect its inferred classification before application. The route model is DISCOVERED → CLASSIFIED → ROUTED → RESOLVED.

Dry-run writes JSON traces (default `~/.skills-auditor/traces/`); pass `--trace-dir DIR` for an isolated record. It does not change Skill bodies. `archive` retains superseded entries as `SKILL.md.archived-TIMESTAMP`; `keep` retains them in place. `delete` is destructive and requires explicit deletion authorization, not merely general apply consent.

When an archive or deletion would remove the direct `SKILL.md` exposed through a
root directory symlink, the preview shows that exact symlink and its proposed
selected directory. Apply atomically repoints only those active aliases in a
shared visible pack **before** removing the old Skill entry. Existing archives
retain their original bytes; unrelated symlinks and resources are untouched.
Ambiguous, indirect, overlapping, cross-pack or cross-root routes, changed
aliases/Skill bytes and recognized managed ownership refuse mutation instead of
guessing. This safeguard inspects the supplied roots, not every host on the
machine, and is not a workspace-wide crash-recovery transaction. Already inactive
aliases are reported by `audit` (a bundle link may intentionally have no direct
`SKILL.md`); review the intended source and use separately authorized explicit
sync/repair, never guess a replacement from a matching name.

Apply only a reviewed, authorized scope with `--apply`; do not bypass an existing managed owner. Inspect partial results after any failure. Run [trace QA](../traces/SKILL.md) and check actual host discovery before claiming one active route. Preserve trace files as evidence; unresolved selection stays unresolved. [Parent](../../SKILL.md).


## Product capability guard

Check `skills-audit feature-flags status` before mutation.
`SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES=0` blocks all legacy route/dedup
writes, including direct apply. Read-only previews remain available; an
off-state route preview does not write traces. Never re-enable to bypass a
refusal or touch managed installations. The default remains compatible
until historical user migration has been reviewed. Same-name SKILL.md hashes
do not prove logical Skill or whole-package equivalence. Prefer explicit
source identity and managed lifecycle for new work.

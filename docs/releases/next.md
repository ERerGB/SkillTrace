# SkillTrace · Next release (draft)

This is an unreleased candidate based on 0.15.0. The final version and
publication date are not selected. The published 0.15.0 wheel and release
notes are unchanged.

## Deprecations and migration

### Deprecated or removed

- **Deprecated:** none newly deprecated in this candidate; no public command
  or method is removed. `skills-audit` is a supported compatibility command
  and `skilltrace` is the recommended name for future scripts. No removal
  date is scheduled. Do not rename the Python distribution `skills-auditor`,
  import `skills_auditor`, Skill ID, plugin ID, or marketplace registration.
- **Legacy, supported:** the v1 `integrate/apply/verify` methods, including
  saved plans and receipts, stay compatible. `route --apply` and
  `dedup --apply` remain enabled by default pending historical usage and
  migration review; do not treat that feature flag as an authorization.
  Prefer the managed lifecycle for new immutable, authorized installations.
  No sunset date has been approved.
- **Platform limit:** native Windows gains read-only inspection, not managed
  mutation. Unsupported commands explicitly refuse before mutation; this is
  not a deprecation of Linux/macOS capabilities.

### Compatibility and migration steps

- Upgrade the existing Python installation using the exact published wheel for
  the new release once available; preserve the existing package/state,
  local files, approvals and Trace preference. Existing automation using
  `skills-audit` needs no edit. Change only the first command token to
  `skilltrace` if adopting the new name; the import and old command aliases
  still work. No global reinstall or Skill ID conversion is needed.
- CLI upgrade alone does not refresh the standalone Skill, native plugin or
  registered remote runtime. Inspect actual copies with
  `skilltrace upgrade inspect` as described in the [installation guide](../install.md);
  do not replace an unrelated project/global Skill or copy hook trust.
  Update the selected active workspace aliases using a reviewed
  `workspace plan --focus-skill`, then approve the exact plan ID and apply.
- For an existing v1 live-link installation requiring managed snapshots,
  use the explicit [managed lifecycle migration](../managed-lifecycle.md)
  and a verified legacy receipt. Do not reinterpret a v1 receipt as a
  managed grant or silently convert old installs.
- For native Windows managed writes, continue on a supported Linux/macOS
  environment or WSL's Linux filesystem. Keep existing POSIX state intact;
  do not copy a managed store onto a Windows drive.

### Verification and rollback

Run both aliases in the same installed environment; inspect the reported
entry point, source version, plugin and selected workspace, then verify the
actual selected bytes. For a focused upgrade, retain the reviewed plan and
use `workspace rollback reviewed.json --plan-out inverse.json`; review and
approve the new inverse plan before applying it. Preserve unrelated
versions/grants. Complete pending transactions with the current CLI before
downgrading; do not blindly reinstall an old wheel against new pending
state. For diagnosis and opt-in reports see the [Feedback guide](../feedback.md).

## New capabilities

A branded CLI alias, focused version-only upgrades, bounded native Windows
inspection, and optional Agent Feedback. Feedback is off by default and
requires approval of the exact report. It is not automatic telemetry, full
Windows lifecycle support, or evidence of better model behavior.

Release maintenance now includes the [no-regressions and Feedback-to-fix policy](../compatibility/no-regressions.md). This is a bounded candidate gate, not proof of all historical workflow or model behavior, and does not certify a fix from an inbox receipt alone.

Issue #63: Claude Code’s optional project inventory entry now binds bounded
standalone duplicate-Skill questions to the host’s working directory, with
no fallback to the Git root or global roots. The installed candidate smoke
checks parent/child scope and the explicit inventory command; real native
Claude dispatch and model response for this candidate remain unverified. Review
the new plugin and exact Python core before enabling it.

- [Legacy root Skill link correction (#4)](https://github.com/ERerGB/SkillTrace/issues/4): route archive/delete now previews the affected direct root directory links and repoints only an unambiguous same-pack alias to its selected version before removing the old file. Cross-pack, stale, indirect, overlapping or managed-boundary conflicts refuse rather than implicitly mutate another Skill. A pre-existing inactive link is reported without automatic repair. Existing serialized route action fields remain unchanged.

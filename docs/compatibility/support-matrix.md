# Component and host support matrix

This is the [#111](https://github.com/ERerGB/SkillTrace/issues/111) support contract, not a promise of every operating system, host, or model combination. The [machine-readable historical matrix](historical-support-v1.json) records exact source commits, pinned wheel hashes, Python floor, standalone Skill and plugin Skill source hashes, plugin wrapper SHA-256 and registry source identities. The standalone Skill is not separately versioned by a semantic version; its source commit and digest identify it independently of CLI and plugin versions.

| Historical CLI | Python floor | Plugin version | Registry source | Current wrapper with old CLI |
|---|---|---|---|---|
| 0.12.0 | >=3.9 | 0.4.0 | not present | unsupported capture |
| 0.12.1 | >=3.9 | 0.4.1 | not present | unsupported capture |
| 0.13.0 | >=3.9 | 0.4.1 | release-only v1 | unsupported capture |
| 0.14.0 | >=3.9 | 0.4.1 | release-only v1 | unsupported capture |
| 0.14.1 | >=3.9 | 0.4.1 | release-only v1 | unsupported capture |
| 0.14.2 | >=3.9 | 0.4.1 | release-only v1 | unsupported capture |
| 0.14.3 | >=3.9 | 0.4.1 | release-only v1 | unsupported capture |
| 0.14.4 | >=3.9 | 0.4.2 | release-only v1 | bounded capture verified |
| 0.15.0 | >=3.9 | 0.4.2 | release-only v1 | bounded capture verified |

These entries are original released or pinned 0.12 source-built wheel identities;
the old-core column is based on the [57 synthetic mixed-component controls](observed-mixed-plugin-candidate.json)
for PR #116 candidate wheel, not its production deployment. Old hooks on the
candidate core logged exactly one synthetic event with both gates ON, and none
when either the product capability or user capture setting was OFF. The newer
hook requires the feature module from 0.14.4 onward. With 0.12.0–0.14.3 cores
it returns success to avoid blocking a host but records no event and emits a
missing-module diagnostic. An installed plugin or zero exit does **not** mean
capture is enabled. Upgrade the CLI/core first, then replace the plugin and
review changed host hooks; never bypass product OFF or user consent. The
registry source has the same release-only v1 schema from 0.13 to 0.15.0.
The newer directory endpoint is not implemented there; hosted Catalog is
deferred (no blanket server compatibility).

## Actual shipped-command resolution (synthetic)

[Additional nine isolated controls](observed-shipped-launch-candidate.json) execute the
shipped hook's bare Python command through a controlled PATH and cached plugin
layout. Instrumentation privately records the actual interpreter and resolved
core path; the public receipt retains only identity/byte-match evidence and
synthetic event outcomes. A current terminal CLI does not prove the hook
resolves that core. The marketplace source may precede the wheel import: with
a stale 0.14.4 checkout the newer wrapper still captures using the older core;
with stale 0.12.0 it records no event. A doubly stale cached 0.12 wrapper and
0.12 source does not know the newer product flag: it can capture a synthetic
event even with product OFF and user capture ON. User capture OFF is still
respected. This is an unsupported stale pairing, not observed production
capture. For a real host upgrade, verify actual hook-side interpreter, source
identity and both capture gates with a consented synthetic acceptance; fix
or deactivate stale hook sources before treating product OFF as verified.
Do not log or expose actual user prompts/paths. No native dispatch is claimed
from the shell launch test.

## Candidate and host evidence

Every candidate CI run emits `release-support-matrix.json` and EN/ZH
Markdown, bound to the exact wheel, commit, per-OS runner architecture and
native transport/unsupported-capability receipts. Preserve these files in
the existing release evidence. Use these distinct statuses: supported and
verified in the stated scope, documented but candidate-unverified, limited,
experimental, deprecated, unsupported, deferred, unknown. A historical
wheel's result cannot upgrade the status of another wheel, even at the
same nominal version.

- Linux/macOS: installed POSIX synthetic state and upgrade tests. Unit
  Python 3.9–3.14 is not proof of all OS/architecture combinations.
- Codex: pinned native deterministic transport tests on the candidate,
  not semantic quality, real provider execution or native hook trust.
  [Previous local Codex/Claude evidence](../test-group-cross-ai-local.example.json)
  and [staging evidence](../test-group-cross-ai-staging.example.json)
  bind older exact wheel hashes. [Cursor/Grok staging](../test-group-cursor-staging.example.json)
  is a different candidate; DSH, Grok, Claude, Cursor and remote use need
  matching current host evidence. See [test groups](../test-groups.md).
- Windows: published 0.15.0 has native startup failure from POSIX
  dependency. The separate unreleased [#109 Windows evidence](unreleased-windows-reference.json)
  binds its own exact wheel SHA and shows read-only checks, offline Feedback
  preview/denials, and managed mutation refusals. Do not transfer that
  result to this or other same-version artifacts. No native managed
  transactions, snapshots, mutation, rollback or capture promise.
  On WSL use Linux CLI with Linux filesystem; Windows-mounted project/store
  parity and WSL-specific evidence are unknown.
- Host capture, discovery, trust/authorization, tool transport and model
  behavior are independent. Historical source/plugin name stability and
  synthetic wrapper tests are not native host execution.

The Linux historical migration lane reruns the mixed component controls.
The release summary then generates the matrix from actual candidate-bound
artifacts; do not hand-edit a claim to upgrade its status.

The Claude-specific project inventory entry (Issue #63) has a separate
installed-wheel smoke control: the shipped hook binds to the host-reported
working directory and audits a synthetic subproject without inspecting its
parent. This is bounded command/scope evidence, not proof of real Claude hook
dispatch, trust, model response or managed writes. The native Claude row
remains unverified for the candidate.

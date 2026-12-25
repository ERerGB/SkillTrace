# Internal business-domain boundaries (phase 1)

This is an internal implementation contract, not a new user-facing API. The
first phase redirects existing observation/preflight call sites through
`skills_auditor.domains` without moving or duplicating their implementation.
The previous import paths, CLI commands, schemas, error codes, feature flags,
permissions, installed state and runtime decision rules remain unchanged.

## Business responsibilities

| Domain | Business question | First phase |
|---|---|---|
| Identity | Which exact Skill, source revision, owner and entry is this? | `identity.observe_source_index` is the existing pinned Git observation. It does not grant installation authority. |
| Collection | Which declared Skills and resources are needed in the selected task scope? | `collection.SelectedEntry`, `inspect_declared_dependencies` and `required_blockers` use the existing declared dependency preflight. They do not discover or seal a new graph. |
| Package | Which immutable source bytes and distribution resources are present and verified? | `package.capture_source_packet`, `inspect_artifact` and `verify_artifact` reuse the current capture/snapshot functions. Capture remains a bounded standalone packet; artifact verification does not prove installed host activation. |
| Evolution | What proposed change preserves a user's intent and customization? | No new interface until comparison/evidence and approval semantics are defined. It proposes, never mutates an active target. |
| Delivery | How does an approved revision become effective in a particular installation? | Keep the existing workspace/lifecycle plan/apply/recover authority. Target verification can record observed invalidation and is not a pure read; do not reclassify it as Package verification. |
| Exit | How does a user safely stop managed use while retaining authorized data/history? | No new effect path. Explicit disable/detach/retire intents must reuse the existing lifecycle authority and retention gates. |

Runtime (profiles/leases), Governance (scope/consent/authorization), and
Evidence (receipts/Trace) are cross-cutting controls, not alternate writers.
Artifact bytes may be identical while source/identity/owner and installation
bindings differ. A physical Package remains distinct from a logical Collection.
Native-plugin ownership and adapter capability are independent of Skill
discovery; the existing plugin exclusion is preserved exactly.

## Current routing

- Workspace identity CLI calls the Identity observation seam.
- Workspace controller and target-local node capture the same existing Package
  packet; environment-owned sources still require their registered provider.
- Workspace plan, apply preflight, and routing plan reuse the Collection
  declaration inspector and blocker computation. The old implementations remain
  directly importable; the domain exports are aliases to the same function
  objects. No alternate scheduler/graph engine or package format was added.
- No lifecycle mutation authority or release schema changed. GUI/Plug-in should
  not call low-level mutation operations or receive an unredacted source packet
  simply because a domain method exists. External interface and authorization
  are a separate contract to be introduced only where supported.

## Acceptance and next phase

Run the existing source identity, workspace source, dependency, provider,
routing, lifecycle recovery, and release compatibility tests. Also prove the
new paths delegate to the same exact functions and produce identical observed
results and error codes, with no creation of managed state for read-only
operations. No platform/host/model execution is claimed by this refactoring.

After reviewing the internal seam, phase 2 should enumerate actual public
entrypoints and existing write authorities, not introduce an alternate
installation lifecycle. Bind approval, identity, exact source bytes, target,
generation, reader lease and recoverable journal at the single existing
authority. Change one supported operation at a time. Preserve both read
compatibility and the new mixed-version/interrupted-lifecycle release hard
gates, then verify actual native adapter parity before upper-layer integration.

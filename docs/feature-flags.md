# Product Feature Flags

These are local product capability controls in the current repository source,
not remote rollout configuration, a user preference, or authorization. An
already-published older client or old cached source that has not been upgraded
does not automatically understand them.

## Registry

Run `skills-audit feature-flags status` to inspect the effective capability
values, defaults, and reason (default/environment/invalid/not_implemented). Values are read
locally on every operation. Only `0` (off) or `1` (on) are accepted; malformed
present values fail closed and are not echoed.

| Key | Environment | Default | OFF behavior |
| --- | --- | --- | --- |
| hosted-catalog | `SKILLTRACE_HOSTED_CATALOG` | OFF | No remote enrollment, discovery, subscription, observation, catalog planning/transaction mutation. Historical credentials and pinned packages retained; offline UUID/lint and reviewed local operations remain. |
| handbook-pilot | `SKILLTRACE_HANDBOOK_PILOT` | OFF | No new trial initialization or automatic observations. Status, explicit pause, and explicit completion of already admitted and correlated task reports remain available; existing private SQLite state is preserved. |
| legacy-route-dedup-writes | `SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES` | ON (compatibility) | `route --apply` / `dedup --apply` denied before any filesystem effect; direct write APIs also denied. Preview remains read-only and a disabled route preview does not write a trace. Do not change default to OFF until historical usage/migration is audited. |
| skill-trace-plugin | `SKILLTRACE_PLUGIN` | ON (compatibility) | Updated hook returns before reading its input or writing a capture event. Existing user consent and history retained. Resource scope safeguards, ordinary audit and explicit historical access remain independent. |
| feedback-submit | `SKILLTRACE_FEEDBACK_SUBMIT` | OFF | No network submission; local explicit redacted preview remains available. Requires independently verified service readiness and exact report review; no automatic upload. See [Feedback](feedback.md). |
| focused-upgrade-admission | `SKILLTRACE_FOCUSED_UPGRADE_ADMISSION` | ON (compatibility) | No new focused workspace update plans, in the controller or target planner. Previously reviewed plans remain subject to their exact approval, current checks and recovery; existing snapshots and rollback remain available. |
| cross-environment-inventory | `SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY` | OFF | Blocks the new selected-project read-only inventory on controller and target; no changes to existing status, installations or permissions. See selected-project inventory below. |
| collection | `SKILLTRACE_COLLECTION` | OFF | Blocks pinned Git detection, reviewed scope, graph, logical receipts and reviewed standalone/native handoff preview (#79 opt-in). Does not affect declared dependencies or installed state. |
| native-plugin-onboarding | `SKILLTRACE_NATIVE_PLUGIN_ONBOARDING` | OFF | Blocks only the new Codex `plugin status` diagnostic. Existing audit, capture preference and history remain unchanged. No automatic installation or trust. |
| model-profile-admission | `SKILLTRACE_MODEL_PROFILE_ADMISSION` | ON (compatibility) | No new named model/effort bindings. Existing profiles, reviewed switches, reader leases and the original-version return remain available. |

## Iteration and evolution: reserved capability keys

The three original product value directions remain unchanged. Within iteration
and evolution, the required user outcome is preserving useful Agent behavior
after a model upgrade, and recovering it when the result degrades. Component
versions, dependency evidence, exact approval, local state integrity, safe
exit and rollback are unconditional safeguards, not release toggles.

The following keys are visible in the same status registry but **not
implemented**. Their default is OFF; even an explicit value of `1` returns
`enabled: false`, `reason: not_implemented`. A future implementation must
first add its own tests and actual guarded entry point; this is not an
implementation or a promise of availability.

| Reserved key | Evaluation in iteration and evolution |
| --- | --- |
| offline-selection (#66) | Conditional convenience for offline and multi-device users; not required for a model-upgrade comparison. |
| behavior-baseline | Core candidate: retain a user-accepted behavior reference, with explicit local scope and privacy. |
| model-regression-evaluation | Core candidate: compare fixed tasks across model/Skill combinations; actual behavioral evidence required. No automatic model invocation. |
| recipient-customization-preview (#68, #74) | Core candidate: review minimal changes and preserve preferences when they conflict with a source upgrade. |
| version-reconciliation (#123) | Conditional candidate, not a default decision: investigate user choices, real effects and reversals. |
| automatic-model-selection (#69) | Defer until real evidence proves it outperforms explicit selection and recovery. |
| runtime-ui (#83) | Defer unless a real user workflow cannot be served by the shared methods. |

Do not treat an admission flag as a runtime kill switch. In particular,
turning off new admissions neither revokes consent or approved historical
plans nor forces an installed version to change. Commit, verify, recover and
return-to-original remain protected by the same existing safety rules.
Research and user-onboarding observations (including #32/#33) are not
product features just because a related Issue exists.


Example: locally disable the plugin capability for a process without editing
the user settings file:

```sh
SKILLTRACE_PLUGIN=0 skills-audit skill-trace status --format json
skills-audit feature-flags status
```

The status distinguishes `user_capture_enabled` (user preference or explicit
user environment override), `product_feature_enabled` and effective
`enabled`. An environment override is process-scoped; the actual Hook process
must inherit it or use the corresponding reviewed configuration. It does not
uninstall a plugin, change native host trust, disable the user's other hooks,
or remotely stop a process with older code. Upgrade the paired source/CLI
and repo-local Hook (Skill Trace 0.4.2); recheck the native host's authorized
Hook entrypoint. An older hook importing the updated module's
`read_settings()["enabled"]` also receives the effective gate, not a modified
preference file. A cached older module remains outside this guarantee.
Re-enabling a capability never creates user consent.

The Handbook pilot additionally requires both the plugin capability and the
user's active capture consent for automatic observations, and requires its
own explicit bounded local configuration. A previously admitted task can be
explicitly recorded for historical completion, but nothing is admitted in
the background when off.

## Maintenance boundary

Do not toggle a managed Runtime route, change a user preference, approve a
plan or override the resource-scope/lease/lock contract by setting a product
flag. The old name/hash-only mutation path is a separate legacy capability
from current identity-based Runtime routing. Audit its historical use before
changing legacy compatibility.

Stable keys and typed evaluation are isolated behind a small local registry,
so a future provider can implement the same decisions without changing every
caller. [OpenFeature](https://openfeature.dev/docs/reference/concepts/provider/)
is a candidate future provider boundary; its current
[Python SDK](https://github.com/open-feature/python-sdk) requires Python 3.10+
while this product still supports 3.9. No extra SDK or remote service is
required for these local flags, and no remote evaluation is implied.

Every release adds the relevant off/on/invalid/upgrade tests and verifies
existing state and consent; see [release migration gate](releasing.md#historical-data-and-installation-migration-gate).

## Selected-project inventory (partial #59 milestone)

The current candidate observes registered projects and groups only receipt-backed
Skill UUIDs, retaining each recorded version and source tree digest separately.
The portable workspace UUID is distinct from the installation-owned Skill UUID
in historical environments. Their equality is not required: the exact workspace
installation mapping and completed receipt link them, without rewriting either ID.
If portable mapping evidence is absent or malformed, record the installation and
pointer evidence separately, without grouping it across projects.
A missing or divergent current pointer remains grouped by the receipt-backed
identity, but is not proof the project is affected by a model upgrade. Distinguish
recorded installation, native discovery, and actual content consumed in a task.
It does not verify actual bytes or establish Agent usage. Unmanaged same-name
entries and arbitrary links remain unconfirmed. This first boundary covers
registered project roots only. Each selected project may supply literal
project-relative ignore paths; no arbitrary scan roots, global directory
discovery, account selection, caching, dependency expansion or offline replay
is implemented here.

Use a local JSON scope such as `{"projects":{"alpha":{"ignore":[".agents/skills/experimental"]},"beta":{}}}`.
Run `SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY=1 skills-audit workspace inventory scope.json --counts`.
The existing registry must contain both project bindings. Remote target runtimes
must independently enable the capability; an unsupported or unreachable target
is unknown, not absent. Without `--counts`, the result contains private local
paths and identifiers; do not publish it. Optional `--native` queries Codex's
native listing, without opening a model turn; exact logical entry paths are
reported as enabled/disabled. When Codex lists an exact recorded source path
instead, and the current receipt-backed pointer still matches, it is labelled
separately as enabled/disabled recorded source path; this does not establish
which logical alias was used. Missing or divergent pointers cannot use that match. Filesystem observation does not imply native
discovery. If any ignore rule exists, the native scan is not invoked because the
host cannot enforce these ignore rules internally. No other host native listing is inferred.

## Codex plugin readiness (partial #35/#36)

`SKILLTRACE_NATIVE_PLUGIN_ONBOARDING=1 skills-audit plugin status --host codex --format json`
queries the native local marketplace listing for the exact Skill Trace plugin
and reports four distinct states: listed installation and enablement, current
native hook trust (not independently inspected; use `/hooks`), capture preference
and effective product control, and recent same-task read-hook pairs.
`--local-only` skips the native listing. A listing from another marketplace is not
the intended plugin; an unexpected source or ambiguous/malformed result is not
positive evidence. A native listing is not content provenance.

The diagnostic reports only counts for read evidence, never raw paths, tool call
IDs or content. A pair requires a matching nonempty call ID, recorded Skill
path, same task and workspace, recent ordered Pre/PostToolUse observations and
a read operation. Tool-response evidence is counted separately; neither count
establishes the quality or semantic use of a Skill. Existing `skill-trace status`
and `check` remain unchanged. This command does not install the plugin, enable
capture, grant host trust, run an Agent task or modify the user's settings.
Only Codex is supported for this experimental diagnostic; no new Windows
or other host claim is implied. The actual first native task and packaged
deployment workflow remain separate acceptance items in #35/#36.

## Pinned Git Collection inspection (#79 partial, experimental)

This candidate exposes local package methods through the Collection domain
and CLI. It is not a general Skill dependency resolver or installer. Linux
and macOS require an existing local Git repository; native Windows is not
included in this capability. Explicitly select an exact repository root, full
commit object ID and repository-relative SKILL.md path. Git objects are read
and hash-verified without checkout, fetch, executing instructions, scripts or
model calls; no repository, installed Skill or lifecycle state changes.

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection detect --repo /path/to/repo \
  --commit FULL_COMMIT_ID --entry skills/example/SKILL.md
SKILLTRACE_COLLECTION=1 skilltrace collection scope --repo /path/to/repo \
  --commit FULL_COMMIT_ID --entry skills/example/SKILL.md --review review.json
```

The detector lists the selected package's Git tree (not materialized bytes),
reviewable local resource proposals with source blob hashes and locations,
missing/ambiguous/outside-package/nested-Skill/unreadable evidence, and a
detection digest. It follows only bounded, contained Markdown references; in inline code only, a literal whitespace-delimited {baseDir}/references, {baseDir}/assets or {baseDir}/scripts path is a review candidate anchored to the exact selected package root.
External links, symlinks, submodules and separate Skill packages are not
traversed. The literal baseDir placeholder is not expanded from a runtime
environment, arbitrary commands or fenced examples are not interpreted, and
non-normalized paths are unsupported. New candidate evidence changes the
detection digest and requires renewed review. A tree entry is not evidence that a blob is available in a partial
clone. Missing referenced documents remain explicit, and a known independent
reference can still be reviewed. No network fetch is attempted. The bounds
are 512 tree/package entries, 1 MiB per object, 64 inspected documents,
1,024 proposals, and 24 directory levels. Exceeding a bound fails closed.

The review JSON is an explicit *preview*, not lifecycle approval:
`{"detection_sha256":"<digest>","decisions":{"<proposal id>":{"role":"required"}}}`.
Roles are required, optional, advisory, excluded, unknown, or conditional
with `active` true/false/null. Classify only those references relevant to the
selected task; decisions for an unselected parent document cannot activate
its descendants. Selected pinned blobs are independently verified on scope
preview. Missing selected blobs or cycles block the preview; unknown reviews
or unparsed selected documents need review. A changed digest requires a fresh
review. `selected_scope_available` describes only the explicitly selected
paths, not a complete graph, Skill execution or Agent behavior. The response
always says semantic completeness is unknown and graph_sealed is false.
The same review object may optionally include `reviewed_relations`, a
bounded list of explicitly reviewed local references that the narrow detector
did not propose. For example:

```json
{
  "detection_sha256": "<exact detection digest>",
  "decisions": {},
  "reviewed_relations": [
    {"source": "SKILL.md", "source_sha256": "<exact SHA256>",
     "target": "scripts/render.py", "decision": {"role": "required"}},
    {"source": "scripts/render.py", "source_sha256": "<exact SHA256>",
     "target": "template.html", "decision": {"role": "required"}}
  ]
}
```

Both paths are exact, normalized, selected-package-root-relative names.
The source must be a regular, contained, non-nested Git blob and its exact
content SHA256 must match the review (obtain the SHA256 from exact pinned
bytes or graph physical readback). This verifies the cited bytes, not the
claim's semantic correctness. The reviewer explicitly supplies the role and
target; no command or source code is interpreted or executed. A duplicate
of a detected proposal or another reviewed relation is rejected; existing
proposals still require decisions. The same selected-parent traversal
applies, so an inactive parent cannot activate its descendants. Missing or
unsupported active targets block, unknown choices need review, and
unavailable or stale source evidence rejects the review. The bounds are
128 supplemental relations and 8 MiB of distinct verified source evidence.
Omitting this field preserves the original review and result format.
Manual evidence can express a fenced-command or transitive script resource
relationship without broadening automatic detection or claiming semantic
closure.

Multiple explicitly pinned packages can be observed and reviewed without
generating or authenticating an owner or implicitly choosing dependencies:

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection graph --manifest sources.json
SKILLTRACE_COLLECTION=1 skilltrace collection graph --manifest sources.json --review graph-review.json
```

The manifest is `{"schema_version":"skilltrace-collection-graph-input/v1","sources":[{"repository":"https://github.com/owner/repo","local_repo":"/local/repo","commit":"FULL_COMMIT_ID","entry":"skills/example/SKILL.md"}]}`.
The observation keys bind canonical repository locator (a caller claim),
full commit and entry, and record the existing Identity locator candidate
plus actual local Git tree and regular-file hashes and modes. No remote owner
authentication, local installation UUID, or native host identity is implied.
Full physical readback is independent of selected logical paths; nested Skills,
non-regular or unavailable members and capacity limits prevent complete
readback. The bounded preview supports 12 source pins, 256 reviewed relations,
and 8 MiB per package (1 MiB per object).

Graph review fields are `observation_sha256`, `roots` (exact node keys),
`scopes` (node-keyed single-package scope reviews), `complete` (node keys whose
relation review is explicitly complete for this task), and `relations`.
Each relation includes `source`, `target` (exact node keys), `role`,
`active` (true for required, false for advisory/optional, null for
unknown/alternative, true/false/null for conditional), `evidence_path`
and `evidence_sha256` (observed source document). Only active reviewed edges
select additional nodes. An unresolved condition, ambiguous active versions,
missing required target, incomplete package, or cycle cannot release its
dependent. An absent optional target does not prevent an independently
verified root. The deterministic prerequisite-success queue reports an order
of structural verification, not real execution or a cost/speed guarantee.

`reviewed_source_graph_available` means only this explicit source graph
passed its bounded review and byte checks; it is not authenticated owner
binding, complete semantic dependency discovery, runtime readiness, package
materialization or authorization. The graph remains unsealed. Native plugin projections, live-source scans and persistent package incremental rebuild remain unavailable. The separate handoff preview below prepares standalone transport or validates native copies.
Existing workspace declared-dependency checks remain unchanged.

### Read-only logical receipt transition (#79, partial)

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection rebuild --manifest current.json \
  --review current-review.json --generation local-study \
  --previous-manifest previous.json --previous-review previous-review.json
```

The prior manifest/review pair is optional; it is independently re-read and
reviewed before the current snapshot in the same process. Both are the same
input formats as graph preview. A caller may specify a different
`--previous-generation` label or force a cold current computation with
`--force-full`. The generation label is caller-supplied logical context,
not proof of authenticated runtime generation. No serialized receipt cache
is accepted or persisted. The internal sequential
`CollectionVerificationSession` domain method also supports multiple
currently verified snapshots within one process.

Every call **re-reads source objects and re-verifies graph review, scope,
physical regular-file readback, and prerequisite availability**. Derived
logical receipts bind the source, scope, review decisions and exact child
receipt identities to the verification policy and generation. Changes,
additions or removals propagate through the union of old and current
reverse dependencies. Only currently prerequisite-verified nodes receive
receipts, and reuse requires exact matching in-process input and unchanged
child receipts. Initial/forced, generation change, incomplete/blocked
graph, or a dirty set reaching two thirds of currently verifiable nodes
uses cold logical recomputation. An invalid/stale review discards the
in-process memo; no stale receipt becomes success.

The result reports recomputed and reused **logical receipt keys**, not
skipped source reads, elapsed-time or cost savings. The current graph is the
only basis for source availability, and remains unsealed. There is no
persistent caching, materialization, owner authorization, installation,
host execution, or automatic name/alias binding. It does not change any
existing workspace or delivery contract.

### Collection Preview: reviewed handoff (#79)

`SKILLTRACE_COLLECTION=1` is still opt-in, not installation authorization.
Use the already reviewed graph and explicitly select target platforms. This
preview supports local, pinned, regular-file Git sources only. It does not
fetch, execute Skill scripts, auto-discover all semantic dependencies, or
change an active environment. The evidence is bounded to the selected task.

For standalone packages, prepare the **existing** workspace release and
declaration; the default output is a byte-free receipt. Output files with
real bytes are private and need safe local storage. Run in a private directory
with a restrictive umask, using new filenames; verify the same release ID
in the receipt and release before registering a fresh isolated workspace.

```sh
export SKILLTRACE_COLLECTION=1
umask 077
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex > receipt.json
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex --emit declaration > workspace.json
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex --emit release > retained.release.json
```

Use the [existing workspace delivery workflow](workspace-management.md#prepare-local-bindings)
to register the isolated project with `workspace.json`. Then explicitly
`workspace plan PROJECT --release retained.release.json --plan-out plan.json`,
review its selected versions and target, and approve that exact fresh plan ID
with `workspace apply`. Verify the installed workspace using `workspace verify`;
if needed, use `workspace rollback plan.json` to create a new reviewed inverse,
not a previously approved plan. Turning the Collection flag off does not revoke
existing approvals or disable ordinary recovery. No automatic delivery.

The packet retains all regular package files, not just the task's selected
reference subset. Source identity and exact Git commit are preserved; same
repository/revision packages share their source layout. Native alias collisions,
LFS pointers, missing/unreviewed required edges, invalid metadata, path conflicts,
plugin-owned packages and transport limits block preparation. Root-level standalone
Skills and SHA-256 Git repositories are not yet accepted by this delivery path.
A release ID is content identity, not ownership or a signature.

**Native distribution path.** Marketplace/plugin-owned sources such as Scenario
remain owned by their native distribution mechanism. Do not convert them into
standalone managed releases. `native-handoff` provides the reviewed exact
selection and read-only verification of a copy-mode project installation:

```sh
skilltrace collection native-handoff --manifest sources.json --review graph-review.json --platform codex
# Use the upstream-supported installer in a fresh isolated project, against
# the pinned source revision, with exactly the reviewed Skill selection.
skilltrace collection native-handoff --manifest sources.json --review graph-review.json --platform codex --project /path/to/fresh-project
```

The last step checks selected native folders (`.agents/skills` or
`.claude/skills`) for matching regular-file names, bytes and executable bits.
A mismatch exits nonzero; existing native files are untouched. No installer
is invoked by SkillTrace, no generic plugin format conversion, and no
installed-host behavior or actual Agent consumption is inferred. A copied
project can be discarded by its owner; existing native or plugin lifecycle
recovery remains the host's responsibility. Persistent cross-process
Collection scheduling and automatic routing remain outside this preview.

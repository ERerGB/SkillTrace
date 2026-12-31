# Historical compatibility contract: evidence inventory

This is the first, static discovery stage for [#110](https://github.com/ERerGB/SkillTrace/issues/110), not a declaration that every historical API is stable or that behavior is compatible. The compatibility floor is **0.12.0**. The 0.12.0 / 0.12.1 wheels are reproducible builds from pinned version commits, while 0.13.0 onward uses the official published wheel. The [historical baseline ledger](../release-migration-baselines.json) identifies the exact expected SHA-256.

The [inventory](pinned-wheel-inventory.json) is generated from all twelve pinned wheels without executing historical code. It records console entry targets, literal argparse registrations grouped by Python module, schema names/digests, Python requirement, license and declared dependencies. Literal registrations are candidate evidence only: a name can appear in different parser branches, a dynamic path may be missed, and keeping a name does not prove flags, exit codes, JSON output or behavior remain compatible.

| Historical version | Literal parser registrations (module + name) | Schema files |
| --- | ---: | ---: |
| 0.12.0 | 51 | 16 |
| 0.12.1 | 51 | 16 |
| 0.13.0 | 57 | 16 |
| 0.14.0 | 62 | 19 |
| 0.14.1 | 68 | 19 |
| 0.14.2 | 70 | 19 |
| 0.14.3 | 72 | 19 |
| 0.14.4 | 73 | 19 |
| 0.15.0 | 73 | 19 |
| 0.16.0 | 78 | 19 |
| 0.16.1 | 84 | 19 |
| 0.16.2 | 86 | 19 |

No 0.12.0 literal registration or schema path is absent in 0.15.0. Two existing schema files have changed: lifecycle core v1 (new operation/native snapshot information), workspace declaration v1 (optional dependency/identity/discovery information). The old workspace schema rejects additional fields, so compatibility is directional: an old input accepted by a new reader does not guarantee a new output accepted by an old strict validator. Each direction needs separate fixtures, a version-bound representation, or a documented, safe migration boundary.

## Reproduce static inventory

Run from a checked-out repository after preparing the exact pinned baseline wheels using the [release migration procedure](../releasing.md#historical-data-and-installation-migration-gate).

```bash
python scripts/compatibility_inventory.py --baselines "$BASELINES" --out /tmp/compatibility-inventory.json
cmp docs/compatibility/pinned-wheel-inventory.json /tmp/compatibility-inventory.json
```

## Installed baseline matrix

The [bounded receipt](observed-0.12-to-0.15-candidate.json) compares the nine
exact baseline wheels with the unpublished 0.15.0-numbered candidate from
[#109](https://github.com/ERerGB/SkillTrace/pull/109), head `e7e9819`, wheel
`d66147f51306910601922b97caa81392b0426261221dfe1cfcde21b547380c82`.
Under Python 3.12 / Linux with isolated state, all historical parser paths
are still present; no non-additive parameter shift was detected. 0.12.0 and
0.12.1 each expose 76 actual parser paths, the candidate 112. This
intercepts argument parsing before operation code; it is not a proof of
every command's behavior. Five real read-only controls (metadata error,
duplicate audit, discovery JSON, unknown flag, unchanged fixture) × 9
historical wheels matched the candidate (45/45). The exact controls also
must match fixed independent expected outcomes, not merely each other.
The old declaration is accepted by all nine validators and candidate.
The three pre-0.14.0 strict validators reject the extended declaration
(`skill_ids`); no automatic lossy projection is provided.

The [historical CLI contract inventory](historical-cli-contract-v1.json)
deduplicates actual actions across the twelve released/source-built versions,
recording per-path first observation and each version's flag, default,
choice, type and requiredness variant. It covers 122 distinct historical
paths. Optional positional arguments (nargs '*' and '?') are normalized
to semantically optional: CPython patch versions differ in their private
argparse required flag. This one normalization was validated by matching
independent local and GitHub Linux receipts byte-for-byte. Other defaults
and flags remain unchanged. Historical observations do not confer SDK or
behavioral support.

The Linux historical migration job reruns this bounded probe against the
actual candidate wheel. An unexpected changed contract or control outcome
blocks the bounded gate; this does not certify untested APIs, native
hosts, managed writes or full downgrade compatibility.

```bash
python scripts/compatibility_matrix.py --baselines "$BASELINES" --candidate "$WHEEL" --candidate-sha256 "$SHA256" --out /tmp/compatibility-matrix --require-bounded-pass
python scripts/compatibility_cli_contract.py --receipts /tmp/compatibility-matrix --out /tmp/historical-cli-contract-v1.json
cmp docs/compatibility/historical-cli-contract-v1.json /tmp/historical-cli-contract-v1.json
```

## Declared compatibility and direction

The [machine-readable contract](public-contract-v1.json) distinguishes
stable identities, compatibility-reviewed interfaces, experimental/internal
surfaces, security corrections and deferred capabilities. A contract class
is not a test result: the separate status and boundary show the evidence
actually available. Historical observations do not assert when a feature
first ever appeared. The [source identity inventory](native-identity-source-history.json)
records exact historical release/source commits and stable Skill/plugin
names; it does not test native host runtime dispatch.

The [installed declaration consumer receipt](declaration-consumer-0.12-to-candidate.json)
records nine fixtures on each exact package and candidate. It verifies the
public version import, accepted old minimal/override declarations, the three
published 0.14.0+ extensions, and refusal of unknown fields, unsafe paths and
duplicate baseline/Skill IDs. Accepted content is unchanged. This directly
proves that older 0.12/0.13 **runtime** consumers refuse the new extension
fields, not merely that their JSON Schemas disagree. This is a directional
boundary, not a regression in old-input-to-new-reader compatibility.

**Upgrade procedure:** keep a byte-for-byte copy of the old declaration
and approved plan, and upgrade the consuming CLI before using a declaration
with `skill_ids`, `dependency_files`, or `cursor_shared_discovery`. Validate
against the reader's version, then review a fresh plan for the same owner.
Do not delete these fields to make an old client accept new semantics:
that can discard identity, dependency checks or discovery intent. If a
reader cannot be upgraded, do not feed it the extended declaration or
apply/replay a newer plan. Do not downgrade active state solely because
old input remains readable. Full downgrade is separately tracked in #112.

For the **0.13 hosted Catalog** gap, keep `SKILLTRACE_HOSTED_CATALOG` off.
The tested alternative is the local retained-release path, not a new remote
subscription: export only an already reviewed retained release from the
historical approved plan and prepare a fresh same-workspace local plan.
The existing historical audit verifies a zero-change replay with unchanged
installation/version IDs and bytes, and no network calls. See [retained
release recovery](../workspace-management.md) and the [retrospective audit](../release-audits/0.12-to-0.14.3-review.md).
If the retained plan or verified release bytes are absent, stop; do not
construct replacement content, migrate credentials, or re-enable the
remote provider merely to bypass the 404. The legacy remote planning path
remains DEFERRED and is not certified compatible.

## Next evidence

Expand actual output and API consumer cases beyond the bounded controls,
and classify native component support, recovery and provenance independently.
Internal domain facades are not a new public SDK. Do not restore unsafe
0.12.0 cross-project private access.

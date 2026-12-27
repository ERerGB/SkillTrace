# Historical compatibility contract: evidence inventory

This is the first, static discovery stage for [#110](https://github.com/ERerGB/SkillTrace/issues/110), not a declaration that every historical API is stable or that behavior is compatible. The compatibility floor is **0.12.0**. The 0.12.0 / 0.12.1 wheels are reproducible builds from pinned version commits, while 0.13.0 onward uses the official published wheel. The [historical baseline ledger](../release-migration-baselines.json) identifies the exact expected SHA-256.

The [inventory](pinned-wheel-inventory.json) is generated from all nine pinned wheels without executing historical code. It records console entry targets, literal argparse registrations grouped by Python module, schema names/digests, Python requirement, license and declared dependencies. Literal registrations are candidate evidence only: a name can appear in different parser branches, a dynamic path may be missed, and keeping a name does not prove flags, exit codes, JSON output or behavior remain compatible.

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

The Linux historical migration job reruns this bounded probe against the
actual candidate wheel. An unexpected changed contract or control outcome
blocks the bounded gate; this does not certify untested APIs, native
hosts, managed writes or full downgrade compatibility.

```bash
python scripts/compatibility_matrix.py --baselines "$BASELINES" --candidate "$WHEEL" --candidate-sha256 "$SHA256" --out /tmp/compatibility-matrix --require-bounded-pass
```

## Next evidence

Record actual installed CLI parser surfaces, documented public Python entry points and JSON responses, test historical consumers and state on isolated fixtures, and assign proposed interface stability only after documentation and consumer review. Do not restore unsafe 0.12.0 cross-project private access. Historical Catalog server planning (0.13) is explicitly deferred and its opt-in 404 remains unresolved; local preservation evidence does not prove that cloud operation is compatible. See the [retrospective migration audit](../release-audits/0.12-to-0.14.3-review.md).

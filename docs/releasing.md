# Releasing

The package version has one source of truth: `skills_auditor/_version.py`. A release is ready only
when tests and distribution checks pass from the same commit.

## Release gate

From a clean checkout:

```bash
python3 -m venv .release-venv
source .release-venv/bin/activate
python -m pip install ".[test]" build
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python scripts/check_markdown.py

SA_RELEASE_DIST="$(mktemp -d)"
python -m build --outdir "$SA_RELEASE_DIST"
python scripts/check_distribution.py "$SA_RELEASE_DIST"
python scripts/run_artifact_tests.py smoke "$SA_RELEASE_DIST"
python scripts/run_artifact_tests.py e2e "$SA_RELEASE_DIST"
```

The checker rejects a wheel or source distribution that omits the CLI, high-level integration
module, versioned JSON schemas, license, README, agent skill, integration example, contract, artifact
runner, or packaged Smoke/E2E suites. It also checks the wheel version, SPDX license metadata,
license file, and console entry point. The artifact runner then proves that the exact wheel can be
installed and operated outside the source checkout.


## No-regressions and intake-to-fix gate

Follow the [regression policy](compatibility/no-regressions.md). The release
summary independently evaluates the reviewed public-safe ledger against
exact dual-platform historical migration receipts and retains
`release-regression-review.json` as part of the immutable payload. Any open
suspected/confirmed regression blocks the candidate. The maintainer must
also review authorized private Feedback/advisory intake and public Issues,
record the triage decision, and link verified fixes and release notes. No
empty ledger or inbox receipt substitutes for that review.

## Dependency and private security reporting gate

The [security guide](security.md) describes exact declared and observed
dependency records and historical limits. The release payload includes
`release-dependency-security.json`, with runtime/test/build profiles and a
bounded OSV query of observed versions. A known finding, failed/incomplete
scan, or unavailable private disclosure channel blocks main attestation and
release preview/publication verification. Resolve the cause, then rerun
the full candidate CI. Do not alter previously published licenses or assets.

## Exact release artifact and provenance gate

Follow the [release provenance guide](compatibility/release-provenance.md).
The local build above is useful for preflight, but it is not the publishing
source. Publish only the complete retained, attested payload from the exact
successful main CI run, after all applicable external staging, preview and
owner review. The preview workflow takes the originating run and attempt;
the published workflow checks all actual release assets and original CI
evidence. Keep the existing live documentation and branding gates.

## Branding Hard Gate

The public product is **SkillTrace**; the existing package, CLI, Skill and
Plugin identities remain unchanged. The source gate runs in the build lane:

```bash
python scripts/branding_gate.py --source --out release-audit/branding-source.json
```

Preview the candidate's exact versioned docs and test the four landing page
artifacts against the same candidate version before promotion. Save each rendered
landing, its linked onboarding articles and llms.txt under `branding-preview/<hostname>/index.html` in the authorized preview
only (never include this tree in production). Preserve each article's actual path. The manual preview workflow
requires all four files in addition to the existing version-bound docs.
Run an offline check before staging: `python scripts/branding_gate.py --landing-dir /path/to/rendered --out release-audit/branding-landings.json`. Production
landing pages must not advertise a wheel that is not yet published. After
publication, promote the matching landing artifact and run the public
readback (never use an old package version for the onboarding copy):

```bash
python scripts/branding_gate.py --source --docs-origin https://docs.skilltrace.workers.dev --live-landings --out release-audit/branding-live.json
```

Do not mark a release complete until the source, preview, and live evidence
pass. Keep historical tagged assets and existing URL/analytics identifiers.
A missing host, wrong title, wrong version or mismatched page digest blocks
the gate. This is deterministic display/onboarding verification, not a
semantic assessment.

## Deprecation and migration release-note gate

Every future release must have version-specific English and Chinese notes
with the sections **Deprecated or removed**, **Compatibility and migration
steps**, and **Verification and rollback** (translated headings in Chinese).
List affected old CLI/package methods, identifiers and behavior; distinguish
supported aliases/legacy paths, formally deprecated methods, removals and
platform limitations. State the replacement, current compatibility, any
approved sunset version or explicitly that none is scheduled, user/Agent
migration steps, verification and rollback limitations. If none are deprecated
or changed, explicitly state that; never imply removal by a branding rename.
Review semantic accuracy against the actual API and installed-wheel evidence;
the deterministic docs gate only checks the required nonempty sections.

Keep pending notes in [the next-release draft](releases/next.md) and its Chinese
counterpart while the version is undecided. Before upgrading the version,
transfer and finalize these sections in both matching numeric release pages
and remove the draft (or start a genuinely new one). Do not rewrite previously
published notes or label candidate-only methods as available in an old wheel.
A new release may not substitute the draft for its version-specific notes.

## Historical data and installation migration gate

This is mandatory for every release. See the root [AGENTS.md](../AGENTS.md)
and the [release readiness report](release-audit-template.md). The first application
was the [retrospective 0.14.3 migration audit](release-audits/0.14.3-migration.md),
subsequently extended to the [complete 0.12–0.14.3 history review](release-audits/0.12-to-0.14.3-review.md). The
legacy 0.13 catalog-planning path was BLOCKED in the published 0.14.3 audit.
Hosted Catalog is now explicitly deferred and default-off. A candidate may mark
that gap DEFERRED only after proving that all required local lifecycle and
historical Catalog preservation checks pass and no remote call is made by
disabled actions. Opt-in legacy 404 is not fixed; re-enabling hosting for
normal use requires renewed compatibility review. Other required gaps remain
release blockers.

1. Review changes to persisted schemas, existing install paths, version IDs,
   approvals, snapshots, local edits, routing, preferences, logs and recovery.
   Add appropriate upgrade cases before release; the baseline suite is a floor,
   not proof of every historical schema or native host.
2. Confirm the latest stable GitHub release, then update
   [the pinned baseline ledger](release-migration-baselines.json) with its
   official wheel digest and additional affected supported versions. Repository-only
   version snapshots (0.12.0 and 0.12.1) are rebuilt from pinned commits and
   verified against pinned reproducible wheel digests; they are not official releases. Do not
   silently substitute a source build or discard a failing historical version.
3. Download the exact official wheels into a temporary directory and run the
   installed migration gate on the same candidate built above:

```bash
BASELINES="$(mktemp -d)"
LATEST="$(gh release view --repo ERerGB/SkillTrace --json tagName --jq .tagName)"
python -m pip install build==1.6.1 hatchling==1.33.0 packaging==26.3 pathspec==1.1.1 pluggy==1.7.0 pyproject_hooks==1.3.3 trove-classifiers==2026.9.21.13
python scripts/prepare_release_migration_baselines.py --out "$BASELINES"
node --test services/workspace-registry/test.mjs
python scripts/run_release_migration_audit.py --candidate "$SA_RELEASE_DIST" \
  --baselines "$BASELINES" --latest-tag "$LATEST" --candidate-commit "$(git rev-parse HEAD)" \
  --out release-audit/migration.json --require-release-ready
```

The runner creates history with each historical installed CLI, then upgrades
the same virtual environment without replacing its state. It checks byte/link
preservation, existing IDs, historical trace and consent, selected bytes,
original restoration, named routing conversion where applicable, isolation
and unmanaged/local edits. A same-version baseline is labelled a replay of
the published version, not a historical version transition. It uses inert
fixtures and does not claim real GUI or native-hook acceptance. It also
replays an uninterrupted sequential upgrade chain from the oldest supported
version to the candidate. A passing diagnostic suite may still identify an
actual compatibility blocker. Every release also requires a separate receipt row
using the exact latest stable and candidate wheels in independent installations:
a cooperating old reader reads the instruction, pauses across candidate
activation and a competing old writer, then reads the reference; the new
reader must see the new coherent active version. The lifecycle transaction
sentinel terminates candidate processes at durable pre-activation and
post-commit/pre-return checkpoints against old-wheel-created installations,
then requires coherent recovery and idempotent receipt replay. These checks
do not establish native GUI parity or app-binary downgrade/upgrade-installer
crash recovery; add affected migration and native cases when those contracts
change. The release command requires both test success
and release-readiness PASS; CI retains the blocker in the report.

4. Review the generated `release-audit/migration.md` and JSON report; CI
   publishes the per-OS report in its job summary and retains JSON/Markdown artifacts. Also run affected native
   and Cloudflare staging E2E, and record results in the readiness report.
   The audit must exit successfully and all required rows must have explicit
   evidence for the exact candidate. Failures, missing baseline files,
   untested required historical formats and unknown results block tagging.

## Backup, restore and downgrade gate

The existing historical migration job must also validate the [quiescent
fixture backup and recovery contract](compatibility/upgrade-recovery.md) per
exact baseline (including same-version replay and oldest sequential route).
It verifies original byte/permission/link preservation, missing/partial/
corrupt refusal, interrupted staging, copied-workspace authority refusal,
original-object recovery, stale checkpoint refusal, and a new approved
portable-release enrollment with reviewed content. The release summary
requires the bounded backup receipt independently of the process-boundary
gate. Neither gate certifies real-user whole-state replacement, cross-host
grant transport or arbitrary state downgrade. A retained release is not a
transport for approvals or credentials.

## Candidate support matrix

The required release contract summary generates the [component/host support
matrix](compatibility/support-matrix.md) from the same wheel, commit and
actual lane receipts, including mixed historical hook/core controls and
native host/platform evidence. Retain the `release-support-matrix` CI artifact
as part of the existing release materials: JSON and both English and Chinese
Markdown. If the candidate exposes a native Windows capability, its exact
native receipt is required; do not substitute an earlier or separately
numbered candidate's results. Missing or mismatched platform evidence
blocks the support matrix. Explicit unverified, limited, unsupported and
deferred capabilities remain visible and cannot become supported just by
publishing a wheel. The later full release asset/provenance gate (#113) must
bind the published matrix; this is not a separate release or permission.

## Native Windows and feedback gate

The required release-contract summary verifies the native Windows job against
the *same retained universal wheel* from the distribution lane. Native Windows
must install the candidate and pass the supported read-only capability checks,
both the branded and legacy CLI entry points, the explicit pre-mutation refusal
of unsupported managed operations, and offline/denied feedback submission.
This is a bounded capability contract, not full Windows managed-lifecycle support:
do not advertise Windows transaction, rollback or snapshot parity until a safe
native backend and its corresponding acceptance tests exist.

Feedback is optional and consented. Worker schema, validation, idempotency,
rate bounds, authorization and retention tests are required alongside client
package/CLI tests. A passing local test is not a verified public inbox.


## Logs and version-bound documentation gate

Use the scanner from the same candidate checkout for each isolated release command,
including source/coverage/build/installed E2E and migration. Example:

```bash
python scripts/release_log_gate.py --label unit --out release-audit/unit-log.json -- \
  python -m coverage run -m unittest discover -s tests -v
python scripts/release_docs_gate.py --candidate "$SA_RELEASE_DIST" \
  --commit "$(git rev-parse HEAD)" --out release-audit/docs
```

CI retains the tested wheel and sdist and requires a single wheel digest across smoke, installed E2E on both OSes, native transport, both migration audits and the documentation manifest. The final contract job refuses incomplete, failed or mismatched evidence before approval. Publish the retained bytes, not an independently rebuilt artifact.

The wrapper preserves subprocess exit status and scans bounded UTF-8 output for
unhandled exceptions, runtime/resource/deprecation warnings and common
credential-shaped strings. It records only rule names, line numbers and output
digest in the JSON receipt; suspected credential output is suppressed. It does
not claim complete secret detection or scan real user logs. CI scans build and
test commands; test harness negative cases are not blanket exceptions. New
blocking evidence must be fixed rather than ignored. Three exact pip vendor
deprecation diagnostics observed in CPython 3.12 disposable installation/historical venvs
are recorded as advisory; product warnings and all other matching warnings
remain hard failures. Reassess when the pip toolchain changes.

Include the generated `skilltrace-docs-VERSION.zip` and
`release-docs-manifest.json` alongside the exact wheel and sdist. The manifest
binds public source-file digests, candidate commit and tested wheel SHA-256.
Validate the existing public-site publisher against this archive in a preview
before publication. Serve the same manifest at `/release-docs-manifest.json`
alongside the existing `/docs-release.json` from the OSS Traffic Ops
publisher, which binds the exact source commit and rendered page byte hashes. Do not advertise
a new stable version before both its package and documentation are ready.

```bash
python scripts/release_docs_gate.py --manifest release-audit/docs/release-docs-manifest.json \
  --site "$DOCS_PREVIEW_ORIGIN" --out release-audit/docs-preview
# After authorized publication of the exact package and docs:
python scripts/release_docs_gate.py --manifest release-audit/docs/release-docs-manifest.json \
  --site https://docs.skilltrace.workers.dev --out release-audit/docs-live
```

The `Release documentation verification` GitHub workflow can verify an
authorized candidate preview by dispatch and runs automatically after a stable
GitHub release is published. Its published job downloads the actual wheel,
sdist, documentation archive and manifest; checks them against the tagged
source and exact hashes; and probes the live site. Pre-release assets must use
a separate preview. A missing preview or stale live site blocks release
readiness/completion, respectively. The current downstream documentation publisher must implement
this contract; the old documentation-revision signal does not establish
publication. Do not republish an unreleased main revision as stable. Record
published artifact SHA-256 readback and the preview/live report; retain the
previous docs revision for rollback. Affected Agent tests require deterministic
native selector, exact read evidence and profile identity; separate semantic
quality benchmarking from binary CI checks.

## Tag

After both gates pass, the completed readiness report is reviewed, and the release commit is on `main`:

```bash
SA_VERSION="$(python -c 'from skills_auditor import __version__; print(__version__)')"
git tag -s "v$SA_VERSION" -m "skills-auditor $SA_VERSION"
git push origin "v$SA_VERSION"
```

Use an annotated tag when signed tags are not available; do not move an existing release tag.

## Publication boundary

The repository builds installable wheel and source artifacts and supports Git URL installation.
It does not currently publish to PyPI automatically. Add a publishing workflow only after the
package index project and trusted-publisher identity are owned and reviewed; do not add a long-lived
upload token merely to automate this step.

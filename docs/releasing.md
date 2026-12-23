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


## Historical data and installation migration gate

This is mandatory for every release. See the root [AGENTS.md](../AGENTS.md)
and the [release readiness report](release-audit-template.md). The first application
was the [retrospective 0.14.3 migration audit](release-audits/0.14.3-migration.md).

1. Review changes to persisted schemas, existing install paths, version IDs,
   approvals, snapshots, local edits, routing, preferences, logs and recovery.
   Add appropriate upgrade cases before release; the baseline suite is a floor,
   not proof of every historical schema or native host.
2. Confirm the latest stable GitHub release, then update
   [the pinned baseline ledger](release-migration-baselines.json) with its
   official wheel digest and additional affected supported versions. Do not
   silently substitute a source build or discard a failing historical version.
3. Download the exact official wheels into a temporary directory and run the
   installed migration gate on the same candidate built above:

```bash
BASELINES="$(mktemp -d)"
LATEST="$(gh release view --repo ERerGB/SkillTrace --json tagName --jq .tagName)"
python -c 'import json; print("\n".join(x["version"] for x in json.load(open("docs/release-migration-baselines.json"))))' |
while read -r version; do
  gh release download "v$version" --repo ERerGB/SkillTrace --pattern "*.whl" --dir "$BASELINES" || exit 1
done
python scripts/run_release_migration_audit.py --candidate "$SA_RELEASE_DIST" \
  --baselines "$BASELINES" --latest-tag "$LATEST" --candidate-commit "$(git rev-parse HEAD)" \
  --out release-audit/migration.json
```

The runner creates history with each released installed CLI, then upgrades
the same virtual environment without replacing its state. It checks byte/link
preservation, existing IDs, historical trace and consent, selected bytes,
original restoration, named routing conversion where applicable, isolation
and unmanaged/local edits. A same-version baseline is labelled a replay of
the published version, not a historical version transition. It uses inert
fixtures and does not claim real GUI or native-hook acceptance.

4. Review the generated `release-audit/migration.md` and JSON report; CI
   publishes the per-OS report in its job summary and retains JSON/Markdown artifacts. Also run affected native
   and Cloudflare staging E2E, and record results in the readiness report.
   The audit must exit successfully and all required rows must have explicit
   evidence for the exact candidate. Failures, missing baseline files,
   untested required historical formats and unknown results block tagging.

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

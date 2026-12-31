#!/usr/bin/env python3
"""Fail when built distributions omit the public integration contract."""

from __future__ import annotations

import argparse
import runpy
import tarfile
import zipfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
VERSION = runpy.run_path(str(PROJECT_ROOT / "skills_auditor" / "_version.py"))["__version__"]


PACKAGE_FILES = {
    "skills_auditor/__init__.py",
    "skills_auditor/__main__.py",
    "skills_auditor/_version.py",
    "skills_auditor/cli.py",
    "skills_auditor/claude_project_prompt.py",
    "skills_auditor/route_links.py",
    "skills_auditor/features.py",
    "skills_auditor/platform_support.py",
    "skills_auditor/entrypoints.py",
    "skills_auditor/upgrade.py",
    "skills_auditor/feedback.py",
    "skills_auditor/workspace/focused_upgrade.py",
    "skills_auditor/domains/__init__.py",
    "skills_auditor/domains/identity.py",
    "skills_auditor/domains/collection.py",
    "skills_auditor/collection_detection.py",
    "skills_auditor/collection_graph.py",
    "skills_auditor/collection_rebuild.py",
    "skills_auditor/collection_handoff.py",
    "skills_auditor/domains/package.py",
    "skills_auditor/domains/evolution.py",
    "skills_auditor/domains/delivery.py",
    "skills_auditor/domains/exit.py",
    "skills_auditor/workspace/handoff.py",
    "skills_auditor/workspace/exit_eligibility.py",
    "skills_auditor/workspace/handoff_inspection.py",
    "skills_auditor/workspace/handoff_journal.py",
    "skills_auditor/workspace/migration_review.py",
    "skills_auditor/protocol.py",
    "skills_auditor/protocol_resources.py",
    "skills_auditor/schemas/protocol-skill-resources-v1.schema.json",
    "skills_auditor/schemas/protocol-relations-v1.schema.json",
    "skills_auditor/environments.py",
    "skills_auditor/integration.py",
    "skills_auditor/ledger.py",
    "skills_auditor/observability.py",
    "skills_auditor/skill_trace.py",
    "skills_auditor/plugin_readiness.py",
    "skills_auditor/resource_scope.py",
    "skills_auditor/handbook_pilot.py",
    "skills_auditor/state_machine.py",
    "skills_auditor/workspace/__init__.py",
    "skills_auditor/workspace/common.py",
    "skills_auditor/workspace/catalog.py",
    "skills_auditor/workspace/directory.py",
    "skills_auditor/workspace/inventory.py",
    "skills_auditor/workspace/dependencies.py",
    "skills_auditor/schemas/workspace-skill-dependencies-v1.schema.json",
    "skills_auditor/workspace/registry.py",
    "skills_auditor/workspace/routing.py",
    "skills_auditor/workspace/routing_guard.py",
    "skills_auditor/workspace/routing_node.py",
    "skills_auditor/workspace/sources.py",
    "skills_auditor/workspace/source_identity.py",
    "skills_auditor/workspace/providers.py",
    "skills_auditor/workspace/node.py",
    "skills_auditor/workspace/service.py",
    "skills_auditor/workspace/worker.py",
    "skills_auditor/workspace/cli.py",
    "skills_auditor/workspace/grok.py",
    "skills_auditor/schemas/workspace-declaration-v1.schema.json",
    "skills_auditor/lifecycle/__init__.py",
    "skills_auditor/lifecycle/batch.py",
    "skills_auditor/lifecycle/capture.py",
    "skills_auditor/lifecycle/common.py",
    "skills_auditor/lifecycle/context.py",
    "skills_auditor/lifecycle/cli.py",
    "skills_auditor/lifecycle/engine.py",
    "skills_auditor/lifecycle/guards.py",
    "skills_auditor/lifecycle/locking.py",
    "skills_auditor/lifecycle/incidents.py",
    "skills_auditor/lifecycle/invocation.py",
    "skills_auditor/lifecycle/pending.py",
    "skills_auditor/lifecycle/repository.py",
    "skills_auditor/lifecycle/retention.py",
    "skills_auditor/lifecycle/snapshots.py",
    "skills_auditor/lifecycle/status.py",
    "skills_auditor/schemas/error-v1.schema.json",
    "skills_auditor/schemas/integration-plan-v1.schema.json",
    "skills_auditor/schemas/integration-receipt-v1.schema.json",
    "skills_auditor/schemas/integration-spec-v1.schema.json",
    "skills_auditor/schemas/integration-verification-v1.schema.json",
    "skills_auditor/schemas/lifecycle-status-v1.schema.json",
    "skills_auditor/schemas/lifecycle-core-v1.schema.json",
    "skills_auditor/schemas/lifecycle-batch-v1.schema.json",
    "skills_auditor/schemas/lifecycle-capture-evidence-v1.schema.json",
    "skills_auditor/schemas/lifecycle-incident-v1.schema.json",
    "skills_auditor/schemas/lifecycle-incident-list-v1.schema.json",
    "skills_auditor/schemas/lifecycle-investigation-v1.schema.json",
    "skills_auditor/schemas/lifecycle-invocation-v1.schema.json",
    "skills_auditor/schemas/lifecycle-retention-plan-v1.schema.json",
    "skills_auditor/schemas/lifecycle-retention-receipt-v1.schema.json",
}


def only_match(root: Path, pattern: str) -> Path:
    matches = sorted(root.glob(pattern))
    if len(matches) != 1:
        raise SystemExit(f"expected one {pattern!r} in {root}, found {len(matches)}")
    return matches[0]


def check_wheel(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = PACKAGE_FILES - names
        if missing:
            raise SystemExit(f"wheel is missing: {sorted(missing)}")
        metadata_name = only_name(names, ".dist-info/METADATA")
        entry_points_name = only_name(names, ".dist-info/entry_points.txt")
        license_name = only_name(names, ".dist-info/licenses/LICENSE")
        metadata = archive.read(metadata_name).decode("utf-8")
        entry_points = archive.read(entry_points_name).decode("utf-8")
        archive.read(license_name)

    required_metadata = {
        f"Version: {VERSION}",
        "License-Expression: LicenseRef-Skills-Auditor-1.0",
        "License-File: LICENSE",
    }
    for line in required_metadata:
        if line not in metadata:
            raise SystemExit(f"wheel metadata is missing {line!r}")
    if "skills-audit = skills_auditor.cli:main" not in entry_points:
        raise SystemExit("wheel entry points do not expose skills-audit")
    if "skilltrace = skills_auditor.entrypoints:skilltrace_main" not in entry_points:
        raise SystemExit("wheel entry points do not expose skilltrace")


def only_name(names: set[str], suffix: str) -> str:
    matches = sorted(name for name in names if name.endswith(suffix))
    if len(matches) != 1:
        raise SystemExit(f"expected one archive member ending in {suffix!r}")
    return matches[0]


def check_sdist(path: Path) -> None:
    prefix = f"skills_auditor-{VERSION}/"
    required = {prefix + name for name in PACKAGE_FILES}
    required.update(
        {
            prefix + "LICENSE",
            prefix + "SECURITY.md",
            prefix + "scripts/release_dependency_inventory.py",
            prefix + "scripts/release_regression_gate.py",
            prefix + "scripts/regression_triage.py",
            prefix + "docs/compatibility/regression-ledger-v1.json",
            prefix + "docs/compatibility/release-dependency-history.json",
            prefix + "scripts/release_artifact_provenance.py",
            prefix + "README.md",
            prefix + "scripts/release_log_gate.py",
            prefix + "scripts/windows_compat_gate.py",
            prefix + "scripts/test_groups/focused_upgrade_gate.py",
            prefix + "services/feedback/worker.mjs",
            prefix + "services/feedback/worker-core.mjs",
            prefix + "services/feedback/inbox.mjs",
            prefix + "services/feedback/wrangler.example.jsonc",
            prefix + "services/feedback/workerd_gate.py",
            prefix + "services/feedback/fixture.json",
            prefix + "services/feedback/test.mjs",
            prefix + "tests/test_windows_platform_support.py",
            prefix + "scripts/release_docs_gate.py",
            prefix + "scripts/release_evidence_set.py",
            prefix + "scripts/test_groups/native_transport_gate.py",
            prefix + "tests/test_release_evidence_gates.py",
            prefix + "SKILL.md",
            prefix + "docs/resource-scopes.md",
            prefix + "e2e_tests/test_installed_resource_scope.py",
            prefix + "e2e_tests/test_installed_product_features.py",
            prefix + "e2e_tests/test_installed_collection_handoff.py",
            prefix + "tests/test_collection_handoff.py",
            prefix + "experiments/scenario-release-pilot/collection_native_preview.py",
            prefix + "tests/test_product_features.py",
            prefix + ".claude-plugin/marketplace.json",
            prefix + "plugins/skill-trace-claude/.claude-plugin/plugin.json",
            prefix + "plugins/skill-trace-claude/hooks/hooks.json",
            prefix + "plugins/skill-trace-claude/skills/skill-trace/SKILL.md",
            prefix + "plugins/skill-trace/.codex-plugin/plugin.json",
            prefix + "plugins/skill-trace/hooks/hooks.json",
            prefix + "plugins/skill-trace/scripts/sensor_hook.py",
            prefix + "plugins/skill-trace/skills/skill-trace/SKILL.md",
            prefix + ".agents/plugins/marketplace.json",
            prefix + "docs/skill-trace.md",
            prefix + "docs/handbook-pilot.md",
            prefix + "docs/handbook-calibration.md",
            prefix + "config/skills-auditor.integration.example.json",
            prefix + "docs/integration-contract.md",
            prefix + "docs/managed-lifecycle.md",
            prefix + "docs/workspace-management.md",
            prefix + "docs/grok-environments.md",
            prefix + "config/skills-auditor.workspace.example.json",
            prefix + "e2e_tests/test_installed_workspace.py",
            prefix + "docs/lifecycle-goal.md",
            prefix + "docs/lifecycle-state-model.md",
            prefix + "docs/lifecycle-model-verification.md",
            prefix + "docs/lifecycle-trace-alignment.md",
            prefix + "docs/releasing.md",
            prefix + "docs/vendir-integration.md",
            prefix + "docs/releases/0.9.0.md",
            prefix + "docs/releases/0.10.0.md",
            prefix + "config/potology-vendir/vendir.yml",
            prefix + "config/potology-vendir/vendir.lock.yml",
            prefix + "config/potology-vendir/skills-auditor.json",
            prefix + "experiments/vendir-potology/CLOUD.md",
            prefix + "tests/test_integration_dependencies.py",
            prefix + "scripts/check_distribution.py",
            prefix + "scripts/check_markdown.py",
            prefix + "scripts/run_artifact_tests.py",
            prefix + "AGENTS.md",
            prefix + "docs/release-audit-template.md",
            prefix + "docs/release-migration-baselines.json",
            prefix + "scripts/run_release_migration_audit.py",
            prefix + "scripts/prepare_release_migration_baselines.py",
            prefix + "scripts/test_groups/historical_migration.py",
            prefix + "smoke_tests/test_installed_distribution.py",
            prefix + "e2e_tests/test_installed_cli_lifecycle.py",
            prefix + "e2e_tests/test_installed_managed_lifecycle.py",
            prefix + "e2e_tests/test_installed_lifecycle_trace.py",
            prefix + "tests/test_integration.py",
            prefix + "tests/test_lifecycle_schemas.py",
            prefix + "tests/test_lifecycle_batch_schemas.py",
            prefix + "tests/test_lifecycle_docs.py",
            prefix + "tests/lifecycle_model.py",
            prefix + "tests/test_lifecycle_model_context.py",
            prefix + "tests/test_lifecycle_model_sequences.py",
            prefix + "tests/test_lifecycle_model_retention.py",
            prefix + "tests/test_lifecycle_capture.py",
            prefix + "tests/test_lifecycle_capture_consumers.py",
            prefix + "tests/test_lifecycle_trace_cli.py",
        }
    )
    with tarfile.open(path, "r:gz") as archive:
        names = set(archive.getnames())
    missing = required - names
    if missing:
        raise SystemExit(f"source distribution is missing: {sorted(missing)}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    wheel = only_match(args.dist, "skills_auditor-*.whl")
    sdist = only_match(args.dist, "skills_auditor-*.tar.gz")
    check_wheel(wheel)
    check_sdist(sdist)
    print(f"checked {wheel.name} and {sdist.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Require one exact candidate across all installed artifact evidence lanes."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from run_artifact_tests import resolve_wheel, wheel_version
from release_upgrade_contract import require as require_upgrade_evidence
from release_backup_contract import require as require_backup_evidence


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def record(dist, commit):
    wheel = resolve_wheel(dist)
    return {"version": wheel_version(wheel), "commit": commit,
            "wheel_sha256": digest(wheel)}


WINDOWS_REQUIRED_CHECKS = frozenset({
    "isolated-venv",
    "candidate-wheel-install",
    "pip-check",
    "console-script-version",
    "module-version",
    "brand-alias-version",
    "brand-alias-audit",
    "brand-alias-no-privilege-bypass",
    "help",
    "managed-help",
    "workspace-help",
    "metadata",
    "audit",
    "discovery",
    "feature-flags",
    "capture-status",
    "capture-check",
    "feedback-offline-preview",
    "feedback-disabled-send-refusal",
    "feedback-unapproved-send-refusal",
    "managed-plan-refusal",
    "workspace-registry-refusal",
    "workspace-status-refusal",
    "retention-refusal",
    "metadata-write-refusal",
    "capture-enable-refusal",
    "drift-fetch-refusal",
    "protocol-refusal",
    "resource-scope-refusal",
    "no-managed-effects",
})


FOCUSED_REQUIRED_CHECKS = frozenset({
    'old installed CLI activates both',
    'historical personal bytes reside in the active native path',
    'ordinary stale declaration would roll back beta',
    'reviewed focus exactly one changed and one explicitly preserved',
    'unrelated declaration divergence visible',
    'candidate applies exact reviewed ID',
    'unrelated installed identity, version, grant and state unchanged',
    'selected installed identity preserved',
    'native target actually reads new and retained bytes',
    'effective installation state verifies',
    'replay has no unrelated effects',
    'scoped inverse retains outside-scope installation',
    'inverse restores selected version without rolling back personal beta',
    'same-name global alias blocks before another install',
    'candidate source, CLI and actual registered worker bytes align',
    'older package digest distinguishes stale versus same-byte replay',
    'synthetic stale legacy route blocks without execution',
    'candidate wheel payload equals observed running package',
    'old wheel payload equals observed historical CLI',
    'old versus candidate identity determines entrypoint alignment',
    'no capture settings created or hook trust granted',
})


FEEDBACK_REQUIRED_CHECKS = frozenset({
    'local_runner_available',
    'local_node_available',
    'reviewed_local_configuration',
    'pinned_wrangler_version',
    'node_external_socket_guard',
    'worker_files_byte_identical',
    'boot_disabled',
    'disabled_public_admission',
    'disabled_admin_readable_empty',
    'admin_wrong_secret_denied',
    'stop_disabled',
    'boot_enabled',
    'canonical_fixture_admitted',
    'exact_duplicate_same_receipt',
    'tampered_payload_denied',
    'oversize_payload_denied',
    'admin_exact_private_report',
    'source_admission_limit',
    'stop_enabled',
    'boot_retained',
    'persistent_idempotent_receipt',
    'persistent_private_readback',
    'stop_retained',
    'original_worker_sources_unchanged',
})
FEEDBACK_SOURCE_FILES = ('worker.mjs', 'worker-core.mjs', 'inbox.mjs', 'wrangler.example.jsonc', 'fixture.json', 'workerd_gate.py')


def verify(root, commit):
    distribution = root / "release-docs-and-distribution-evidence"
    manifest = read(distribution / "docs/release-docs-manifest.json")
    version = manifest["version"]
    sha = manifest["wheel_sha256"]
    if manifest["commit"] != commit or not re.fullmatch(r"[a-f0-9]{64}",sha):
        raise ValueError("invalid candidate manifest identity")
    candidate = distribution / "candidate"
    actual = record(candidate, commit)
    sdist = candidate / ("skills_auditor-" + version + ".tar.gz")
    if actual != {"version":version,"commit":commit,"wheel_sha256":sha} or digest(sdist) != manifest["sdist_sha256"]:
        raise ValueError("distribution bytes differ from manifest")
    lanes = [("release-logs-smoke", ("build","smoke")),
             ("release-logs-e2e-ubuntu-latest", ("build","e2e")),
             ("release-logs-e2e-macos-latest", ("build","e2e")),
             ("release-windows-native", ("windows-native",)),
             ("release-focused-upgrade", ("upgrade-install","focused-upgrade"))]
    for name,_ in lanes:
        if read(root / name / "candidate-wheel.json") != actual:
            raise ValueError("candidate mismatch: " + name)
    native = read(root / "release-native-transport/native-transport.json")
    if native["status"] != "PASS" or native["candidate_version"] != version or native["wheel_sha256"] != sha:
        raise ValueError("native transport candidate mismatch or failure")
    windows = read(root / "release-windows-native/windows-native.json")
    windows_checks = windows.get("checks", [])
    windows_names = [row.get("name") for row in windows_checks]
    if (windows.get("schema_version") != "skilltrace-windows-native-gate/v1" or
        windows.get("status") != "passed" or windows.get("wheel", {}).get("sha256") != sha or
        windows.get("wheel", {}).get("name") != resolve_wheel(candidate).name or
        windows.get("platform") != "win32" or not str(windows.get("python","")).startswith("3.14.") or
        len(windows_names) != len(WINDOWS_REQUIRED_CHECKS) or set(windows_names) != WINDOWS_REQUIRED_CHECKS or
        any(row.get("passed") is not True for row in windows_checks) or
        windows.get("summary") != {"passed":len(WINDOWS_REQUIRED_CHECKS),"failed":0,"total":len(WINDOWS_REQUIRED_CHECKS)}):
        raise ValueError("native Windows candidate mismatch or failure")
    ledger = read(Path(__file__).resolve().parents[1] / "docs/release-migration-baselines.json")
    focused = read(root / "release-focused-upgrade/focused-upgrade.json")
    focused_checks = focused.get("checks", [])
    digest_keys = ("old_package_sha256", "candidate_package_sha256", "candidate_cli_sha256")
    if (focused.get("schema_version") != "skilltrace-focused-upgrade-gate/v1" or
        focused.get("status") != "passed" or focused.get("candidate_version") != version or
        focused.get("candidate_wheel_sha256") != sha or focused.get("old_wheel_sha256") != ledger[-1]["sha256"] or
        focused.get("count") != len(FOCUSED_REQUIRED_CHECKS) or
        len(focused_checks) != len(FOCUSED_REQUIRED_CHECKS) or set(focused_checks) != FOCUSED_REQUIRED_CHECKS or
        any(not re.fullmatch(r"[a-f0-9]{64}", focused.get(key,"")) for key in digest_keys) or
        focused.get("replay_identity") != ("same_package" if focused.get("old_package_sha256")==focused.get("candidate_package_sha256") else "different_package") or
        focused.get("native_agent_read") != "unverified"):
        raise ValueError("focused upgrade candidate mismatch or failure")
    feedback = read(root / "release-feedback-service/feedback-workerd.json")
    feedback_checks = feedback.get("checks", [])
    feedback_names = [row.get("id") for row in feedback_checks]
    source_dir = Path(__file__).resolve().parents[1] / "services/feedback"
    expected_source = {name:digest(source_dir/name) for name in FEEDBACK_SOURCE_FILES}
    if (feedback.get("schema_version") != "skilltrace-feedback-workerd-gate/v1" or
        feedback.get("status") != "pass" or feedback.get("wrangler_version") != "4.169.1" or
        feedback.get("source_sha256") != expected_source or feedback.get("error") is not None or
        len(feedback_names) != len(FEEDBACK_REQUIRED_CHECKS) or set(feedback_names) != FEEDBACK_REQUIRED_CHECKS or
        any(row.get("status") != "pass" for row in feedback_checks)):
        raise ValueError("feedback Workerd source or required checks mismatch")
    lanes.append(("release-feedback-service", ("feedback-worker","feedback-workerd")))
    for os in ("ubuntu-latest","macos-latest"):
        name = "release-migration-"+os
        report = read(root / name / "migration.json")
        if (report["status"] != "PASS" or report["release_readiness"] != "PASS" or
            report["candidate_version"] != version or report["candidate_commit"] != commit or
            report["candidate_sha256"] != sha):
            raise ValueError("migration evidence mismatch or failure: " + name)
        require_upgrade_evidence(report, ledger)
        if report.get("backup_gate") != require_backup_evidence(report, ledger):
            raise ValueError("backup evidence summary differs: " + name)
        lanes.append((name, ("build","registry","migration")))
    lanes.extend(("release-logs-unit-"+py,("unit","coverage")) for py in ("3.9","3.10","3.11","3.12","3.13","3.14"))
    lanes.extend([("release-logs-replica",("replica","turn")),
                  ("release-logs-compatibility",("contracts","install","compatibility")),
                  ("release-native-transport",("build","native-transport")),
                  ("release-docs-and-distribution-evidence",("build","distribution","markdown","docs"))])
    for name, labels in lanes:
        for label in labels:
            receipt = read(root / name / (label+"-log.json"))
            if receipt["status"] != "PASS" or receipt["exit_code"] != 0 or any(not f.get("advisory") for f in receipt["findings"]):
                raise ValueError("blocking or missing log evidence: "+name+"/"+label)
    return {"status":"PASS","commit":commit,"version":version,"wheel_sha256":sha,
            "sdist_sha256":manifest["sdist_sha256"],"verified_log_receipts":sum(len(labels) for _,labels in lanes)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action", required=True)
    for name in ("record","check"):
        cmd=sub.add_parser(name)
        cmd.add_argument("--input",type=Path,required=True)
        cmd.add_argument("--commit",required=True)
        cmd.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    result=record(a.input,a.commit) if a.action=="record" else verify(a.input,a.commit)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()

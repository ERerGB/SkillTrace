#!/usr/bin/env python3
"""Require one exact candidate across all installed artifact evidence lanes."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from run_artifact_tests import resolve_wheel, wheel_version
from release_upgrade_contract import require as require_upgrade_evidence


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
             ("release-windows-native", ("windows-native",))]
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
    for os in ("ubuntu-latest","macos-latest"):
        name = "release-migration-"+os
        report = read(root / name / "migration.json")
        if (report["status"] != "PASS" or report["release_readiness"] != "PASS" or
            report["candidate_version"] != version or report["candidate_commit"] != commit or
            report["candidate_sha256"] != sha):
            raise ValueError("migration evidence mismatch or failure: " + name)
        require_upgrade_evidence(report, ledger)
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

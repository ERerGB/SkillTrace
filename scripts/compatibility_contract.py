#!/usr/bin/env python3
"""Validate the declared public contract and source identities without writes.

This checks classification, evidence locators, and the package/plugin names.
Behavioral claims are separately enforced by installed-wheel migration tests.
"""
import argparse
import json
from pathlib import Path
import re
from compatibility_inventory import LEDGER, ROOT

DIRECTORY = ROOT / "docs/compatibility"
CLASSES = {"stable", "compatibility_reviewed", "experimental", "internal", "deferred",
           "security_corrected", "deprecated", "removed"}
STATUSES = {"PASS_BOUNDED", "BLOCKED", "DEFERRED", "UNVERIFIED"}
REQUIRED_IDS = {"package-command", "python-version", "skill-plugin-identities", "historical-cli",
                "machine-errors", "workspace-declaration", "schema-files", "retained-state",
                "security-private-target", "catalog-legacy", "handbook-pilot", "domain-facades",
                "integration-methods", "native-runtime"}


def read(path):
    return json.loads(path.read_text())


def source_names(root):
    def one(path):
        text = (root / path).read_text()
        match = re.search(r"^name:\s*(\S+)", text, re.M)
        if not match:
            raise ValueError("unavailable Skill identity: " + str(path))
        return match.group(1)
    manifest = read(root / "plugins/skill-trace/.codex-plugin/plugin.json")
    return {"root_skill": one("SKILL.md"), "plugin": manifest["name"],
            "plugin_skill": one("plugins/skill-trace/skills/skill-trace/SKILL.md"),
            "plugin_version": manifest["version"]}


def verify(root=ROOT):
    directory = root / "docs/compatibility"
    data = read(directory / "public-contract-v1.json")
    history = read(directory / "native-identity-source-history.json")
    ledger = read(root / "docs/release-migration-baselines.json")
    if data["schema_version"] != 1 or data["baseline_floor"] != ledger[0]["version"]:
        raise ValueError("contract floor does not match the pinned ledger")
    entries = data["entries"]
    indexed = {row["id"]: row for row in entries}
    if len(indexed) != len(entries) or not REQUIRED_IDS <= set(indexed):
        raise ValueError("missing or duplicate contract identity")
    versions = {item["version"] for item in ledger}
    for row in entries:
        if row["stability"] not in CLASSES or row["status"] not in STATUSES:
            raise ValueError("unsupported classification or evidence status")
        if row["observed_since"] not in versions or not all(row[key] for key in
                ("owner", "boundary", "symbols", "change_policy", "evidence")):
            raise ValueError("incomplete contract row: " + row["id"])
        for relative in row["evidence"]:
            path = (directory / relative).resolve()
            if root.resolve() not in path.parents or not path.is_file():
                raise ValueError("missing or external contract evidence: " + relative)
    if indexed["catalog-legacy"]["status"] != "DEFERRED":
        raise ValueError("legacy hosted catalog requires reviewed migration before status change")
    if indexed["domain-facades"]["stability"] != "internal":
        raise ValueError("internal domain facade cannot silently become a public SDK")
    if indexed["security-private-target"]["stability"] != "security_corrected":
        raise ValueError("unsafe historical private access is not compatible behavior")
    source_rows = history["entries"]
    if [i["version"] for i in source_rows] != [i["version"] for i in ledger]:
        raise ValueError("source identifier history and pinned ledger differ")
    names = source_names(root)
    for row, pin in zip(source_rows, ledger):
        if not re.fullmatch(r"[0-9a-f]{40}", row["commit"]) or (
                pin["kind"] == "source-build" and row["commit"] != pin["commit"]):
            raise ValueError("source history commit is not tied to the baseline")
        if any(row[key] != names[key] for key in ("root_skill","plugin","plugin_skill")):
            raise ValueError("historical Skill or plugin identity changed")
    return {"status": "PASS_BOUNDED", "scope": "classification-evidence-locators-and-source-identities",
            "entries": len(entries), "baseline_source_rows": len(source_rows), "candidate_names": names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = verify()
    args.out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print("Validated", result["entries"], "classified contract rows and", result["baseline_source_rows"], "historical source identity rows")


if __name__ == "__main__":
    main()

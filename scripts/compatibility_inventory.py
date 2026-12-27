#!/usr/bin/env python3
"""Inventory actual pinned wheel contents, without importing or executing old code.

This is candidate discovery, NOT a public API guarantee or behavioral PASS.
A parser registration is grouped by its module and literal name; dynamic
subcommands/arguments are intentionally not inferred. Run installed-package
compatibility tests separately.
"""
import argparse
import ast
import configparser
import hashlib
import json
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "docs/release-migration-baselines.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(wheel, expected):
    raw = wheel.read_bytes()
    if sha(raw) != expected["sha256"]:
        raise ValueError("historical wheel digest mismatch: " + expected["version"])
    with ZipFile(wheel) as archive:
        paths = archive.namelist()
        if len(paths) != len(set(paths)):
            raise ValueError("duplicate wheel entries")
        def metadata(suffix):
            names = [p for p in paths if p.endswith(".dist-info/" + suffix)]
            if len(names) != 1:
                raise ValueError("expected a single wheel " + suffix)
            return archive.read(names[0])
        meta = BytesParser().parsebytes(metadata("METADATA"))
        if meta["Version"] != expected["version"] or meta["Name"].lower().replace("_", "-") != "skills-auditor":
            raise ValueError("historical wheel identity mismatch")
        entries = configparser.ConfigParser()
        entries.read_string(metadata("entry_points.txt").decode())
        commands = set()
        schemas = {}
        for path in paths:
            if not path.startswith("skills_auditor/"):
                continue
            if "/schemas/" in path and path.endswith(".json"):
                schemas[path] = sha(archive.read(path))
            if path.endswith(".py"):
                tree = ast.parse(archive.read(path), filename=path)
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "add_parser" and node.args
                            and isinstance(node.args[0], ast.Constant)
                            and isinstance(node.args[0].value, str)):
                        commands.add((path, node.args[0].value))
        return {
            **expected,
            "requires_python": meta["Requires-Python"],
            "requires_dist": sorted(meta.get_all("Requires-Dist", [])),
            "license": meta.get("License-Expression") or meta.get("License"),
            "console_scripts": dict(entries["console_scripts"]),
            "literal_parser_registrations": [list(item) for item in sorted(commands)],
            "schema_files": dict(sorted(schemas.items())),
        }


def compare(old, new):
    old_commands = {tuple(x) for x in old["literal_parser_registrations"]}
    new_commands = {tuple(x) for x in new["literal_parser_registrations"]}
    old_schemas = old["schema_files"]
    new_schemas = new["schema_files"]
    return {
        "from": old["version"], "to": new["version"],
        "missing_console_scripts": sorted(set(old["console_scripts"]) - set(new["console_scripts"])),
        "changed_console_targets": sorted(k for k in old["console_scripts"].keys() & new["console_scripts"].keys()
                                          if old["console_scripts"][k] != new["console_scripts"][k]),
        "missing_parser_registrations": [list(x) for x in sorted(old_commands - new_commands)],
        "added_parser_registrations": [list(x) for x in sorted(new_commands - old_commands)],
        "missing_schema_files": sorted(old_schemas.keys() - new_schemas.keys()),
        "added_schema_files": sorted(new_schemas.keys() - old_schemas.keys()),
        "changed_schema_files": sorted(k for k in old_schemas.keys() & new_schemas.keys()
                                       if old_schemas[k] != new_schemas[k]),
    }


def collect(baselines, ledger):
    versions = [x["version"] for x in ledger]
    if len(versions) != len(set(versions)) or versions[0] != "0.12.0":
        raise ValueError("invalid history ledger")
    records = []
    for item in ledger:
        wheel = baselines / ("skills_auditor-" + item["version"] + "-py3-none-any.whl")
        records.append(inventory(wheel, item))
    return {
        "schema_version": 1,
        "scope": "static-pinned-wheel-discovery-not-behavior-or-public-contract",
        "historical_versions": records,
        "adjacent_deltas": [compare(a, b) for a, b in zip(records, records[1:])],
        "initial_to_latest": compare(records[0], records[-1]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baselines", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = collect(args.baselines, json.loads(LEDGER.read_text()))
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("Inventoried", len(result["historical_versions"]), "pinned historical wheels; static evidence only")


if __name__ == "__main__":
    main()

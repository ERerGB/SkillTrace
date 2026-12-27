#!/usr/bin/env python3
"""Build a versioned, deduplicated historical CLI parser surface inventory.

Operational default/choice/flag changes are retained. Argparse's private
required flag for an optional positional (nargs "*" or "?") differs in
CPython patch versions, so normalize only that semantically optional case.
This records observed construction, not tested support of every command.
"""
import argparse
import hashlib
import json
from pathlib import Path
from compatibility_inventory import LEDGER


def read(path):
    return json.loads(path.read_text())


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_action(action):
    result = dict(action)
    if (action.get("kind") != "subparsers" and not action.get("flags") and
            action.get("nargs") in ("*", "?")):
        result["required"] = False
    return result


def inventory(receipt_dir, ledger):
    paths = {}
    versions = []
    for item in ledger:
        version = item["version"]
        receipt = read(receipt_dir / ("parser-" + version + ".json"))
        if receipt["version"] != version or receipt["wheel_sha256"] != item["sha256"]:
            raise ValueError("parser receipt not bound to pinned version: " + version)
        versions.append({"version": version, "wheel_sha256": item["sha256"]})
        for path, actions in receipt["parser_paths"].items():
            normalized = [normalize_action(action) for action in actions]
            digest = hashlib.sha256(canonical(normalized).encode()).hexdigest()
            record = paths.setdefault(path, {"first_observed": version, "version_to_variant": {}, "variants": {}})
            record["version_to_variant"][version] = digest
            record["variants"].setdefault(digest, normalized)
    return {"schema_version": 1, "scope": "observed-historical-cli-parser-actions-not-complete-stability-guarantee",
            "versions": versions, "paths": paths}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = inventory(args.receipts, read(LEDGER))
    args.out.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    print("Inventoried", len(result["paths"]), "historical parser paths from", len(result["versions"]), "pinned versions")


if __name__ == "__main__":
    main()

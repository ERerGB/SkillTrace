#!/usr/bin/env python3
"""Read-only historical declaration consumer and Python version import probe.

Call the exact installed parser on synthetic values. The internal parser is
the implementation under test, not a public SDK or an installation operation.
"""
import argparse
import copy
import json
from pathlib import Path

from compatibility_parser_probe import exact_installation

BASE = {"schema_version": "skills-auditor-workspace-declaration/v1", "baseline": ["alpha"]}
EXTENSIONS = {
    "portable_identity": {"skill_ids": {"alpha": "11111111-1111-4111-8111-111111111111"}},
    "dependency_paths": {"dependency_files": {"document": "docs/reference.md"}},
    "shared_discovery": {"cursor_shared_discovery": True},
}
INVALID = {
    "unknown_field": {"unexpected_new_field": True},
    "path_escape": {"dependency_files": {"document": "../private.md"}},
    "duplicate_baseline": {"baseline": ["alpha", "alpha"]},
    "duplicate_identity": {"skill_ids": {"alpha": "11111111-1111-4111-8111-111111111111",
                                        "beta": "11111111-1111-4111-8111-111111111111"}},
}


def fixtures():
    cases = {"old_minimal": dict(BASE), "old_override": {**BASE, "overrides": {"alpha": None}}}
    cases.update({name: {**BASE, **value} for name, value in EXTENSIONS.items()})
    cases.update({name: {**BASE, **value} for name, value in INVALID.items()})
    return cases


def observe():
    from skills_auditor import __version__
    from skills_auditor.lifecycle.common import LifecycleError
    from skills_auditor.workspace.common import declaration
    rows = {}
    for name, payload in fixtures().items():
        original = copy.deepcopy(payload)
        try:
            result = declaration(payload)
            rows[name] = {"status": "accepted", "unchanged": payload == original,
                          "result_preserves_content": result == original}
        except LifecycleError as error:
            rows[name] = {"status": "refused", "code": error.code, "exit_code": error.exit_code,
                          "unchanged": payload == original}
    return {"version_import": __version__, "observations": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    version = exact_installation(args.wheel, args.sha256)
    result = observe()
    if result["version_import"] != version:
        raise ValueError("version import differs from exact installed version")
    args.out.write_text(json.dumps({"schema_version": 1, "scope": "declaration-consumer-only",
                                    "wheel_sha256": args.sha256, **result}, sort_keys=True, indent=2) + "\n")
    print("Observed", len(result["observations"]), "declaration consumer cases for", version)


if __name__ == "__main__":
    main()

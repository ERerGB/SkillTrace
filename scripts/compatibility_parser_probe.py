#!/usr/bin/env python3
"""Observe actual argparse contracts of an exact installed package.

Run with the Python interpreter from an isolated installed wheel. This probes
the parser of supported dispatcher paths by stopping at parse_args, before
business operation code. It does not execute an action, test behavior, or
declare a parser surface an externally supported contract.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from zipfile import ZipFile

DISPATCH_ROUTES = (
    ("workspace",), ("lifecycle",), ("skill-trace", "scope"),
    ("handbook-pilot",), ("upgrade",), ("feedback",),
)


class ParserCaptured(BaseException):
    def __init__(self, parser):
        self.parser = parser


def stop_at_parse(parser, *args, **kwargs):
    raise ParserCaptured(parser)


def normalized(value):
    if isinstance(value, Path):
        return {"path": normalized(str(value))}
    if isinstance(value, str):
        for actual, label in ((str(Path.home()), "<HOME>"), (str(Path.cwd()), "<CWD>")):
            if actual != "/" and (value == actual or value.startswith(actual + os.sep)):
                return label + value[len(actual):]
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (list, tuple)):
        return [normalized(x) for x in value]
    if isinstance(value, dict):
        return {str(k): normalized(v) for k, v in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, range):
        return {"range": [value.start, value.stop, value.step]}
    if isinstance(value, (set, frozenset)):
        return sorted((normalized(x) for x in value), key=lambda x: json.dumps(x, sort_keys=True))
    if callable(value):
        return {"callable": getattr(value, "__module__", "") + "." + getattr(value, "__qualname__", type(value).__qualname__)}
    return {"unresolved_type": type(value).__module__ + "." + type(value).__qualname__}


def parser_tree(parser, path=()):
    result = {}
    actions = []
    children = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            children.extend(sorted(action.choices.items()))
            actions.append({"dest": action.dest, "kind": "subparsers", "required": action.required,
                            "choices": sorted(action.choices)})
            continue
        actions.append({
            "dest": action.dest,
            "kind": type(action).__name__,
            "flags": list(action.option_strings),
            "required": action.required,
            "nargs": normalized(action.nargs),
            "default": normalized(action.default),
            "const": normalized(action.const),
            "choices": normalized(action.choices),
            "type": normalized(action.type),
        })
    result[" ".join(path)] = actions
    for name, child in children:
        result.update(parser_tree(child, path + (name,)))
    return result


def capture(cli, route):
    with patch.object(sys, "argv", ["skills-audit", *route, "--help"]), patch.object(
        argparse.ArgumentParser, "parse_args", stop_at_parse
    ):
        try:
            cli.main()
        except ParserCaptured as captured:
            return parser_tree(captured.parser, route)
    raise RuntimeError("dispatcher did not reach intercepted parser: " + " ".join(route))


def exact_installation(wheel, digest):
    import skills_auditor
    raw = wheel.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("wheel digest differs from declared pin")
    package = Path(skills_auditor.__file__).resolve().parent.parent
    with ZipFile(wheel) as archive:
        paths = [p for p in archive.namelist() if p.startswith("skills_auditor/") and not p.endswith("/")]
        if not paths or any((package / p).read_bytes() != archive.read(p) for p in paths):
            raise ValueError("installed wheel package bytes differ")
    return skills_auditor.__version__


def compare_parser_reports(old, candidate):
    """Conservative discovery delta: additive choices/optional flags are not regressions."""
    old_tree, new_tree = old["parser_paths"], candidate["parser_paths"]
    findings, additions = [], []
    def key(action):
        return (action["kind"] == "subparsers", tuple(action.get("flags", [])), action["dest"])
    def index(actions):
        mapping = {key(a): a for a in actions}
        if len(mapping) != len(actions):
            raise ValueError("ambiguous parser action identity")
        return mapping
    for path in sorted(old_tree.keys() & new_tree.keys()):
        left, right = index(old_tree[path]), index(new_tree[path])
        for identity, old_action in left.items():
            new_action = right.get(identity)
            if new_action is None:
                findings.append({"path": path, "dest": old_action["dest"], "reason": "missing-action"})
                continue
            if old_action == new_action:
                continue
            fields = sorted(k for k in old_action.keys() | new_action.keys()
                            if old_action.get(k) != new_action.get(k))
            old_choices, new_choices = old_action.get("choices"), new_action.get("choices")
            if (fields == ["choices"] and isinstance(old_choices, list)
                    and isinstance(new_choices, list) and all(x in new_choices for x in old_choices)):
                additions.append({"path": path, "dest": old_action["dest"],
                                  "choices_added": [x for x in new_choices if x not in old_choices]})
            else:
                findings.append({"path": path, "dest": old_action["dest"], "reason": "changed-action", "fields": fields})
        for identity, action in right.items():
            if identity not in left:
                item = {"path": path, "dest": action["dest"]}
                if action["required"]:
                    findings.append({**item, "reason": "new-required-action"})
                else:
                    additions.append({**item, "reason": "new-optional-action"})
    return {"historical_version": old["version"], "historical_wheel_sha256": old["wheel_sha256"],
            "candidate_version": candidate["version"], "candidate_wheel_sha256": candidate["wheel_sha256"],
            "historical_paths": len(old_tree), "candidate_paths": len(new_tree),
            "missing_paths": sorted(old_tree.keys() - new_tree.keys()),
            "review_findings": findings, "additive_changes": additions}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wheel", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    version = exact_installation(args.wheel, args.sha256)
    from skills_auditor import cli
    tree = capture(cli, ())
    routes = []
    for route in DISPATCH_ROUTES:
        # Child scope is a special dispatcher hidden behind the skill-trace
        # positional action rather than a real argparse subparser.
        if " ".join(route) not in tree and not (route == ("skill-trace", "scope") and "skill-trace" in tree):
            continue
        tree.update(capture(cli, route))
        routes.append(list(route))
    report = {"schema_version": 1, "scope": "installed-parser-construction-not-behavior",
              "version": version, "wheel_sha256": args.sha256,
              "intercepted_routes": routes, "parser_paths": tree}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(f"Observed {len(tree)} parser paths from {version}; no action executed")


if __name__ == "__main__":
    main()

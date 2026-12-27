#!/usr/bin/env python3
"""Candidate-bound dependency declarations, resolved closure and security review."""
import argparse
import email
import hashlib
import importlib.metadata
import json
import pathlib
import platform
import re
import sys
import tarfile
import urllib.request
import zipfile
from datetime import datetime, timezone

ROOT_NAME = "skills-auditor"
OSV_URL = "https://api.osv.dev/v1/querybatch"
SCHEMA = "skilltrace-release-dependencies/v1"


def fail(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def declaration(message):
    return {"name": message["Name"], "version": message["Version"],
            "requires_python": message.get("Requires-Python"),
            "license": message.get("License-Expression") or message.get("License"),
            "requires_dist": sorted(message.get_all("Requires-Dist", [])),
            "provides_extra": sorted(message.get_all("Provides-Extra", []))}


def wheel_declaration(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        fail(len(names) == 1, "wheel needs exactly one metadata file")
        return declaration(email.message_from_bytes(archive.read(names[0])))


def capture(wheel, commit, profile):
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    actual = wheel_declaration(wheel)
    installed = importlib.metadata.distribution(ROOT_NAME)
    fail(declaration(installed.metadata) == actual, "installed project metadata differs from wheel")
    requested = {ROOT_NAME: {""} | ({"test"} if profile == "test" else set())}
    processed = {}
    nodes, edges = {}, set()
    while set(requested) - {k for k in processed if processed[k] == requested[k]}:
        name = sorted(set(requested) - {k for k in processed if processed[k] == requested[k]})[0]
        extras = set(requested[name])
        dist = importlib.metadata.distribution(name)
        nodes[name] = {"name": name, "version": dist.version}
        processed[name] = extras
        for raw in dist.requires or []:
            req = Requirement(raw)
            if req.marker is not None and not any(req.marker.evaluate({"extra": extra}) for extra in extras):
                continue
            fail(req.url is None, "unreviewed direct URL dependency")
            child = canonicalize_name(req.name)
            version = importlib.metadata.version(child)
            fail(req.specifier.contains(version, prereleases=True), "installed dependency outside declaration: " + child)
            edges.add((name, child, str(req), version))
            requested.setdefault(child, {""}).update(req.extras)
    nodes.pop(ROOT_NAME)
    return {"candidate": {"commit": commit, "version": actual["version"], "wheel_sha256": sha(wheel)},
            "profile": profile, "platform": platform.system(), "machine": platform.machine(),
            "python": platform.python_version(), "components": [nodes[x] for x in sorted(nodes)],
            "edges": [{"parent": a, "dependency": b, "declaration": c, "version": d}
                      for a, b, c, d in sorted(edges)]}


def build_declaration(sdist):
    import tomllib
    with tarfile.open(sdist, "r:gz") as archive:
        members = [m for m in archive.getmembers() if m.name.endswith("/pyproject.toml")
                   and m.name.count("/") == 1 and m.isfile()]
        fail(len(members) == 1, "sdist needs exactly one root pyproject")
        content = archive.extractfile(members[0]).read()
    data = tomllib.loads(content.decode("utf-8"))
    return {"build_backend": data["build-system"]["build-backend"],
            "build_requires": sorted(data["build-system"]["requires"]),
            "project_dependencies": sorted(data["project"].get("dependencies", [])),
            "project_optional_dependencies": data["project"].get("optional-dependencies", {}),
            "pyproject_sha256": hashlib.sha256(content).hexdigest()}


def osv_query(components, request=None):
    """Only exact public package names/versions leave the CI environment."""
    queries = [{"package": {"ecosystem": "PyPI", "name": n}, "version": v} for n, v in components]
    def call(payload):
        req = urllib.request.Request(OSV_URL, data=json.dumps(payload).encode(),
                                    headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)
    call = request or call
    result = {tuple(x): set() for x in components}
    pending = list(zip(components, queries))
    seen = set()
    for _ in range(20):
        if not pending:
            break
        response = call({"queries": [q for _, q in pending]})
        rows = response.get("results")
        fail(isinstance(rows, list) and len(rows) == len(pending), "OSV incomplete response")
        missing = []
        for (component, query), row in zip(pending, rows):
            fail(isinstance(row, dict) and set(row) <= {"vulns", "next_page_token"}, "unrecognized OSV result")
            items = row.get("vulns", [])
            fail(isinstance(items, list), "invalid OSV vulnerability result")
            for item in items:
                identifier = item.get("id")
                fail(isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_.:-]+", identifier), "invalid advisory ID")
                result[tuple(component)].add(identifier)
            token = row.get("next_page_token")
            if token:
                fail(isinstance(token, str) and (tuple(component), token) not in seen, "OSV pagination loop")
                seen.add((tuple(component), token))
                missing.append((component, {**query, "page_token": token}))
        pending = missing
    fail(not pending, "OSV pagination incomplete")
    return [{"name": n, "version": v, "advisories": sorted(result[(n, v)])} for n, v in components]


def validate_receipts(receipts, identity):
    expected = {(system, minor, profile) for system, minor in
                [("Linux", "3.9"), ("Linux", "3.10"), ("Linux", "3.11"),
                 ("Linux", "3.12"), ("Linux", "3.13"), ("Linux", "3.14"),
                 ("Darwin", "3.12"), ("Windows", "3.14")] for profile in ("runtime", "test")}
    indexed = {}
    for row in receipts:
        fail(row.get("candidate") == identity, "dependency receipt differs from exact candidate")
        minor = ".".join(row["python"].split(".")[:2])
        key = (row["platform"], minor, row["profile"])
        fail(key in expected and key not in indexed, "unexpected/duplicate dependency receipt")
        nodes = {c["name"]: c["version"] for c in row["components"]}
        fail(len(nodes) == len(row["components"]) and ROOT_NAME not in nodes, "duplicate/invalid component")
        for name, version in nodes.items():
            fail(re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", name) and
                 re.fullmatch(r"[A-Za-z0-9_.+!-]+", version), "invalid component name/version")
        fail({"markdown-it-py", "mdurl", "pyyaml"} <= set(nodes), "runtime closure incomplete")
        if row["profile"] == "runtime":
            fail(("tomli" in nodes) == (minor in {"3.9", "3.10"}),
                 "incorrect conditional tomli runtime")
        elif minor in {"3.9", "3.10"}:
            fail("tomli" in nodes, "conditional tomli absent from test environment")
        if row["profile"] == "test":
            fail({"coverage", "jsonschema"} <= set(nodes), "test closure incomplete")
        else:
            fail(not ({"coverage", "jsonschema"} & set(nodes)), "test dependency in runtime closure")
        for e in row["edges"]:
            fail(e["parent"] == ROOT_NAME or e["parent"] in nodes, "unknown edge parent")
            fail(nodes.get(e["dependency"]) == e["version"], "edge version differs from component")
        fail({e["dependency"] for e in row["edges"]} == set(nodes), "unreachable dependency receipt component")
        indexed[key] = row
    fail(set(indexed) == expected, "dependency environment coverage incomplete")
    for system, minor, _ in expected:
        runtime = indexed[(system, minor, "runtime")]
        test = indexed[(system, minor, "test")]
        test_versions = {c["name"]: c["version"] for c in test["components"]}
        fail(all(test_versions.get(c["name"]) == c["version"] for c in runtime["components"]),
             "test installation changed observed runtime resolution")
    return [indexed[k] for k in sorted(indexed)]


def inspect_build(names):
    """Capture actual build frontend closure in the distribution job."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    todo = {canonicalize_name(n) for n in names}
    done = {}
    while todo:
        name = todo.pop()
        if name in done:
            continue
        d = importlib.metadata.distribution(name)
        done[name] = d.version
        for raw in d.requires or []:
            r = Requirement(raw)
            if r.marker is not None and not r.marker.evaluate({"extra": ""}):
                continue
            fail(r.url is None, "unreviewed build URL dependency")
            fail(r.specifier.contains(importlib.metadata.version(r.name), prereleases=True), "build dependency mismatch")
            todo.add(canonicalize_name(r.name))
    return [{"name": n, "version": done[n]} for n in sorted(done)]


def require_security(inventory, private_status, request=None):
    fail(inventory["schema"] == SCHEMA and inventory["release_security_status"] == "PASS_BOUNDED"
         and inventory["osv"]["status"] == "NO_KNOWN_FINDINGS"
         and inventory["private_reporting"] == "VERIFIED_ENABLED"
         and private_status.get("enabled") is True,
         "release security blocked: unresolved OSV findings, unverified scan or private channel")
    ident = inventory["candidate"]
    profiles = validate_receipts(inventory["observed_profiles"], ident)
    build = inventory["observed_build"]
    fail(build["candidate"] == ident, "build receipt from different candidate")
    components = sorted({(c["name"], c["version"]) for p in profiles for c in p["components"]}
                        | {(c["name"], c["version"]) for c in build["components"]})
    expected = [{"name": n, "version": v, "advisories": []} for n, v in components]
    fail(inventory["osv"]["queried"] == len(components) and inventory["osv"]["results"] == expected,
         "incomplete or inconsistent recorded security results")
    fail(osv_query(components, request=request) == expected, "new public dependency advisory blocks release")
    return True


def verify_history(baselines, history, ledger):
    records = history["releases"]
    fail(len(records) == len(ledger) and [x["version"] for x in records] ==
         [x["version"] for x in ledger], "historical dependency inventory is incomplete")
    for record, pinned in zip(records, ledger):
        fail(all(record.get(k) == v for k, v in pinned.items()), "historical dependency baseline identity changed")
        wheel = baselines / f"skills_auditor-{pinned['version']}-py3-none-any.whl"
        fail(sha(wheel) == pinned["sha256"] and wheel_declaration(wheel) == record["wheel_metadata"],
             "historical wheel declaration mismatch")
        fail(record["historical_resolved_environment"] == "UNVERIFIED_NO_LOCK",
             "historical resolution cannot be inferred")
    return len(records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--wheel", type=pathlib.Path, required=True)
    c.add_argument("--commit", required=True)
    c.add_argument("--profile", choices=["runtime", "test"], required=True)
    c.add_argument("--out", type=pathlib.Path, required=True)
    b = sub.add_parser("capture-build")
    b.add_argument("--wheel", type=pathlib.Path, required=True)
    b.add_argument("--commit", required=True)
    b.add_argument("--out", type=pathlib.Path, required=True)
    a = sub.add_parser("assemble")
    a.add_argument("--evidence", type=pathlib.Path, required=True)
    a.add_argument("--summary", type=pathlib.Path, required=True)
    a.add_argument("--private-report-status", type=pathlib.Path, required=True)
    a.add_argument("--out", type=pathlib.Path, required=True)
    h = sub.add_parser("verify-history")
    h.add_argument("--baselines", type=pathlib.Path, required=True)
    h.add_argument("--history", type=pathlib.Path, required=True)
    h.add_argument("--ledger", type=pathlib.Path, required=True)
    v = sub.add_parser("require-security")
    v.add_argument("--inventory", type=pathlib.Path, required=True)
    v.add_argument("--private-report-status", type=pathlib.Path, required=True)
    args = p.parse_args()
    if args.command == "verify-history":
        print("Exact historical dependency rows:", verify_history(args.baselines, read(args.history), read(args.ledger)))
    elif args.command == "capture":
        write(args.out, capture(args.wheel, args.commit, args.profile))
    elif args.command == "capture-build":
        actual = wheel_declaration(args.wheel)
        write(args.out, {"candidate": {"commit": args.commit, "version": actual["version"],
                                        "wheel_sha256": sha(args.wheel)},
                         "components": inspect_build(["build", "hatchling", "packaging", "pathspec",
                                                      "pluggy", "pyproject-hooks", "trove-classifiers"])})
    elif args.command == "assemble":
        summary = read(args.summary)
        ident = {k: summary[k] for k in ("commit", "version", "wheel_sha256")}
        dist = args.evidence / "release-docs-and-distribution-evidence"
        wheel = dist / "candidate" / f"skills_auditor-{ident['version']}-py3-none-any.whl"
        sdist = dist / "candidate" / f"skills_auditor-{ident['version']}.tar.gz"
        fail(sha(wheel) == ident["wheel_sha256"] and sha(sdist) == summary["sdist_sha256"], "distribution mismatch")
        receipts = [read(p) for p in args.evidence.glob("release-dependencies-*/*.json")]
        profiles = validate_receipts(receipts, ident)
        build = read(dist / "build-dependencies.json")
        fail(build["candidate"] == ident, "build receipt from different candidate")
        components = sorted({(c["name"], c["version"]) for p in profiles for c in p["components"]}
                            | {(c["name"], c["version"]) for c in build["components"]})
        try:
            advisories = osv_query(components)
            scan_status = "KNOWN_FINDINGS" if any(x["advisories"] for x in advisories) else "NO_KNOWN_FINDINGS"
        except (OSError, ValueError, TimeoutError, KeyError, TypeError):
            advisories, scan_status = [], "UNVERIFIED"
        private = read(args.private_report_status)
        private_status = "VERIFIED_ENABLED" if private.get("enabled") is True else (
            "VERIFIED_DISABLED" if private.get("enabled") is False else "UNVERIFIED")
        report = {"schema": SCHEMA, "candidate": ident, "sdist_sha256": summary["sdist_sha256"],
                  "wheel_declaration": wheel_declaration(wheel), "sdist_declaration": build_declaration(sdist),
                  "observed_build": build, "observed_profiles": profiles,
                  "osv": {"status": scan_status, "checked_at": datetime.now(timezone.utc).isoformat(),
                          "queried": len(components), "results": advisories},
                  "private_reporting": private_status,
                  "release_security_status": "PASS_BOUNDED" if scan_status == "NO_KNOWN_FINDINGS" and
                  private_status == "VERIFIED_ENABLED" else "BLOCKED",
                  "scope": "exact observed CI resolutions; no guarantee for every allowed install or historical resolution"}
        write(args.out, report)
        print("Dependency/security evidence:", report["release_security_status"], scan_status, private_status)
    else:
        inventory = read(args.inventory)
        require_security(inventory, read(args.private_report_status))
        print("Release security PASS_BOUNDED")


if __name__ == "__main__":
    main()

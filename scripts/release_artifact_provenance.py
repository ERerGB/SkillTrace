#!/usr/bin/env python3
"""Bind the complete immutable release payload to exact accepted CI evidence."""
import argparse
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

MANIFEST = "release-artifacts-manifest.json"
SCHEMA = "skilltrace-release-artifacts/v3"
WORKFLOW = ".github/workflows/ci.yml"
HEX = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def fail(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    def pairs(items):
        result = {}
        for key, value in items:
            fail(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)


def digest(path):
    fail(path.is_file() and not path.is_symlink(), "expected regular asset: " + path.name)
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def names(version):
    fail(isinstance(version, str) and VERSION.fullmatch(version), "invalid version")
    return {
        "skills_auditor-" + version + "-py3-none-any.whl",
        "skills_auditor-" + version + ".tar.gz",
        "skilltrace-docs-" + version + ".zip",
        "release-docs-manifest.json",
        "release-summary.json",
        "release-dependency-security.json",
        "release-regression-review.json",
        "release-readiness.md",
        "release-support-matrix.json",
        "release-support-matrix-en.md",
        "release-support-matrix-zh-CN.md",
    }


def validate_context(context):
    fail(set(context) == {"repository", "workflow", "commit", "ref", "event", "run_id", "run_attempt"},
         "invalid CI identity fields")
    fail(isinstance(context["repository"], str) and REPOSITORY.fullmatch(context["repository"]),
         "invalid repository")
    fail(context["workflow"] == WORKFLOW and isinstance(context["commit"], str) and
         COMMIT.fullmatch(context["commit"]), "invalid source identity")
    fail(isinstance(context["ref"], str) and context["ref"].startswith("refs/") and
         context["event"] in {"push", "pull_request", "workflow_dispatch"}, "invalid CI ref/event")
    for field in ("run_id", "run_attempt"):
        fail(type(context[field]) is int and context[field] > 0, "invalid CI run identity")


def context_from_env():
    return {"repository": os.environ["GITHUB_REPOSITORY"], "workflow": WORKFLOW,
            "commit": os.environ["GITHUB_SHA"], "ref": os.environ["GITHUB_REF"],
            "event": os.environ["GITHUB_EVENT_NAME"], "run_id": int(os.environ["GITHUB_RUN_ID"]),
            "run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"])}


def readiness(summary, context, security, regression):
    return ("# Exact candidate CI readiness\n\n"
            f"Version: {summary['version']}\n\nCommit: {context['commit']}\n\n"
            f"Wheel SHA-256: {summary['wheel_sha256']}\n\n"
            f"Source distribution SHA-256: {summary['sdist_sha256']}\n\n"
            f"CI run: {context['run_id']} / attempt {context['run_attempt']}\n\n"
            "Required engineering CI release contract: PASS.\n\n"
            f"Dependency/security release gate: {security['release_security_status']}.\n\n"
            f"Regression ledger gate: {regression['status']}; private intake review remains mandatory.\n\n"
            "This receipt is CI eligibility only. It does not establish affected external "
            "staging, documentation preview/live readback, semantic behavior, owner approval "
            "or authorization to tag or publish. The separate release review is mandatory.\n")


def validate_payload(root, manifest):
    version = manifest["version"]
    ctx = manifest["ci"]
    validate_context(ctx)
    expected = names(version)
    fail(set(manifest) == {"schema", "version", "ci", "assets"}, "unknown manifest fields")
    fail(manifest["schema"] == SCHEMA and set(manifest["assets"]) == expected,
         "missing or unexpected asset entry")
    fail({p.name for p in root.iterdir()} == expected | {MANIFEST}, "missing or extra release asset")
    for name in sorted(expected):
        path = root / name
        row = manifest["assets"][name]
        fail(isinstance(row, dict) and set(row) == {"size", "sha256"} and
             type(row["size"]) is int and row["size"] >= 0 and
             isinstance(row["sha256"], str) and HEX.fullmatch(row["sha256"]),
             "invalid asset record: " + name)
        fail(digest(path) == row["sha256"] and path.stat().st_size == row["size"],
             "asset bytes mismatch: " + name)
    identity = {"version": version, "commit": ctx["commit"],
                "wheel_sha256": manifest["assets"][f"skills_auditor-{version}-py3-none-any.whl"]["sha256"]}
    summary = read(root / "release-summary.json")
    docs = read(root / "release-docs-manifest.json")
    support = read(root / "release-support-matrix.json")
    security = read(root / "release-dependency-security.json")
    regression = read(root / "release-regression-review.json")
    fail(regression.get("schema") == "skilltrace-regression-review/v1" and
         regression.get("status") == "PASS_BOUNDED" and regression.get("open_blockers") == [],
         "regression gate is absent or blocked")
    fail(security.get("schema") == "skilltrace-release-dependencies/v1" and
         security.get("release_security_status") in {"PASS_BOUNDED", "BLOCKED"}, "invalid dependency security receipt")
    for record in (summary, docs, support["candidate"], security["candidate"], regression["candidate"]):
        fail(all(record.get(k) == v for k, v in identity.items()),
             "candidate identity differs across release evidence")
    sdist_sha = manifest["assets"][f"skills_auditor-{version}.tar.gz"]["sha256"]
    fail(summary["status"] == "PASS" and summary["sdist_sha256"] == docs["sdist_sha256"] == security["sdist_sha256"] == sdist_sha
         and type(summary["verified_log_receipts"]) is int and summary["verified_log_receipts"] > 0,
         "release contract evidence is incomplete")
    fail((root / "release-readiness.md").read_text(encoding="utf-8") == readiness(summary, ctx, security, regression),
         "readiness receipt differs from exact CI evidence")


def build(evidence, summary_file, support, out, context, security_file, regression_file):
    validate_context(context)
    summary = read(summary_file)
    version = summary["version"]
    distribution = evidence / "release-docs-and-distribution-evidence"
    expected = names(version)
    out.mkdir(parents=True, exist_ok=False)
    for name in sorted(expected - {"release-readiness.md"}):
        if name == "release-summary.json":
            source = summary_file
        elif name == "release-dependency-security.json":
            source = security_file
        elif name == "release-regression-review.json":
            source = regression_file
        elif name.startswith("release-support-matrix"):
            source = support / name
        elif name.startswith("skills_auditor-"):
            source = distribution / "candidate" / name
        else:
            source = distribution / "docs" / name
        digest(source)
        shutil.copyfile(source, out / name)
    (out / "release-readiness.md").write_text(readiness(summary, context, read(security_file), read(regression_file)), encoding="utf-8")
    manifest = {"schema": SCHEMA, "version": version, "ci": context,
                "assets": {name: {"size": (out / name).stat().st_size, "sha256": digest(out / name)}
                           for name in sorted(expected)}}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    validate_payload(out, manifest)
    return manifest


def verify(root, repository, commit, version, *, main=False, ci_dir=None, run=None):
    path = root / MANIFEST
    digest(path)
    manifest = read(path)
    validate_payload(root, manifest)
    ctx = manifest["ci"]
    fail((ctx["repository"], ctx["commit"], manifest["version"]) ==
         (repository, commit, version), "tag/source/version identity differs")
    if main:
        fail(ctx["event"] == "push" and ctx["ref"] == "refs/heads/main", "not a main push")
    if run is not None:
        fail(main, "publication run verification requires main")
        expected = {"id": ctx["run_id"], "run_attempt": ctx["run_attempt"], "head_sha": commit,
                    "event": "push", "head_branch": "main", "path": WORKFLOW,
                    "status": "completed", "conclusion": "success"}
        fail(all(run.get(k) == v for k, v in expected.items()) and
             run.get("repository", {}).get("full_name") == repository,
             "originating CI run is not the exact successful main attempt")
    if ci_dir is not None:
        digest(ci_dir / MANIFEST)
        candidate = read(ci_dir / MANIFEST)
        validate_payload(ci_dir, candidate)
        fail(digest(path) == digest(ci_dir / MANIFEST), "published manifest differs from retained CI")
        for name in sorted(names(version)):
            fail(digest(root / name) == digest(ci_dir / name), "published asset differs from retained CI")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    for field in ("evidence", "summary", "support", "out", "security", "regression"):
        b.add_argument("--" + field, type=Path, required=True)
    v = sub.add_parser("verify")
    v.add_argument("--payload", type=Path, required=True)
    v.add_argument("--repository", required=True)
    v.add_argument("--commit", required=True)
    v.add_argument("--version", required=True)
    v.add_argument("--main", action="store_true")
    v.add_argument("--ci-dir", type=Path)
    v.add_argument("--run", type=Path)
    a = parser.parse_args()
    if a.command == "build":
        result = build(a.evidence, a.summary, a.support, a.out, context_from_env(), a.security, a.regression)
    else:
        result = verify(a.payload, a.repository, a.commit, a.version, main=a.main,
                        ci_dir=a.ci_dir, run=read(a.run) if a.run else None)
    print(json.dumps({"status": "PASS", "ci": result["ci"], "version": result["version"],
                      "assets": len(result["assets"])}, sort_keys=True))


if __name__ == "__main__":
    main()

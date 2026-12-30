"""Reproduce a native standalone Skill switch/restore using two public Scenario revisions.

Inputs must be obtained through Scenario's supported native installer, in isolated
directories. This does not flatten its plugin-owned repository, call an LLM,
run upstream scripts, or claim human acceptance of a creative result.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/test_groups"))
from runtime_routing import App
from runtime_routing_extended import Fixture
from runtime_routing_guard import verify_wheel

NAME = "scenario-playable-ads"
OLD = "e179d186aefa3ea463ab2a36f6dea373b73c01d3"
NEW = "5506d8812f52de8b4f4e40b81800d1aa1512cfe8"
PROFILES = {OLD: ("gpt-6.2-astra", "low"), NEW: ("gpt-6.3-astra", "medium")}


def manifest(root):
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(),
                                             bool(p.stat().st_mode & 0o111))
            for p in sorted(root.rglob("*")) if p.is_file()}


def git_manifest(repo, commit):
    prefix = "skills/" + NAME + "/"
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1")
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-rz", commit, "--", prefix],
                                  env=env)
    result = {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, kind, oid = metadata.decode().split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError("Fixture contains an unexpected nonregular entry.")
        data = subprocess.check_output(["git", "-C", str(repo), "cat-file", "blob", oid], env=env)
        result[path.decode()[len(prefix):]] = (hashlib.sha256(data).hexdigest(), mode == "100755")
    return result


def exercise(root, args, save):
    receipt = {"skill": NAME, "old_commit": OLD, "new_commit": NEW,
               "evidence": "native catalog and installed bytes; no model inference or creator acceptance",
               "checks": [], "native": [], "status": "running"}
    def check(label, condition):
        receipt["checks"].append({"check": label, "passed": bool(condition)})
        save(receipt)
        if not condition:
            raise AssertionError(label)

    expected = {r: git_manifest(args.git, r) for r in (OLD, NEW)}
    receipt["files"] = {r: len(m) for r, m in expected.items()}
    changed = [p for p in expected[OLD] if expected[OLD][p] != expected[NEW].get(p)]
    receipt["changed_files"] = changed
    check("same-entry-eight-changed-resources", len(expected[OLD]) == len(expected[NEW]) == 67
          and expected[OLD]["SKILL.md"] == expected[NEW]["SKILL.md"] and len(changed) == 8)
    f = Fixture(root, args.cli)
    inputs = {}

    def source(revision, path):
        check("native-installer-exact-" + revision[:7], manifest(path) == expected[revision])
        copy = root / ("source-" + revision[:7])
        shutil.copytree(path, copy / NAME, symlinks=True)
        inputs[revision] = copy
        f.source("scenario", copy, [NAME])

    def verify(key, revision):
        check(key + "-all-files-" + revision[:7],
              manifest(f.native(root / key, NAME)) == expected[revision])
        value = f.call("verify", key)
        check(key + "-verified-" + revision[:7], value["valid"])
        return value["targets"][0]["results"][0]["installation_id"]

    source(OLD, args.old_skill)
    primary = f.workspace("primary", ["scenario"])
    f.workspace("sibling", ["scenario"])
    original, _ = f.deploy("primary", "sibling")
    original_plan = root / "original.json"
    original_plan.write_text(json.dumps(original))
    iid, sibling = verify("primary", OLD), verify("sibling", OLD)
    portable = root / "original.release.json"
    f.call("export-release", original_plan, "--out", portable)
    source(NEW, args.new_skill)
    update, update_file = f.deploy("primary")
    check("identity-stable", verify("primary", NEW) == iid)
    model, effort = PROFILES[NEW]
    f.call("routing", "bind-profile", "primary", update_file, "--approve-plan-id", update["plan_id"],
           "--model", model, "--effort", effort)

    # After the exact source is reviewed and retained, no live source is required
    # for a switch or a replacement using the portable original.
    for source_root in inputs.values():
        shutil.rmtree(source_root)
    check("live-inputs-unavailable", not any(p.exists() for p in inputs.values()))
    home = root / "codex-home"
    home.mkdir()
    os.environ["HOME"] = str(f.home)
    os.environ["CODEX_HOME"] = str(home)
    os.environ.pop("SKILLTRACE_STAGING_API_LOGIN", None)

    def switch(revision, original_default=False):
        model, effort = PROFILES[revision]
        opts = ["--use-default"] if original_default else []
        plan_file = root / "switch.json"
        prior = manifest(f.native(primary, NAME))
        plan = f.call("routing", "profile-plan", "primary", "--model", model, "--effort", effort,
                      *opts, "--plan-out", plan_file)
        check("preview-read-only-" + revision[:7], manifest(f.native(primary, NAME)) == prior)
        denied = f.call("apply", plan_file, "--approve-plan-id", "wrong", expected=3)
        check("wrong-approval-denied-" + revision[:7], denied["code"] == "workspace_approval")
        check("apply-" + revision[:7], f.call("apply", plan_file, "--approve-plan-id", plan["plan_id"])["status"] == "completed")
        check("same-id-" + revision[:7], verify("primary", revision) == iid)
        check("sibling-unchanged-" + revision[:7], verify("sibling", OLD) == sibling)
        lease = f.call("routing", "turn-begin", "primary", "--platform", "codex",
                       "--turn-id", "probe-" + str(len(receipt["checks"])),
                       "--model", model, "--effort", effort, *opts)
        app = None
        try:
            # Fresh native host discovery, no thread/start or turn/start.
            app = App(primary, model, effort)
            deadline = time.monotonic() + 30
            app.call("initialize", {"clientInfo": {"name": "skilltrace-switch-proof", "version": "1"}}, deadline)
            app.send({"method": "initialized"})
            catalog = app.call("skills/list", {"cwds": [str(primary)], "forceReload": True}, deadline)
            found = [s for row in catalog["data"] for s in row["skills"]
                     if s["name"] == NAME and s["enabled"]]
            selected = found[0]["path"] if len(found) == 1 else None
            matched = bool(selected and Path(selected).resolve() == (f.native(primary, NAME)/"SKILL.md").resolve())
            row = {"commit": revision, "native_catalog_exact": matched, "lease_confirmed": False}
            receipt["native"].append(row)
            check("native-discovery-" + revision[:7], matched)
            conf = f.call("routing", "turn-confirm", "primary", "--lease-id", lease["lease_id"],
                          "--model", model, "--effort", effort, "--selected", iid + "=" + selected)
            row["lease_confirmed"] = conf["status"] == "confirmed"
            check("native-lease-confirmed-" + revision[:7], row["lease_confirmed"])
        finally:
            if app:
                app.close()
            f.call("routing", "turn-end", "primary", "--lease-id", lease["lease_id"])

    switch(OLD, original_default=True)
    model, effort = PROFILES[OLD]
    f.call("routing", "bind-profile", "primary", update_file, "--approve-plan-id", update["plan_id"],
           "--model", model, "--effort", effort, "--use-default")
    switch(NEW)
    switch(OLD)

    replacement = f.workspace("replacement", ["scenario"])
    plan_file = root / "restore.json"
    fresh = f.call("plan", "replacement", "--release", portable, "--plan-out", plan_file)
    check("restore-preview-no-discovery", not f.native(replacement, NAME).exists())
    check("fresh-approval", fresh["plan_id"] != original["plan_id"])
    check("restore-completed", f.call("apply", plan_file, "--approve-plan-id", fresh["plan_id"])["status"] == "completed")
    check("new-identity", verify("replacement", OLD) not in {iid, sibling})
    check("restored-noop", f.call("plan", "replacement", "--release", portable)["summary"]["changes"] == 0)
    receipt["status"] = "passed"
    save(receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("git", "old-skill", "new-skill", "wheel", "cli", "out"):
        parser.add_argument("--" + flag, required=True, type=Path)
    args = parser.parse_args()
    # Must be installed from the exact candidate wheel (never use a source import).
    wheel_hash = verify_wheel(args.cli.resolve(), args.wheel.resolve())
    def save(receipt):
        receipt["wheel_sha256"] = wheel_hash
        args.out.write_text(json.dumps(receipt, indent=2) + "\n")
    with tempfile.TemporaryDirectory(prefix="skilltrace-production-switch-") as d:
        exercise(Path(d), args, save)


if __name__ == "__main__":
    main()

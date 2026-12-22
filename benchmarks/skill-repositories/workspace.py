"""Exercise only the installed CLI, inside two disposable local workspaces."""
import base64
import json
from pathlib import Path
import subprocess
import tempfile


def exercise(cli, fixture, source):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        return round_trip(cli, fixture, source, root)


def round_trip(cli, fixture, source, root):
    def workspace(*args, rejection=None):
        result = subprocess.run([cli, "workspace", "--registry-root", root / "registry", *args],
                                cwd=root, capture_output=True, text=True, timeout=240)
        data = json.loads(result.stdout)
        if rejection:
            if result.returncode != 3 or data.get("code") != rejection:
                raise ValueError(f"Expected {rejection} on {args[0]}, got {data.get('code')}")
        elif result.returncode:
            raise ValueError(f"{args[0]} failed: {data.get('code')} {data.get('status')}")
        return data

    def enroll(name):
        project = root / name
        project.mkdir()
        declaration = project / "skills-auditor.workspace.json"
        declaration.write_text(json.dumps({"schema_version": "skills-auditor-workspace-declaration/v1",
                                           "baseline": ["upstream"], "platforms": ["codex"]}))
        workspace("environment", "add", name, "--provider", "local", "--generation", name,
                  "--state-dir", root / (name + "-state"))
        workspace("register", name, "--environment", name, "--path", project, "--declaration", declaration)

    def activate(target, plan, path):
        if plan["summary"]["changes"] != len(roots):
            raise ValueError("Unexpected planned entry count")
        result = workspace("apply", path, "--approve-plan-id", plan["plan_id"])
        if result["status"] != "completed" or not workspace("verify", target)["valid"]:
            raise ValueError("Workspace activation did not verify")
        native = root / target / ".agents/skills"
        for entry in roots:
            installed = native / Path(entry).name
            if not installed.is_symlink() or not (installed / "SKILL.md").is_file():
                raise ValueError("Missing installed Skill")
        return native

    roots = fixture["package"]
    url = "https://github.com/" + fixture["repository"] + ".git"
    args = ["source", "add", "upstream", "--root", source, "--kind", "git", "--repository", url,
            "--commit", fixture["commit"], "--platform", "codex"]
    for entry in roots:
        args.extend(["--include", entry, "--entry", f"{Path(entry).name}={entry}"])
    for resource in fixture.get("required", []):
        args.extend(["--require-file", resource])
    workspace(*args)
    enroll("first")
    original = root / "original.json"
    if fixture["plugin"]:
        workspace("plan", "first", "--plan-out", original, rejection="workspace_plugin_excluded")
        return {"status": "workspace_plugin_excluded"}
    plan = workspace("plan", "first", "--plan-out", original)
    first = activate("first", plan, original)
    release = root / "release.json"
    exported = workspace("export-release", original, "--out", release)
    document = json.loads(release.read_text())
    packet = document["sources"]["upstream"]
    if (exported["contains_approvals"] or document["release_id"] != plan["release_id"]
            or packet["origin"] != {"kind": "git", "commit": fixture["commit"], "repository": url}
            or packet["required_files"] != fixture["required"]):
        raise ValueError("Invalid release provenance or dependency contract")
    enroll("second")
    # The clone belongs exclusively to this run. Restore without the registered path.
    hidden = source.with_name("unavailable")
    source.rename(hidden)
    try:
        damaged = root / "damaged.json"
        original_data = packet["files"][0]["data"]
        packet["files"][0]["data"] = "AA==" if original_data != "AA==" else "AQ=="
        damaged.write_text(json.dumps(document))
        packet["files"][0]["data"] = original_data
        workspace("plan", "second", "--release", damaged, rejection="workspace_contract")
        replacement = root / "replacement.json"
        restore = workspace("plan", "second", "--release", release, "--plan-out", replacement)
        if restore["plan_id"] == plan["plan_id"] or restore["release_id"] != plan["release_id"]:
            raise ValueError("Restore must use fresh approval for the same release")
        second = activate("second", restore, replacement)
        for record in packet["files"]:
            path = Path(record["path"])
            owner = next(Path(entry) for entry in roots if path.is_relative_to(entry))
            relative = Path(owner.name) / path.relative_to(owner)
            expected = base64.b64decode(record["data"], validate=True)
            if any((native / relative).read_bytes() != expected for native in (first, second)):
                raise ValueError("Restored file differs from first installation")
        if workspace("plan", "second", "--release", release)["summary"]["changes"]:
            raise ValueError("Restored workspace is not idempotent")
        inverse = root / "rollback.json"
        rollback = workspace("rollback", replacement, "--plan-out", inverse)
        workspace("apply", inverse, "--approve-plan-id", rollback["plan_id"])
        remaining = {p.name for p in second.iterdir()}
        if remaining.intersection(Path(r).name for r in roots) or not workspace("verify", "first")["valid"]:
            raise ValueError("Rollback did not isolate the two installations")
    finally:
        hidden.rename(source)
    return {"status": "restored_and_rolled_back", "entries": len(roots), "files": len(packet["files"])}

"""Exercise the public 0.14.0 CLI on pinned upstream documents."""
import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

from collect import HERE, api, validate_slug

RELEASE = "skills-audit 0.14.0"
LIMIT = 1024 * 1024


def sample(paths, limit=5):
    ordered = sorted(paths)
    if len(ordered) <= limit:
        return ordered
    return [ordered[i * (len(ordered) - 1) // (limit - 1)] for i in range(limit)]


def check(cli, path, kind, digest):
    run = subprocess.run([cli, "protocol", str(path), "--kind", kind], text=True,
                         capture_output=True, timeout=30)
    if run.returncode == 2 and run.stderr.startswith("Cannot inspect protocol document:"):
        return {"status": "rejected_input"}
    run.check_returncode()
    report = json.loads(run.stdout)
    source = report["source"]
    if (report["schema_version"] != "skills-auditor-protocol-relations/v1"
            or source["sha256"] != digest or source["kind"] != kind
            or source["file"] != path.name or not isinstance(report["relations"], list)):
        raise ValueError("Unexpected released CLI report")
    return {"status": "ok", "relations": dict(Counter(r["relation"] for r in report["relations"]))}


def check_metadata(cli, path):
    run = subprocess.run([cli, "metadata", "--fail-on-invalid", "--platform", "codex",
                          "--skills-dir", str(path.parent)], text=True, capture_output=True, timeout=30)
    if run.returncode not in {0, 5}:
        run.check_returncode()
    report = json.loads(run.stdout.rpartition("\njson:\n")[2])
    findings = report["findings"]
    if (report["platform"] != "codex" or report["skills_dir"] != str(path.parent)
            or not isinstance(findings, list) or (run.returncode == 5) != bool(findings)
            or any(f["skill_md_path"] != str(path) for f in findings)):
        raise ValueError("Unexpected metadata audit report")
    return {"status": "metadata_findings" if findings else "ok",
            "findings": dict(Counter(f["code"] for f in findings))}


def observe(cli, fixture):
    name = validate_slug(fixture["repository"])
    rev = fixture["commit"]
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("Expected an immutable revision")
    tree = api(f"repos/{name}/git/trees/{rev}", "-f", "recursive=1")
    if tree["truncated"]:
        raise ValueError("Incomplete upstream tree")
    docs = {f["path"]: f for f in tree["tree"] if f["mode"] in {"100644", "100755"}}
    entries = [p for p in docs if PurePosixPath(p).name == "SKILL.md"]
    selected = sample(entries)
    plugin = ".claude-plugin/plugin.json"
    if plugin in docs:
        selected.append(plugin)
    if not entries:
        raise ValueError("No regular Skill entries at pinned commit")
    rows = []
    for rel in selected:
        item = docs[rel]
        if item["size"] > LIMIT:
            rows.append({"path": rel, "status": "over_size_limit"})
            continue
        blob = api(f"repos/{name}/git/blobs/{item['sha']}")
        raw = base64.b64decode(blob["content"])
        if blob["sha"] != item["sha"] or blob["encoding"] != "base64" or len(raw) != item["size"]:
            raise ValueError("Incomplete fixture blob")
        digest = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            # Preserve the original containing directory for Claude's fallback skill name.
            parts = PurePosixPath(rel)
            parent = parts.parent.name or name.split("/")[1]
            if parent in {".", ".."}:
                raise ValueError("Invalid fixture directory")
            path = Path(tmp) / parent / parts.name
            path.parent.mkdir()
            path.write_bytes(raw)
            kinds = ("claude-plugin",) if rel == plugin else ("skill", "claude-skill")
            checks = {kind: check(cli, path, kind, digest) for kind in kinds}
            if rel != plugin:
                checks["codex-metadata"] = check_metadata(cli, path)
        rows.append({"path": rel, "sha256": digest, "checks": checks})
    return {"repository": name, "commit": rev, "available_entries": len(entries), "documents": rows}


def counts(repository):
    return Counter(check["status"] for doc in repository["documents"]
                   for check in doc.get("checks", {}).values())


def markdown(report):
    lines = [f"## Released CLI compatibility ({RELEASE})", "",
             "| Repository at tested revision | Available skills | Files tested | OK | Metadata findings | Rejected inputs | Oversize files |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for repo in report["repositories"]:
        name, rev = repo["repository"], repo["commit"]
        statuses = counts(repo)
        tested = sum("checks" in d for d in repo["documents"])
        skipped = len(repo["documents"]) - tested
        lines.append(f"| [{name}](https://github.com/{name}/tree/{rev}) | {repo['available_entries']} "
                     f"| {tested} | {statuses['ok']} | {statuses['metadata_findings']} "
                     f"| {statuses['rejected_input']} | {skipped} |")
    for error in report["errors"]:
        lines.append(f"\nIncomplete revision: {error['repository']} ({error['error']}).")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, help="Add discovered revisions to the pinned corpus")
    parser.add_argument("--cli", default="skills-audit")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cli = shutil.which(args.cli)
    if not cli or subprocess.check_output([cli, "--version"], text=True).strip() != RELEASE:
        parser.error("Install the pinned SkillTrace 0.14.0 CLI")
    pins = json.loads((HERE / "fixtures.json").read_text())
    fixtures = list(pins)
    if args.candidates:
        fixtures += json.loads(args.candidates.read_text())["candidates"]
    unique = {(r["repository"], r["commit"]): r for r in fixtures}
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [(key, pool.submit(observe, cli, row)) for key, row in sorted(unique.items())]
        for (name, rev), job in jobs:
            try:
                results.append(job.result())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                errors.append({"repository": name, "commit": rev, "error": type(exc).__name__})
    summary = Counter(c["status"] for r in results for doc in r["documents"]
                      for c in doc.get("checks", {}).values())
    report = {"release": RELEASE, "summary": dict(summary), "repositories": results, "errors": errors}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    args.out.with_suffix(".md").write_text(markdown(report))
    print(f"{RELEASE}: {len(results)} revisions observed; {dict(summary)}; {len(errors)} errors")
    if errors or not summary["ok"]:
        raise SystemExit("Incomplete released CLI run; see report")
    baseline = json.loads((HERE / "release-baseline.json").read_text())
    pinned_keys = {(r["repository"], r["commit"]) for r in pins}
    actual = [r for r in results if (r["repository"], r["commit"]) in pinned_keys]
    if actual != baseline:
        raise SystemExit("Pinned 0.14.0 observations differ from release-baseline.json")


if __name__ == "__main__":
    main()

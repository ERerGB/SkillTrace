"""Exercise the public 0.14.0 CLI on pinned upstream documents."""
import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
from itertools import islice, zip_longest
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

from collect import HERE, api, validate_slug, load_pins, structure
from rubric import inventory
from workspace import exercise

RELEASE = "skills-audit 0.14.0"
LIMIT = 1024 * 1024


def sample(entries, limit=5):
    groups = {}
    for path, resources in sorted(entries.items()):
        key = (path.count("/"), bool(resources), path.startswith("."))
        groups.setdefault(key, []).append(path)
    # Take one per stratum before revisiting any, rarest strata first.
    strata = sorted(groups.values(), key=lambda group: (len(group), group[0]))
    ordered = (p for batch in zip_longest(*strata) for p in batch if p)
    return list(islice(ordered, limit))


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


def observe(cli, fixture, root=None):
    name = validate_slug(fixture["repository"])
    rev = fixture["commit"]
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("Expected an immutable revision")
    tree = api(f"repos/{name}/git/trees/{rev}", "-f", "recursive=1")
    docs, entries = inventory(tree)
    if structure(tree) != fixture["expected"] or len(entries) != fixture["unique"]:
        raise ValueError("Upstream inventory differs from reviewed fixture")
    selected = sorted(entries) if root else sample(entries)
    plugin = ".claude-plugin/plugin.json"
    if plugin in docs:
        selected.append(plugin)
    if not entries:
        raise ValueError("No regular Skill entries at pinned commit")
    rows = []
    for rel in selected:
        item = docs[rel]
        if item["size"] > LIMIT:
            raise ValueError("Pinned input exceeds size limit")
        if root:
            raw = subprocess.check_output(["git", "-C", root, "cat-file", "blob", item["sha"]], timeout=30)
        else:
            blob = api(f"repos/{name}/git/blobs/{item['sha']}")
            if blob["sha"] != item["sha"] or blob["encoding"] != "base64":
                raise ValueError("Unexpected fixture blob")
            raw = base64.b64decode(blob["content"])
        if len(raw) != item["size"]:
            raise ValueError("Incomplete fixture blob")
        if root and rel != plugin:
            if PurePosixPath(rel).is_absolute() or ".." in PurePosixPath(rel).parts:
                raise ValueError("Invalid upstream path")
            target = root.parent / "audit" / "collection" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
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
    print(f"{name}: checked {len(rows)} documents", flush=True)
    return {"repository": name, "commit": rev, "available_entries": len(entries), "documents": rows}


def deep_run(cli, fixture):
    name = validate_slug(fixture["repository"])
    rev = fixture["commit"]
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("Expected a full commit SHA")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "source"
        subprocess.run(["git", "init", "--quiet", source], check=True)
        fetch = ["git", "-C", source, "fetch", "--quiet", "--depth=1", "--no-tags"]
        if fixture.get("filter"):
            fetch.append("--filter=" + fixture["filter"])
        subprocess.run([*fetch, f"https://github.com/{name}.git", rev], check=True, timeout=600)
        result = observe(cli, fixture, source)
        result["audit"] = audit(cli, Path(tmp) / "audit")
        result["workspace"] = exercise(cli, fixture, source)
        print(f"{name}: {result['audit']} {result['workspace']}", flush=True)
        return result


def audit(cli, directory):
    run = subprocess.run([cli, "audit", "--skills-dir", directory, "--metadata-platform", "codex",
                          "--allow-invalid-metadata"], capture_output=True, text=True, check=True, timeout=90)
    # The published audit command emits three JSON sections with human-readable headers.
    chunks = run.stdout.split("\njson:\n")
    if len(chunks) != 4:
        raise ValueError("Missing audit sections")
    listing, duplicates, metadata = [json.JSONDecoder().raw_decode(chunk)[0] for chunk in chunks[1:]]
    if not listing or metadata["platform"] != "codex" or duplicates["skills_dir"] != str(directory):
        raise ValueError("Unexpected audit report")
    return {"duplicate_names": len(duplicates["findings"]),
            "metadata": dict(Counter(f["code"] for f in metadata["findings"]))}


def verify_deep(results):
    expected = json.loads((HERE / "deep-baseline.json").read_text())
    for row in results:
        actual = deep_summary(row)
        if actual != expected[row["repository"]]:
            raise SystemExit(f"Deep compatibility changed for {row['repository']}: {actual}")


def deep_summary(row):
    return {"audit": row["audit"], "workspace": row["workspace"], "checks": dict(counts(row)),
            "documents_sha256": hashlib.sha256(json.dumps(row["documents"], sort_keys=True).encode()).hexdigest()}


def counts(repository):
    return Counter(check["status"] for doc in repository["documents"]
                   for check in doc.get("checks", {}).values())


def markdown(report):
    lines = [f"## Released CLI compatibility ({RELEASE})", "",
             "| Repository at tested revision | Available skills | Files tested | OK | Metadata findings | Rejected inputs |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for repo in report["repositories"]:
        name, rev = repo["repository"], repo["commit"]
        statuses = counts(repo)
        tested = sum("checks" in d for d in repo["documents"])
        lines.append(f"| [{name}](https://github.com/{name}/tree/{rev}) | {repo['available_entries']} "
                     f"| {tested} | {statuses['ok']} | {statuses['metadata_findings']} "
                     f"| {statuses['rejected_input']} |")
    for repo in report["repositories"]:
        if "workspace" in repo:
            result = repo["workspace"]
            lines.append(f"\n{repo['repository']} — {result['status']}, {result.get('files', 0)} files, "
                         f"{repo['audit']['duplicate_names']} duplicate name findings.")
    for error in report["errors"]:
        lines.append(f"\nIncomplete revision: {error['repository']} ({error['error']}).")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deep", action="store_true", help="Read every eligible entry and exercise workspace releases")
    parser.add_argument("--cli", default="skills-audit")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cli = shutil.which(args.cli)
    if not cli or subprocess.check_output([cli, "--version"], text=True).strip() != RELEASE:
        parser.error("Install the pinned SkillTrace 0.14.0 CLI")
    pins = load_pins()
    unique = {(r["repository"], r["commit"]): r for r in pins}
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [(key, pool.submit(deep_run if args.deep else observe, cli, row)) for key, row in sorted(unique.items())]
        for (name, rev), job in jobs:
            try:
                results.append(job.result())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                print(f"{name}: {exc}", flush=True)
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
    if args.deep:
        verify_deep(results)
        return
    baseline = json.loads((HERE / "release-baseline.json").read_text())
    if results != baseline:
        raise SystemExit("Pinned 0.14.0 observations differ from release-baseline.json")


if __name__ == "__main__":
    main()

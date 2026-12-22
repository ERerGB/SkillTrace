"""Discover public skill collections and replay reviewed Git tree observations."""
import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
SEARCHES = (
    ("topic:agent-skills skills in:name", "stars"),
    ('"agent skills" in:description', "updated"),
    ("topic:claude-skills", "stars"),
)
DESCRIPTORS = {
    ".claude-plugin/marketplace.json", ".claude-plugin/plugin.json",
    ".agents/plugins/marketplace.json", ".codex-plugin/plugin.json",
    "skills-manifest.json", "skills.sh.json",
}
# Deliberately conservative discovery filter. Individual files may have different licenses.
LICENSES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0",
            "GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-3.0",
            "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later",
            "AGPL-3.0-only", "AGPL-3.0-or-later", "Unlicense", "CC0-1.0"}
RESOURCE_DIRS = {"assets", "references", "scripts", "templates"}


def api(endpoint, *args):
    result = subprocess.run(["gh", "api", "--method", "GET", endpoint, *args],
                            capture_output=True, text=True, timeout=90, check=True)
    return json.loads(result.stdout)


def validate_slug(name):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", name) or name.split("/")[1] in {".", ".."}:
        raise ValueError(f"Invalid GitHub repository name: {name!r}")
    return name


def structure(tree):
    if tree["truncated"]:
        raise ValueError("incomplete Git tree")
    files = {item["path"] for item in tree["tree"] if item["type"] == "blob"
             and item["mode"] in {"100644", "100755"}}
    roots = {p.rpartition("/")[0] for p in files if p.rsplit("/", 1)[-1] == "SKILL.md"}
    with_resources = set()
    for file in files:
        parts = file.split("/")
        for i, part in enumerate(parts[:-1]):
            if part in RESOURCE_DIRS:
                owner = "/".join(parts[:i])
                if owner in roots:
                    with_resources.add(owner)
    return {"skill_entries": len(roots), "entries_with_resources": len(with_resources),
            "descriptor_paths": sorted(files & DESCRIPTORS)}


def inspect(name, commit):
    validate_slug(name)
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected a full commit SHA")
    tree = api(f"repos/{name}/git/trees/{commit}", "-f", "recursive=1")
    return structure(tree)


def verify_pins():
    fixtures = json.loads((HERE / "fixtures.json").read_text())
    if not fixtures:
        raise ValueError("The reference set is empty")
    for fixture in fixtures:
        actual = inspect(fixture["repository"], fixture["commit"])
        if actual != fixture["expected"]:
            raise ValueError(f"Structure mismatch for {fixture['repository']}: {actual}")
        print(f"Verified {fixture['repository']} at {fixture['commit']}: {actual['skill_entries']} entries")


def discover(out):
    searches, repos = [], {}
    for query, order in SEARCHES:
        query += " is:public archived:false fork:false"
        response = api("search/repositories", "-f", "q=" + query, "-f", "sort=" + order,
                       "-f", "order=desc", "-f", "per_page=10")
        searches.append({"query": query, "sort": order, "returned": len(response["items"]),
                         "incomplete": response["incomplete_results"]})
        for repo in response["items"]:
            name = validate_slug(repo["full_name"])
            if not (repo["private"] or repo["fork"] or repo["archived"]):
                repos[name] = repo

    candidates, skipped = [], []
    attempted = 0
    for name, repo in sorted(repos.items()):
        license_id = (repo.get("license") or {}).get("spdx_id")
        if license_id not in LICENSES:
            skipped.append({"repository": name, "reason": "license outside the discovery filter"})
            continue
        attempted += 1
        try:
            revision = api(f"repos/{name}/commits/{quote(repo['default_branch'], safe='')}",
                           "--jq", "{sha: .sha}")["sha"]
            shape = inspect(name, revision)
        except (ValueError, subprocess.SubprocessError) as error:
            # Report incomplete observations separately from evaluated rejections.
            skipped.append({"repository": name, "reason": "observation unavailable",
                            "error": type(error).__name__})
            continue
        if shape["skill_entries"] < 2 or not (shape["entries_with_resources"] or shape["descriptor_paths"]):
            skipped.append({"repository": name, "reason": "insufficient collection structure"})
            continue
        candidates.append({"repository": name, "commit": revision, "license": license_id, **shape})

    candidates.sort(key=lambda row: (not row["descriptor_paths"], -row["entries_with_resources"], row["repository"]))
    report = {"observed_at": datetime.now(timezone.utc).isoformat(), "searches": searches,
              "candidates": candidates, "skipped": skipped}
    out.mkdir(parents=True, exist_ok=True)
    (out / "candidates.json").write_text(json.dumps(report, indent=2) + "\n")
    lines = ["## Skill collection benchmark candidates", "",
             f"Inspected search results from {len(repos)} unique repositories. {len(candidates)} qualified.",
             "", "| Pinned repository | Skills | With resources | Catalog descriptors |",
             "| --- | ---: | ---: | ---: |"]
    for c in candidates:
        link = f"https://github.com/{c['repository']}/tree/{c['commit']}"
        lines.append(f"| [{c['repository']}]({link}) | {c['skill_entries']} | {c['entries_with_resources']} | {len(c['descriptor_paths'])} |")
    errors = sum(s["reason"] == "observation unavailable" for s in skipped)
    lines.extend(["", f"Incomplete repository observations: {errors}. See candidates.json for exclusions and query coverage."])
    (out / "report.md").write_text("\n".join(lines) + "\n")
    if attempted and errors == attempted:
        raise SystemExit("No repository tree could be evaluated")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("discover", "verify"))
    parser.add_argument("--out", type=Path, default=Path("benchmark-report"))
    args = parser.parse_args()
    if args.command == "discover":
        discover(args.out)
    else:
        verify_pins()

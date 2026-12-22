"""Rank repository layouts using Git tree and release evidence only."""
from collections import Counter
from datetime import datetime, timedelta
from pathlib import PurePosixPath
import re

RESOURCE_DIRS = {"assets", "references", "scripts", "templates"}
EXCLUDED = {"test", "tests", "__tests__", "fixture", "fixtures", "example", "examples",
            "testdata", "template", "templates", "placeholder", "placeholders", "sample", "samples"}
PLUGIN_MARKERS = {".claude-plugin", ".codex-plugin", ".cursor-plugin", ".grok-plugin"}


def inventory(tree):
    if tree["truncated"]:
        raise ValueError("incomplete Git tree")
    files = {i["path"]: i for i in tree["tree"] if i["type"] == "blob"
             and i["mode"] in {"100644", "100755"}}
    unique = {}
    for path in sorted(files, key=lambda p: (p.startswith("."), p.count("/"), p)):
        parts = PurePosixPath(path).parts
        if parts[-1] != "SKILL.md" or EXCLUDED.intersection(p.lower() for p in parts[:-1]):
            continue
        if files[path]["size"] > 0:
            unique.setdefault(files[path]["sha"], path)
    entries = {path: set() for path in unique.values()}
    for path in files:
        parts = path.split("/")
        for i, folder in enumerate(parts[:-1]):
            if folder in RESOURCE_DIRS:
                owner = "/".join(parts[:i] + ["SKILL.md"])
                if owner in entries:
                    entries[owner].add(folder)
    return files, entries


def evidence(tree, stars, date, license_id, tag, release):
    files, entries = inventory(tree)
    roots = {p.split("/")[0] for p in files}
    hosts = {"standard": any(p.startswith("skills/") for p in entries),
             "claude": bool(roots & {".claude-plugin", ".claude"}),
             "codex": bool(roots & {".codex-plugin", ".codex", ".agents"}),
             "cursor": bool(roots & {".cursor-plugin", ".cursor"})}
    return dict(stars=stars, committed=date, license=license_id, skills=len(entries),
                depth=max((p.count("/") for p in entries), default=0),
                groups=len({p.rpartition("/")[0].rpartition("/")[0] for p in entries}),
                with_resources=sum(bool(v) for v in entries.values()),
                resource_types=sorted(set().union(*entries.values())),
                hosts=sorted(k for k, v in hosts.items() if v),
                plugin=any(PLUGIN_MARKERS.intersection(p.split("/")) for p in files),
                tag=tag, release=release,
                history=bool(roots & {"CHANGELOG.md", "VERSIONS.md", "CHANGES.md"}),
                ci=any(p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml")) for p in files))


def profile(e):
    size = "small" if e["skills"] <= 10 else "medium" if e["skills"] < 100 else "large"
    packaging = "plugin" if e["plugin"] else "standalone"
    resources = "rich" if e["skills"] and 2 * e["with_resources"] >= e["skills"] else "sparse"
    return f"{size}/{packaging}/{resources}"


def gates(row, now, licenses):
    e = row["evidence"]
    reasons = []
    if e["stars"] < 1000:
        reasons.append("stars")
    if e["skills"] < 5:
        reasons.append("skills")
    if not now - timedelta(days=90) <= datetime.fromisoformat(e["committed"].replace("Z", "+00:00")) <= now:
        reasons.append("activity")
    if e["license"] not in licenses:
        reasons.append("license")
    if not re.fullmatch("[0-9a-f]{40}", row["commit"]):
        reasons.append("commit")
    return reasons


def rank(rows, now, licenses):
    for row in rows:
        row["excluded"] = gates(row, now, licenses)
        row["profile"] = profile(row["evidence"])
    profiles = Counter(r["profile"] for r in rows if not r["excluded"])
    for row in rows:
        e = row["evidence"]
        size = e["skills"]
        peers = profiles[row["profile"]] + bool(row["excluded"])
        resource_count = e["with_resources"]
        row["scores"] = {
            "tree": 5 * (sum(size >= n for n in (5, 25, 100)) + (e["depth"] >= 3) + (e["groups"] >= 2)),
            "resources": 3 * len(e["resource_types"]) + 4 * ((resource_count > 0) + (0 < size <= 2 * resource_count)),
            "hosts": min(15, 5 * len(e["hosts"])),
            "versions": 3 * bool(e["tag"]) + 4 * (bool(e["release"]) + e["history"] + e["ci"]),
            "distinct": 15 if peers == 1 else 10 if peers == 2 else 5,
            "community": sum(e["stars"] >= n for n in (1000, 5000, 10000, 25000, 50000)) * 2,
        }
        row["score"] = sum(row["scores"].values())
        if row["score"] < 70:
            row["excluded"].append("score")
    return sorted(rows, key=lambda r: (-r["score"], r["repository"].lower()))

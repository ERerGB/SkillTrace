"""Generate the public weekly radar from official sources and the last saved snapshot."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

CATALOG = "humanfrontier/skillcatalog-releases"
DOCS = "https://skillcatalog.dev/llms-full.txt"
CLI = "https://skillcatalog.dev/docs/reference/cli/"
RELEASES = f"https://github.com/{CATALOG}/releases"
ARCHIVE = re.compile(r"skc-.+?-(?P<arch>[^-]+)-(?:[^-]+-)?linux(?:-[\w.-]+)?\.tar\.gz$")
FEATURES = {
    "Single-Skill rollback": (
        r"\b(skill|skills|installation|item|entry|artifact)\b",
        r"roll[ -]?back|roll(?:s|ed)? back|revert|restore.{0,50}(previous|retained|older|version|revision)|downgrade|undo",
    ),
    "Cross-workspace failure recovery": (
        r"workspaces?|profiles?|multi[- ]?target|deployments?|multiple projects|batch",
        r"recover|resum|compensat|partial|interrupted|retry|journal",
    ),
}
PRIOR = Path("previous/snapshot.json")
OUT = Path("radar")


def github(endpoint):
    result = subprocess.run(
        ["gh", "api", "--paginate", endpoint, "--jq", ".[] | @json"],
        capture_output=True, text=True, check=True, timeout=70,
    )
    return [json.loads(line) for line in result.stdout.splitlines() if line]


def fetch(url):
    req = Request(url, headers={"User-Agent": "SkillTrace-weekly-radar/1.0"})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=18) as res:
                return res.read()
        except (URLError, TimeoutError) as exc:
            if (isinstance(exc, HTTPError) and exc.code < 500) or attempt == 2:
                raise
            time.sleep(1 + attempt)


def safe(value):
    # Public upstream text is untrusted; keep it inert in rendered Markdown.
    return re.sub(r"([^\w\s])", r"\\\1", " ".join(str(value).split())[:300])


def observe_catalog(now, prev):
    releases = github(f"repos/{CATALOG}/releases?per_page=100")
    published = [r for r in releases if not r["draft"] and not r["prerelease"]]
    newest = max(published, key=lambda r: r["published_at"])
    assets = {}
    for release in published:
        for asset in release["assets"]:
            match = ARCHIVE.fullmatch(asset["name"])
            if match:
                assets[str(asset["id"])] = {
                    "arch": match["arch"], "tag": release["tag_name"],
                    "count": asset["download_count"], "created": asset["created_at"],
                }
    if not assets:
        raise ValueError("No recognized Linux CLI archives in release feed")
    current = {"at": now, "assets": assets, "latest": newest["tag_name"]}
    totals = Counter()
    deltas = Counter()
    incomplete = set()
    for key, asset in assets.items():
        arch = asset["arch"]
        totals[arch] += asset["count"]
        if not prev:
            continue
        old = prev["assets"].get(key)
        if old and asset["count"] >= old["count"]:
            deltas[arch] += asset["count"] - old["count"]
        elif not old and asset["created"] > prev["at"]:
            deltas[arch] += asset["count"]
        else:
            incomplete.add(arch)
    if prev:
        for key, old in prev["assets"].items():
            if key not in assets:
                incomplete.add(old["arch"])
    lines = [f"Across {len(assets)} Linux CLI archives from public stable releases:"]
    for arch in sorted(totals.keys() | incomplete):
        change = "baseline" if not prev else f"+{deltas[arch]:,}"
        if arch in incomplete:
            change = "unknown (asset missing, reset, or lacks a comparable baseline)"
        lines.append(f"- {safe(arch)}: {totals[arch]:,} observed cumulative downloads; {change}.")
    if prev:
        change = "unknown" if incomplete else f"+{sum(deltas.values()):,}"
        lines.append(f"Total interval change: **{change}**. Observation interval: {prev['at']} to {now}.")
    else:
        lines.append("**First observation:** weekly growth unknown until the next snapshot.")
    latest = ", ".join(f"{a['arch']} {a['count']:,}" for a in assets.values() if a["tag"] == newest["tag_name"])
    lines.append(f"Latest stable release [{newest['tag_name']}]({newest['html_url']}), Linux archives: {latest or 'none'}.")
    lines.append(f"Downloads include repeat requests. [Asset counters]({RELEASES})")
    return current, lines


def observe_features(now, prev):
    raw = fetch(DOCS).decode()
    if len(raw) < 8000 or "skc " not in raw or "changelog" not in raw.lower():
        raise ValueError("Unexpected official documentation format")
    # Diff paragraphs, including CLI reference, release notes and recovery guidance.
    paragraphs = [" ".join(p.split()) for p in raw.split("\n\n") if p.strip()]
    releases = github(f"repos/{CATALOG}/releases?per_page=100")
    for release in releases:
        if not release["draft"] and not release["prerelease"]:
            paragraphs.extend(" ".join(p.split()) for p in (release["body"] or "").splitlines() if p.strip())
    indexed = {hashlib.sha256(p.encode()).hexdigest(): p for p in paragraphs}
    old = set(prev["hashes"]) if prev else set()
    changes = [p for digest, p in indexed.items() if digest not in old]
    lines = []
    for label, patterns in FEATURES.items():
        hits = [p for p in changes if all(re.search(pattern, p, re.I) for pattern in patterns)]
        if not prev:
            msg = "baseline captured. See the [review of v0.12.1](https://github.com/ERerGB/SkillTrace/blob/main/docs/ecosystem-radar/skillcatalog-comparison.md) for the initial assessment"
        elif hits:
            msg = f"review required ({len(hits)} new or changed evidence paragraphs)"
        elif old - indexed.keys():
            msg = "no matching new evidence; documentation changed"
        else:
            msg = "no matching new evidence"
        lines.append(f"- **{label}:** {msg}.")
        if prev:
            for p in hits[:2]:
                lines.append(f"  - {safe(p)}")
    lines.append(f"[Official documentation]({DOCS}) · [CLI reference]({CLI}) · [Releases]({RELEASES}). Review flagged passages for scope, shipped version, and a documented command.")
    return {"at": now, "hashes": sorted(indexed)}, lines


def observe_names(now, prev):
    names = {}
    for registry, prefix in [("npm", "https://registry.npmjs.org/"), ("PyPI", "https://pypi.org/pypi/")]:
        for name in ("skilltrace", "skills-auditor", "skltrace"):
            try:
                url = prefix + name + ("/latest" if registry == "npm" else "/json")
                data = json.loads(fetch(url))
                pkg = data if registry == "npm" else data["info"]
                detail = pkg["version"]
                if registry == "npm":
                    detail += f", bin={json.dumps(pkg.get('bin', {}), sort_keys=True)}"
            except HTTPError as exc:
                if exc.code != 404:
                    raise
                if registry == "npm":
                    try:
                        fetch(prefix + name)
                        detail = "registered without a latest release"
                    except HTTPError as bare:
                        if bare.code != 404:
                            raise
                        detail = "no public entry"
                else:
                    detail = "no public entry"
            names[f"{registry} {name}"] = detail
    lines = []
    for key, detail in names.items():
        if not prev or prev["names"].get(key) != detail:
            before = f"{safe(prev['names'].get(key, 'unknown'))} → " if prev else ""
            lines.append(f"- {key}: {before}{safe(detail)}.")
    return {"at": now, "names": names}, lines or ["No observed registration or executable-map changes."]


def observe_activity(now, prev, repo, kind):
    since = prev["at"] if prev else (datetime.fromisoformat(now.replace("Z", "+00:00")) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if kind == "issues":
        rows = github(f"repos/{repo}/issues?state=all&since={since}&sort=updated&direction=desc&per_page=100")
        fields = ("updated_at", "title")
    elif kind == "commits":
        rows = github(f"repos/{repo}/commits?since={since}&until={now}&per_page=100")
        rows = [dict(r, date=r["commit"]["committer"]["date"], title=r["commit"]["message"].splitlines()[0]) for r in rows]
        fields = ("date", "title")
    else:
        # Stable releases in a time window; the feed can contain many prereleases.
        rows = []
        for page in range(1, 101):
            result = subprocess.run(["gh", "api", f"repos/{repo}/releases?per_page=50&page={page}"],
                                    capture_output=True, text=True, check=True, timeout=45)
            batch = json.loads(result.stdout)
            rows.extend(r for r in batch if not r["draft"] and not r["prerelease"])
            if len(batch) < 50 or max((r["published_at"] or "" for r in batch), default="") < since:
                break
        fields = ("published_at", "tag_name")
    relevant = [r for r in rows if since < (r.get(fields[0]) or "") <= now]
    evidence = []
    for row in relevant[:3]:
        link = f"[{safe(row[fields[1]])}]({row['html_url']})"
        detail = ""
        if kind == "releases":
            lines = (row["body"] or "").splitlines()
            topic = re.compile(r"\b(skill|skills|rollback|sync|recovery|hook|installation|plugin|plugins|workspace|workspaces)\b", re.I)
            match = next((line for line in lines if topic.search(line) and line.lstrip().startswith(("-", "*"))), None)
            if match:
                detail = " — " + safe(match.strip("-* "))
        evidence.append(f"- {row[fields[0]][:10]} {link}{detail}")
    return {"at": now}, [f"{len(relevant)} public records in the interval."] + evidence


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    previous = json.loads(PRIOR.read_text()) if PRIOR.exists() else {}
    OUT.mkdir(exist_ok=True)
    sections = [("Linux CLI downloads", observe_catalog), ("SkillCatalog rollback and recovery", observe_features),
                ("Package identity", observe_names)]
    for repo,kind in [("ERerGB/SkillTrace","issues"),("agentskills/agentskills","commits"),
                      ("openai/codex","releases"),("anthropics/claude-code","releases"),
                      ("vercel-labs/skills","releases"),("andrewhowdencom/skr","releases"),
                      ("hideya/skilltrace","commits")]:
        sections.append((repo, lambda n,p,r=repo,k=kind: observe_activity(n,p,r,k)))
    snapshot = previous.copy()
    local = datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Shanghai"))
    lines = [f"# Skill Trace ecosystem radar · {local:%Y-%m-%d}", "", f"Public sources checked at {now}.",
             "", "## SkillCatalog and distribution"]
    for index, (heading, collector) in enumerate(sections):
        if index == 3:
            lines.extend(["", "<details><summary>Upstream releases, user feedback and competitors</summary>", ""])
        try:
            state, notes = collector(now, previous.get(heading))
            snapshot[heading] = state
        except Exception as exc:
            print(f"{heading}: {exc}", file=sys.stderr)
            notes = ["**Unknown:** source check failed; previous successful baseline retained."]
        lines.extend(["", f"### {heading}", "", *notes])
    if snapshot == previous:
        raise RuntimeError("All source checks failed")
    lines.extend(["", "</details>", "", "Independent handoff, active teams, target drift and rollback outcomes require voluntarily shared receipts; public activity alone cannot establish adoption."])
    (OUT / "snapshot.json").write_text(json.dumps(snapshot))
    (OUT / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()

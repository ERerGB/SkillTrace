#!/usr/bin/env python3
"""Fail closed on public brand, canonical onboarding and preserved identifiers."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BRAND = "SkillTrace"
REPO = "https://github.com/ERerGB/SkillTrace"
DOCS = "https://docs.skilltrace.workers.dev"
LANDINGS = ("skillscope.dev", "skillreceipt.dev", "shipskills.dev", "skillcustoms.dev")
LANDING_ARTICLES = {
    "skillscope.dev": ("/blog/sync-agent-skills-claude-code-cursor-codex/",),
    "skillreceipt.dev": ("/blog/agent-skill-change-approval-for-teams/",),
    "shipskills.dev": ("/blog/version-deploy-agent-skills-like-code/",),
    "skillcustoms.dev": ("/blog/vet-third-party-skill-md-before-installing/", "/skill-md-audit-checklist/"),
}
LEGACY_ENTRIES = ("https://skillsauditor.dev/", "https://skills-auditor-guide.skilltrace.workers.dev/guide")
LEGACY = "https://github.com/ERerGB/skills-auditor"
VERSION = re.compile(r"\d+\.\d+\.\d+")


def wheel_url(version):
    return f"{REPO}/releases/download/v{version}/skills_auditor-{version}-py3-none-any.whl"


def source_checks(root, version):
    def read(name):
        return (root / name).read_text(encoding="utf-8")

    checks = {}
    for path, h1 in (("README.md", "# SkillTrace"), ("SKILL.md", "# SkillTrace"),
                     ("docs/install.md", "# Install SkillTrace"),
                     ("docs/zh-CN/install.md", "# 安装 SkillTrace")):
        s = read(path)
        checks[path + ":heading"] = next((v for v in s.splitlines() if v.startswith("# ")), "") == h1
    for path in ("README.md", "docs/install.md", "docs/zh-CN/install.md",
                 "docs/getting-started.md", "docs/zh-CN/getting-started.md"):
        s = read(path)
        checks[path + ":repo"] = REPO in s and LEGACY not in s
        checks[path + ":version"] = (
            wheel_url(version) in s if path.endswith("install.md")
            else f"--branch v{version} " in s
        )
        checks[path + ":cli"] = "skills-audit" in s
    project = read("pyproject.toml")
    checks["package-identity"] = bool(re.search(r'^name = "skills-auditor"$', project, re.M))
    checks["console-identity"] = 'skills-audit = "skills_auditor.cli:main"' in project
    checks["branded-console"] = 'skilltrace = "skills_auditor.entrypoints:skilltrace_main"' in project
    checks["branded-console-docs"] = all("`skilltrace`" in read(path) for path in ("README.md", "docs/install.md", "docs/zh-CN/install.md"))
    checks["license-identity"] = 'license = "LicenseRef-Skills-Auditor-1.0"' in project
    checks["package-urls"] = REPO in project and DOCS in project and LEGACY not in project
    checks["skill-identity"] = bool(re.search(r'^name: skills-auditor$', read("SKILL.md"), re.M))
    market = json.loads(read(".agents/plugins/marketplace.json"))
    plug = json.loads(read("plugins/skill-trace/.codex-plugin/plugin.json"))
    checks["marketplace-identity"] = market["name"] == "skills-auditor-local"
    checks["plugin-identity"] = plug["name"] == "skill-trace" and any(
        p["name"] == "skill-trace" for p in market["plugins"])
    checks["marketplace-display"] = market["interface"]["displayName"] == "SkillTrace Local"
    checks["plugin-producer"] = plug["interface"]["developerName"] == BRAND
    return checks


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = []
        self.title_done = False
        self.in_title = False
        self.svg = 0
        self.skip = 0
        self.text = []
        self.attrs = []
        self.meta = {}
        self.links = []
        self.header = []
        self.in_header = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "svg":
            self.svg += 1
        if tag == "title" and not self.svg and not self.title_done:
            self.in_title = True
        if tag == "header":
            self.in_header = True
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "meta":
            name = attrs.get("property", attrs.get("name", ""))
            self.meta[name] = attrs.get("content") or ""
        if tag == "a":
            self.links.append(attrs.get("href") or "")
        self.attrs.extend(v for k, v in attrs.items() if v and (k.startswith("data-") or k == "href"))

    def handle_endtag(self, tag):
        if tag == "svg":
            self.svg = max(0, self.svg - 1)
        if tag == "title" and self.in_title:
            self.in_title = False
            self.title_done = True
        if tag == "header":
            self.in_header = False
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if not self.skip:
            self.text.append(data)
            if self.in_header:
                self.header.append(data)


def page_checks(data, version, landing=False):
    page = Page()
    page.feed(data.decode("utf-8"))
    title = " ".join(page.title)
    visible = " ".join(page.text)
    legacy_display = re.compile(r"\bskills[- ]auditor\b", re.I)
    result = {"title": bool(re.search(r"\bSkillTrace\b", title)) and not legacy_display.search(title)}
    if not landing:
        return result
    content = data.decode("utf-8")
    # All public installer URLs, including encoded copy-to-clipboard text in attributes.
    links = re.findall(r"https://github\.com/ERerGB/[^\s\"'<>]+?/releases/download/v\d+\.\d+\.\d+/skills_auditor-\d+\.\d+\.\d+-py3-none-any\.whl",
                       content, re.I)
    result.update({
        "og-brand": page.meta.get("og:site_name") == BRAND,
        "visible-brand": bool(re.search(r"\bSkillTrace\b", visible)),
        "canonical-cta": any(link.rstrip("/") == REPO for link in page.links),
        "stable-install": wheel_url(version) in content,
        "all-wheel-links-pinned": bool(links) and set(links) == {wheel_url(version)},
        "no-unpinned-git": not re.search(r"git\+https://github\.com/ERerGB/(?:skills-auditor|SkillTrace)\.git(?!@)", content, re.I),
        "no-old-repo-url": LEGACY.lower() not in content.lower(),
        "no-current-mit-claim": not re.search(r"\bMIT\s+open[ -]source\b", visible, re.I),
    })
    return result


def onboarding_content(data, version, html=True, required_install=False):
    """Validate optional executable install instructions separately from prose history."""
    raw = data.decode("utf-8")
    visible = raw
    title = True
    if html:
        page = Page()
        page.feed(raw)
        title = bool(page_checks(data, version)["title"])
        visible = " ".join(page.text)
    else:
        title = raw.splitlines()[0].startswith("# SkillTrace")
    wheel_links = re.findall(r"https://github\.com/ERerGB/[^\s\"'<>]+?/releases/download/v\d+\.\d+\.\d+/skills_auditor-\d+\.\d+\.\d+-py3-none-any\.whl", raw, re.I)
    clone_lines = re.findall(r"git\s+clone[^\n]{0,200}?https://github\.com/ERerGB/SkillTrace\.git", visible)
    return {
        "title": title,
        "canonical-link": LEGACY.lower() not in raw.lower(),
        "wheel-links": (bool(wheel_links) or not required_install) and all(u == wheel_url(version) for u in wheel_links),
        "pinned-clone": all(re.search(r"--branch\s+v" + re.escape(version) + r"(?![\d.])", line) for line in clone_lines),
        "no-current-mit-claim": not re.search(r"\bMIT\s+open[ -]source\b", visible, re.I),
    }


def landing_checks(host, version, get):
    result = {}
    for path in ("/", "/llms.txt", *LANDING_ARTICLES[host]):
        try:
            data = get(host, path)
            checks = page_checks(data, version, True) if path == "/" else onboarding_content(data, version, path != "/llms.txt", path == "/llms.txt")
            result.update({path + ":" + k: bool(v) for k,v in checks.items()})
        except Exception:
            result[path + ":fetch"] = False
    return result


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "SkillTrace branding verifier", "Cache-Control": "no-cache"}), timeout=15) as response:
        if urlsplit(response.geturl()).netloc != urlsplit(url).netloc:
            raise ValueError("unexpected external redirect")
        data = response.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("response exceeds bound")
        return data


def docs_checks(origin, version, get=fetch):
    u = urlsplit(origin)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("invalid HTTPS documentation origin")
    origin = origin.rstrip("/")
    manifest = json.loads(get(origin + "/docs-release.json"))
    pages = manifest.get("pages")
    required = {"/", "/zh-cn/", "/docs/install", "/zh-cn/docs/install",
                "/docs/releases/" + version, "/zh-cn/docs/releases/" + version}
    if not isinstance(pages, dict) or not required.issubset(pages) or not 1 <= len(pages) <= 256:
        raise ValueError("missing published page inventory")
    if any(not isinstance(p, str) or not p.startswith("/") or p.startswith("//") or "?" in p or "#" in p for p in pages):
        raise ValueError("invalid inventory route")

    def check(path):
        try:
            data = get(origin + path)
            return path, bool(page_checks(data, version)["title"] and hashlib.sha256(data).hexdigest() == pages[path])
        except Exception:
            return path, False
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(check, sorted(pages)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=runpy.run_path(str(ROOT / "skills_auditor/_version.py"))["__version__"])
    parser.add_argument("--source", action="store_true")
    parser.add_argument("--docs-origin")
    parser.add_argument("--live-landings", action="store_true")
    parser.add_argument("--preview-landings", action="store_true", help="verify /branding-preview/<host>/index.html on selected docs preview")
    parser.add_argument("--landing-dir", type=Path, help="test isolated rendered files <host>/index.html")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not VERSION.fullmatch(args.version) or not (args.source or args.docs_origin or args.live_landings or args.landing_dir):
        parser.error("require a semantic version and at least one selected gate")
    if args.preview_landings and not args.docs_origin:
        parser.error("--preview-landings requires --docs-origin")
    result = {}
    if args.source:
        result.update({"source:" + k: bool(v) for k, v in source_checks(ROOT, args.version).items()})
    if args.docs_origin:
        try:
            result.update({"docs:" + k: v for k, v in docs_checks(args.docs_origin, args.version).items()})
        except Exception:
            result["docs:inventory"] = False
    def preview_path(host, path):
        return args.docs_origin.rstrip("/") + "/branding-preview/" + host + path + ("index.html" if path.endswith("/") else "")
    def artifact_path(host, path):
        return args.landing_dir / host / (path.lstrip("/") + ("index.html" if path.endswith("/") else ""))
    for mode, getter in (
        ("live", (lambda h,p: fetch("https://" + h + p)) if args.live_landings else None),
        ("preview", (lambda h,p: fetch(preview_path(h,p))) if args.preview_landings else None),
        ("artifact", (lambda h,p: artifact_path(h,p).read_bytes()) if args.landing_dir else None),
    ):
        if getter is None:
            continue
        for host in LANDINGS:
            prefix = mode + ":" + host + ":"
            result.update({prefix+k: v for k,v in landing_checks(host,args.version,getter).items()})
    if args.live_landings:
        for url in LEGACY_ENTRIES:
            try:
                result.update({url + ":" + k: bool(v) for k,v in onboarding_content(fetch(url),args.version,True,True).items()})
            except Exception:
                result[url + ":fetch"] = False
    failed = [key for key, ok in result.items() if not ok]
    status = "BLOCKED" if failed else "PASS"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"status": status, "version": args.version, "checks": result, "failed": failed}, indent=2, sort_keys=True) + "\n")
    print(f"Branding gate {status}: {len(result)-len(failed)}/{len(result)}; failed: {', '.join(failed)}")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())

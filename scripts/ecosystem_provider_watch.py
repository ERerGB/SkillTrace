"""Load watch inputs and compare official provider documentation without using account data."""

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE_FILE = Path(__file__).resolve().parents[1] / "config" / "ecosystem-provider-watch.json"
TRUSTED_HOSTS = {
    "developers.notion.com", "www.notion.com", "raw.githubusercontent.com",
    "docs.skillhub.fyi", "docs.cloudsmith.com", "grimoire.rs",
    "support.claude.com", "code.claude.com", "platform.claude.com",
}
KINDS = {"workspace", "public registry", "private registry", "artifact registry",
         "artifact format reference", "bridge comparator", "downstream host"}
SIGNALS = {
    "scope and policy": r"permission|workspace|visibility|private|policy|scope",
    "publication and version": r"publish|version|releas|signed|digest|immutable",
    "native delivery and dependencies": r"install|download|supporting files|dependenc|native|offline",
    "recipient review and recovery": r"review|deferr|approv|overwrite|roll.?back|local edit|customiz|conflict|drift",
}



MAX_RESPONSE_BYTES = 2_000_000


def trusted_url(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc in TRUSTED_HOSTS


class OfficialSourceRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted_url(newurl):
            raise ValueError("Redirect left the official source allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_provider(url):
    if not trusted_url(url):
        raise ValueError("Provider URL is not an official HTTPS source")
    request = Request(url, headers={"User-Agent": "SkillTrace-weekly-radar/1.0"})
    with build_opener(OfficialSourceRedirect()).open(request, timeout=10) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Provider document exceeded the size limit")
    return body


def load_provider_sources(path=SOURCE_FILE):
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty provider source list")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"id", "provider", "kind", "url", "format", "require"}:
            raise ValueError("Invalid provider source record")
        if not all(isinstance(row[k], str) for k in ("id", "provider", "kind", "url", "format")):
            raise ValueError("Invalid provider source field")
        source_id = row["id"]
        url = urlsplit(row["url"])
        if (not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", source_id) or source_id in ids
                or not re.fullmatch(r"[A-Za-z0-9 .()/-]{1,60}", row["provider"])
                or row["kind"] not in KINDS or row["format"] not in {"markdown", "html"}
                or not trusted_url(row["url"])
                or not re.fullmatch(r"/[A-Za-z0-9_./-]+", url.path)
                or url.fragment or url.query):
            raise ValueError(f"Invalid or duplicate provider source: {source_id}")
        if (not isinstance(row["require"], list) or len(row["require"]) < 2
                or not all(isinstance(x, str) and x.strip() for x in row["require"])):
            raise ValueError(f"Missing source validation anchors: {source_id}")
        ids.add(source_id)
    return rows


class DocumentText(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "aside", "noscript", "template", "svg"}
    BLOCK = {"p", "li", "pre", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.skipped = []
        self.started = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipped.append(tag)
        if not self.skipped and tag in self.BLOCK:
            self.started = True
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.skipped:
            if tag == self.skipped[-1]:
                self.skipped.pop()
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipped and self.started:
            self.parts.append(data.replace("\n", " "))


def evidence_lines(raw, source):
    body = raw.decode("utf-8")
    if source["format"] == "html":
        parser = DocumentText()
        parser.feed(body)
        body = "".join(parser.parts)
    elif re.match(r"\s*(?:<!doctype|<html)", body, re.I):
        raise ValueError("Expected Markdown, got HTML")
    lines = list(dict.fromkeys(" ".join(line.split()) for line in body.splitlines() if line.strip()))
    content = "\n".join(lines).casefold()
    if len(content) < 200 or any(anchor.casefold() not in content for anchor in source["require"]):
        raise ValueError("Expected official document content not found")
    return lines


def observe_provider(now, prior, source, fetch):
    lines = evidence_lines(fetch(source["url"]), source)
    identity = {k: source[k] for k in ("url", "format")}
    if not prior or prior.get("source") != identity:
        prior = None
    current = {hashlib.sha256(line.encode()).hexdigest(): line for line in lines}
    old_hashes = set(prior["hashes"]) if prior else set()
    added = [line for key, line in current.items() if key not in old_hashes]
    counts = {name: sum(bool(re.search(pattern, line, re.I)) for line in added)
              for name, pattern in SIGNALS.items()}
    if not prior:
        notes = ["First successful observation; this is a baseline, not a new release."]
    elif set(current) == old_hashes:
        notes = [f"No observed text change since {prior['at']}."]
    else:
        notes = [f"Official text changed since {prior['at']} (added/edited: {len(added)}, removed/edited: "
                 f"{len(old_hashes - current.keys())}). Review before claiming shipped behavior."]
        flagged = [f"{key}: {value}" for key, value in counts.items() if value]
        if flagged:
            notes.append("- Review signals: " + "; ".join(flagged) + ".")
    label = f"{source['provider']} ({source['kind']})"
    notes.append(f"[{label}: official source]({source['url']}).")
    return {"at": now, "hashes": sorted(current), "source": identity}, notes

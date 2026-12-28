"""Bounded, read-only proposals from one explicitly pinned Git Skill package.

Git object identity is verified, but references in prose are not approval,
activation, complete dependency enumeration, package publication, or host reads.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import stat
from urllib.parse import unquote, urlsplit

from .features import COLLECTION, require_enabled
from .platform_support import require_posix_backend
from .protocol import _frontmatter, _markdown_edges
from .workspace.common import decode_json

MAX_OBJECT = 1024 * 1024
MAX_ENTRIES = 512
MAX_DOCUMENTS = 64
MAX_REFERENCES = 1024
MAX_REVIEWED_RELATIONS = 128
MAX_REVIEWED_EVIDENCE_BYTES = 8 * 1024 * 1024
MAX_DEPTH = 24
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_ASSET_DIRS = ("references/", "assets/", "scripts/")
# A literal host-documented package-directory placeholder in an inline
# code token is evidence for review only; never parse or execute commands.
_BASE_DIR_TOKEN = re.compile(r"(?:^|\s)(\{baseDir\}/(?:references|assets|scripts)/[A-Za-z0-9._/-]+)(?=$|\s)")
# Bare filename prose is not a required relation. Only a small explicit grammar
# produces this *suggested* condition; a reviewed decision still controls scope.
_CHECK_FAILURE = re.compile(r"When a check fails, open the named section of\s+`([A-Za-z0-9_/-]+\.md)`")


class CollectionInputError(ValueError):
    """A bounded input or unavailable Git object, without raw source contents."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _digest(value):
    return _sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def _path(value, *, root=False):
    if (not isinstance(value, str) or not value or len(value) > 512 or "\\" in value
            or any(ord(x) < 32 or ord(x) == 127 for x in value)):
        raise CollectionInputError("Expected a bounded relative source path")
    p = PurePosixPath(value)
    if p.is_absolute() or str(p) != value or value == "." or ".." in p.parts:
        raise CollectionInputError("Expected a normalized relative source path")
    if root and (p.name != "SKILL.md" or len(p.parts) > MAX_DEPTH):
        raise CollectionInputError("Select one exact SKILL.md entry")
    return p


class _Git:
    def __init__(self, repo, commit):
        if not isinstance(commit, str) or not _SHA.fullmatch(commit):
            raise CollectionInputError("Select an exact full Git commit object ID")
        self.repo = Path(repo).resolve(strict=True)
        if not self.repo.is_dir():
            raise CollectionInputError("Select an existing local Git repository")
        self.width = len(commit) // 2
        bare = self._git("rev-parse", "--is-bare-repository").strip()
        if bare not in (b"true", b"false"):
            raise CollectionInputError("Cannot identify the local repository")
        marker = "--absolute-git-dir" if bare == b"true" else "--show-toplevel"
        try:
            actual_root = Path(os.fsdecode(self._git("rev-parse", marker).rstrip(b"\n"))).resolve()
        except (ValueError, OSError):
            raise CollectionInputError("Cannot identify the local repository") from None
        if actual_root != self.repo:
            raise CollectionInputError("Select the exact local Git repository root")
        raw = self.object(commit, "commit")
        tree = raw.split(b"\n", 1)[0]
        if not tree.startswith(b"tree "):
            raise CollectionInputError("Invalid Git commit tree")
        self.tree_oid = tree[5:].decode("ascii")

    def _git(self, *args):
        # No lazy fetching or replace refs; no checkout, filters, invocation of
        # the Skill or git hooks. Do not inherit caller-controlled Git settings.
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")}
        env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
        try:
            result = subprocess.run(["git", "-c", "protocol.allow=never", "-C", str(self.repo), *args],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=15, check=True)
            return result.stdout
        except (OSError, subprocess.SubprocessError):
            raise CollectionInputError("Local Git evidence is unavailable") from None

    def object(self, oid, kind):
        if not isinstance(oid, str) or len(oid) != self.width * 2 or not _SHA.fullmatch(oid):
            raise CollectionInputError("Invalid Git object ID")
        size_raw = self._git("cat-file", "-s", oid)
        try:
            size = int(size_raw)
        except ValueError:
            raise CollectionInputError("Invalid Git object size") from None
        if size < 0 or size > MAX_OBJECT:
            raise CollectionInputError("Git object exceeds the inspection limit")
        raw = self._git("cat-file", kind, oid)
        data = (f"{kind} {len(raw)}\0").encode() + raw
        actual = hashlib.new("sha1" if self.width == 20 else "sha256", data).hexdigest()
        if len(raw) != size or actual != oid:
            raise CollectionInputError("Git object identity does not match")
        return raw

    def tree(self, oid):
        raw = self.object(oid, "tree")
        rows = {}
        while raw:
            try:
                field, tail = raw.split(b"\0", 1)
                mode, name = field.split(b" ", 1)
                name = name.decode("utf-8")
                mode = mode.decode("ascii")
            except (ValueError, UnicodeError):
                raise CollectionInputError("Invalid Git tree entry") from None
            if len(tail) < self.width or mode not in ("40000", "100644", "100755", "120000", "160000"):
                raise CollectionInputError("Unsupported Git tree entry")
            if name in (".", "..") or "/" in name or name in rows:
                raise CollectionInputError("Ambiguous Git tree entry")
            _path(name)
            rows[name] = (mode, tail[:self.width].hex())
            raw = tail[self.width:]
            if len(rows) > MAX_ENTRIES:
                raise CollectionInputError("Git tree exceeds the inspection limit")
        return rows

    def inventory(self, entry):
        p = _path(entry, root=True)
        tree = self.tree_oid
        for part in p.parts[:-1]:
            row = self.tree(tree).get(part)
            if row is None or row[0] != "40000":
                raise CollectionInputError("Selected Skill package is not a Git directory")
            tree = row[1]
        inventory = {}
        count = 0

        def walk(oid, prefix, depth):
            nonlocal count
            if depth > MAX_DEPTH:
                raise CollectionInputError("Package exceeds the inspection depth")
            for name, (mode, child) in sorted(self.tree(oid).items()):
                count += 1
                if count > MAX_ENTRIES:
                    raise CollectionInputError("Package exceeds the inspection entry limit")
                path = prefix + name
                if mode == "40000":
                    walk(child, path + "/", depth + 1)
                else:
                    inventory[path] = {"mode": mode, "oid": child}

        walk(tree, "", 0)
        if inventory.get("SKILL.md", {}).get("mode") not in ("100644", "100755"):
            raise CollectionInputError("Selected SKILL.md is not a regular Git blob")
        return tree, inventory


def _references(text, root):
    if root:
        # Match the existing strict parser, not source-supplied YAML objects.
        _, body, offset = _frontmatter(text)
    else:
        body, offset = text, 0
    for row in _markdown_edges(body, offset):
        yield row["target"], row["location"], row["relation"], None
    # Only inspect prose lines outside CommonMark code fences. The existing
    # markdown parser provides locations for these inline text blocks.
    from markdown_it import MarkdownIt
    for block in MarkdownIt("commonmark").parse(body):
        if block.type != "inline":
            continue
        location = "lines:{}-{}".format(offset + block.map[0] + 1, offset + block.map[1])
        for token in block.children or []:
            if token.type == "code_inline":
                ref = token.content
                if re.fullmatch(r"(?:\./)?(?:references|assets|scripts)/[\w./-]+", ref):
                    yield ref, location, "mentions-path", None
                for match in _BASE_DIR_TOKEN.finditer(ref):
                    yield match[1], location, "base-dir-path", None
        # Source-specific syntax is recognized only as a review suggestion.
        for match in _CHECK_FAILURE.finditer(block.content):
            yield match[1], location, "conditional-path", "check_failed"


def _target(ref, source, inventory, *, base_dir=False):
    # External URLs, fragments, and absolute paths are not traversed or printed.
    if base_dir:
        # Unlike an ordinary relative path, this token explicitly claims the
        # selected package root. Reject non-normalized components and never
        # search a nested reference directory or actual host environment.
        if not ref.startswith("{baseDir}/"):
            return "unsupported", []
        relative = ref[len("{baseDir}/"):]
        try:
            _path(relative)
        except CollectionInputError:
            return "unsupported", []
        ref = relative
    try:
        u = urlsplit(ref)
    except ValueError:
        return "unsupported", []
    if u.scheme or u.netloc or u.query or not u.path or u.path.startswith("/"):
        return "outside_package", []
    path = unquote(u.path)
    if "\\" in path or len(path) > 512 or any(ord(x) < 32 or ord(x) == 127 for x in path):
        return "unsupported", []
    origins = [""] if base_dir else [posixpath.dirname(source)]
    if not base_dir and path.removeprefix("./").startswith(_ASSET_DIRS):
        origins.append("")
    local = sorted({posixpath.normpath(posixpath.join(base, path)) for base in origins})
    local = [p for p in local if p != "." and p != ".." and not p.startswith("../") and not p.startswith("/")]
    if not local:
        return "outside_package", []
    # Nested Skills are distinct package candidates; only the current selected
    # owner can be traversed implicitly. No symlink targets/submodule reads.
    nested = {posixpath.dirname(p) for p in inventory if p.endswith("/SKILL.md")}
    matches = [p for p in local if p in inventory]
    if len(matches) > 1:
        return "ambiguous", matches
    if not matches:
        return "missing", local
    p = matches[0]
    if any(p == d or p.startswith(d + "/") for d in nested):
        return "nested_skill", matches
    if inventory[p]["mode"] not in ("100644", "100755"):
        return "unsupported", matches
    return "present_in_tree", matches


def detect_git(repository, commit, entry):
    """Propose referenced resources in one pinned package, never declare a leaf.

    No installation, checkout, network, arbitrary external path, or state write.
    The inventory records Git blobs/modes, not materialized package bytes.
    """
    require_enabled(COLLECTION)
    require_posix_backend("collection detect")
    git = _Git(repository, commit)
    tree, inventory = git.inventory(entry)
    pending, visited, references = ["SKILL.md"], {}, {}
    attempted = set()
    problems = []
    while pending:
        source = pending.pop(0)
        if source in attempted:
            continue
        if len(attempted) >= MAX_DOCUMENTS:
            raise CollectionInputError("Referenced document limit exceeded")
        attempted.add(source)
        try:
            raw = git.object(inventory[source]["oid"], "blob")
        except CollectionInputError:
            if source == "SKILL.md":
                raise
            problems.append({"source": source, "reason": "referenced_blob_unavailable"})
            continue
        try:
            text = raw.decode("utf-8")
            visited[source] = _sha(raw)
            for ref, location, kind, hint in _references(text, source == "SKILL.md"):
                status, targets = _target(ref, source, inventory, base_dir=(kind == "base-dir-path"))
                if ref.startswith("#"):
                    continue
                row = {"source": source, "source_sha256": visited[source],
                       "location": location, "relation": kind, "status": status,
                       "reference_sha256": _sha(ref.encode("utf-8")),
                       "targets": targets, "condition_hint": hint}
                key = (source, location, row["reference_sha256"])
                prior = references.get(key)
                if prior is None or (hint is not None and prior["condition_hint"] is None):
                    references[key] = {**row, "id": _digest(row)}
                if len(references) > MAX_REFERENCES:
                    raise CollectionInputError("Reference limit exceeded")
                if status == "present_in_tree" and targets[0].lower().endswith(".md") and targets[0] not in attempted:
                    if targets[0] not in pending:
                        pending.append(targets[0])
        except CollectionInputError:
            raise
        except (UnicodeError, ValueError, RecursionError):
            problems.append({"source": source, "reason": "unparsed_document"})
    report = {"schema_version": "skilltrace-collection-detection/v1", "commit": commit,
              "entry": entry, "package_tree_oid": tree, "inventory": inventory,
              "documents": visited, "proposals": [references[k] for k in sorted(references)],
              "problems": problems, "status": "review_required",
              "semantic_completeness": "unknown", "owner_binding": "not_established"}
    report["detection_sha256"] = _digest(report)
    return report


def _reviewed_path_status(path, inventory):
    """The reviewer gives an exact root-relative path, never a lookup."""
    nested = {posixpath.dirname(p) for p in inventory if p.endswith("/SKILL.md")}
    if any(path == d or path.startswith(d + "/") for d in nested):
        return "nested_skill"
    row = inventory.get(path)
    if row is None:
        return "missing"
    if row["mode"] not in ("100644", "100755"):
        return "unsupported"
    return "present_in_tree"


def _decision(d):
    if not isinstance(d, dict) or "role" not in d:
        raise CollectionInputError("Invalid reference decision")
    role = d["role"]
    if role == "conditional":
        if set(d) != {"role", "active"} or (d["active"] is not None and type(d["active"]) is not bool):
            raise CollectionInputError("Conditional decision needs active true, false, or null")
        active = d["active"]
    elif role in ("required", "advisory", "optional", "excluded", "unknown") and set(d) == {"role"}:
        active = True if role == "required" else None if role == "unknown" else False
    else:
        raise CollectionInputError("Unsupported reference role")
    return role, active


def _reviewed_relations(git, report, supplied):
    """Validate explicit source evidence; it is never a detected proposal.

    A reviewer can cite an exact regular source file (including a script)
    and a package-relative resource path. We verify bytes, not what the
    code means; no file is executed, loaded as code, or parsed for intent.
    """
    if not isinstance(supplied, list) or len(supplied) > MAX_REVIEWED_RELATIONS:
        raise CollectionInputError("Expected a bounded list of reviewed local relations")
    inventory = report["inventory"]
    observed = {(p["source"], target) for p in report["proposals"] for target in p["targets"]}
    seen, evidence, rows, total = set(), {}, [], 0
    for relation in supplied:
        if not isinstance(relation, dict) or set(relation) != {"source", "source_sha256", "target", "decision"}:
            raise CollectionInputError("Expected exact reviewed source, target and decision")
        source, target = relation["source"], relation["target"]
        _path(source)
        _path(target)
        source_hash = relation["source_sha256"]
        if not isinstance(source_hash, str) or re.fullmatch(r"[0-9a-f]{64}", source_hash) is None:
            raise CollectionInputError("Expected a full reviewed source SHA256")
        role, active = _decision(relation["decision"])
        key = (source, target)
        if key in seen or key in observed:
            raise CollectionInputError("Duplicate or conflicting reviewed local relation")
        seen.add(key)
        if _reviewed_path_status(source, inventory) != "present_in_tree":
            raise CollectionInputError("Reviewed evidence source is not a regular file in the selected package")
        if source not in evidence:
            raw = git.object(inventory[source]["oid"], "blob")
            total += len(raw)
            if total > MAX_REVIEWED_EVIDENCE_BYTES:
                raise CollectionInputError("Reviewed source evidence exceeds its byte limit")
            evidence[source] = _sha(raw)
        if evidence[source] != source_hash:
            raise CollectionInputError("Reviewed source evidence digest differs")
        row = {
            "source": source, "source_sha256": source_hash, "location": "reviewed-source",
            "relation": "reviewed-explicit-path", "status": _reviewed_path_status(target, inventory),
            "reference_sha256": _sha(target.encode("utf-8")), "targets": [target], "condition_hint": None,
        }
        rows.append({**row, "id": _digest(row), "role": role, "active": active})
    return sorted(rows, key=lambda row: (row["source"], row["targets"][0]))


def preview_git_scope(repository, commit, entry, review):
    """Project reviewed *proposal* decisions, without sealing a dependency graph.

    Review is bound to today's deterministic detector receipt. It does not grant
    lifecycle approval. All active targets must have available pinned blobs.
    """
    report = detect_git(repository, commit, entry)
    if (not isinstance(review, dict) or set(review) not in ({"detection_sha256", "decisions"},
            {"detection_sha256", "decisions", "reviewed_relations"}) or not isinstance(review["decisions"], dict)):
        raise CollectionInputError("Expected an exact detection digest and decision mapping")
    if review["detection_sha256"] != report["detection_sha256"]:
        raise CollectionInputError("Detection evidence differs; review the new receipt")
    decisions = review["decisions"]
    if set(decisions) - {p["id"] for p in report["proposals"]}:
        raise CollectionInputError("Decision refers to an unknown proposal")
    selected = {"SKILL.md"}
    blocked, uncertain = [], []
    rows = []
    for p in report["proposals"]:
        key = p["id"]
        d = decisions.get(key, {"role": "unknown"})
        role, active = _decision(d)
        # A decision for a descendant does not activate its parent. Traverse
        # only a selected source document's active relations below.
        rows.append({**p, "role": role, "active": active})
    git = _Git(repository, commit)
    rows.extend(_reviewed_relations(git, report, review.get("reviewed_relations", [])))
    changed = True
    while changed:
        changed = False
        for row in rows:
            if row["source"] in selected and row["active"] is True and row["status"] == "present_in_tree":
                target = row["targets"][0]
                if target not in selected:
                    selected.add(target)
                    changed = True
    for row in rows:
        if row["source"] not in selected:
            continue
        if row["active"] is None:
            uncertain.append(row["id"])
        elif row["active"] and row["status"] != "present_in_tree":
            blocked.append(row["id"])
    # Actual readback of every selected blob is distinct from Git tree listing.
    unreadable = []
    for path in sorted(selected):
        try:
            git.object(report["inventory"][path]["oid"], "blob")
        except CollectionInputError:
            unreadable.append(path)
    # Cycles in explicit required reference paths are not a finished graph.
    edges = {p: set() for p in selected}
    for row in rows:
        if row["source"] in selected and row["active"] is True and row["status"] == "present_in_tree":
            edges[row["source"]].add(row["targets"][0])
    remaining = {p: len(children) for p, children in edges.items()}
    queue = [p for p in selected if remaining[p] == 0]
    processed = set()
    while queue:
        child = queue.pop()
        processed.add(child)
        for parent, children in edges.items():
            if child in children:
                remaining[parent] -= 1
                if remaining[parent] == 0:
                    queue.append(parent)
    cyclic_or_blocked = sorted(selected - processed)
    uncertain_documents = sorted(p["source"] for p in report["problems"] if p["source"] in selected)
    status = "blocked" if blocked or unreadable or cyclic_or_blocked else "review_required" if uncertain or uncertain_documents else "selected_scope_available"
    return {"schema_version": "skilltrace-collection-scope-preview/v1", "detection_sha256": report["detection_sha256"],
            "status": status, "selected_paths": sorted(selected), "blocked": blocked,
            "unreviewed": uncertain, "unparsed_documents": uncertain_documents,
            "unreadable_selected_paths": unreadable, "cycle_or_cycle_dependent": cyclic_or_blocked,
            "decisions": rows, "semantic_completeness": "unknown", "owner_binding": "not_established", "graph_sealed": False}


def read_review(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_OBJECT:
            raise CollectionInputError("Review must be a bounded regular file")
        raw = stream.read(MAX_OBJECT + 1)
        after = os.fstat(stream.fileno())
        if (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise CollectionInputError("Review changed while being read")
    if len(raw) > MAX_OBJECT:
        raise CollectionInputError("Review document exceeds the inspection limit")
    return decode_json(raw)

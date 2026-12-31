"""Prepare an existing workspace release from an explicitly reviewed Git graph.

The preview writes only private temporary validation trees. It does not enroll
a workspace, authenticate an upstream locator, install, or authorize delivery.
"""
import base64
import json
from pathlib import Path, PurePosixPath
import tempfile

from .collection_detection import CollectionInputError, _Git, _digest, _path, _sha
from .collection_graph import preview_git_graph
from .features import COLLECTION, require_enabled
from .workspace.common import MAX_BYTES, PREFIX, declaration, identifier, seal
from .workspace.source_identity import manifest_name, repository_url
from .workspace.sources import IGNORED, PLUGIN_MARKERS, unpack, _portable_path_key


def _standalone(git, entry):
    """Reject native plugin ownership, even if its marker isn't selected."""
    current = git.tree_oid
    for part in _path(entry, root=True).parts[:-1]:
        rows = git.tree(current)
        if PLUGIN_MARKERS.intersection(rows):
            raise CollectionInputError("Plugin-owned sources require native plugin delivery")
        if part not in rows or rows[part][0] != "40000":
            raise CollectionInputError("Source package boundary changed")
        current = rows[part][1]
    if PLUGIN_MARKERS.intersection(git.tree(current)):
        raise CollectionInputError("Plugin-owned sources require native plugin delivery")


def prepare_git_handoff(manifest, review, *, platforms):
    """Build a reviewed local-only release/declaration pair for new approval.

    Full physical package bytes, not only selected logical task references,
    are retained. Same-repository revision packages share an existing packet
    so relative paths inside the selected source layout are preserved.
    The ordinary workspace plan/apply/verify/rollback contract is unchanged.
    """
    require_enabled(COLLECTION)
    if (not isinstance(platforms, list) or not platforms or
            any(p not in ("codex", "claude-code") for p in platforms) or
            len(set(platforms)) != len(platforms)):
        raise CollectionInputError("Preview supports explicitly selected Codex and Claude Code targets")
    graph = preview_git_graph(manifest, review)
    if graph["status"] != "reviewed_source_graph_available":
        raise CollectionInputError("Only a fully reviewed active source graph may be packaged")
    from .cli import skill_alias_for_install_root
    roots = {_digest({"repository": repository_url(s["repository"]), "commit": s["commit"],
                      "entry": s["entry"]}): s["local_repo"] for s in manifest["sources"]}
    groups, aliases, files_evidence = {}, set(), {}
    total = 0
    for node in graph["verification_order"]:
        row = graph["nodes"][node]
        pin = row["pin"]
        if len(pin["commit"]) != 40:
            raise CollectionInputError("Workspace release requires a SHA-1 Git commit")
        git = _Git(roots[node], pin["commit"])
        _standalone(git, pin["entry"])
        tree, inventory = git.inventory(pin["entry"])
        physical = row["physical_readback"]
        if tree != physical["tree_oid"] or inventory != row["detection"]["inventory"]:
            raise CollectionInputError("Pinned source inventory changed")
        parent = PurePosixPath(pin["entry"]).parent
        if parent == PurePosixPath("."):
            raise CollectionInputError("Preview requires a standalone non-root Skill directory")
        key = "collection-" + _digest({"repository": pin["repository"], "commit": pin["commit"]})
        packet = groups.setdefault(key, {"origin": {"kind": "git", "repository": pin["repository"],
                    "commit": pin["commit"]}, "files": [], "entries": {}, "platforms": sorted(platforms),
                    "required_files": []})
        name = None
        for path, expected in sorted(physical["files"].items()):
            raw = git.object(expected["oid"], "blob")
            if (_sha(raw) != expected["sha256"] or len(raw) != expected["bytes"] or
                    inventory[path] != {"mode": expected["mode"], "oid": expected["oid"]}):
                raise CollectionInputError("Package file evidence changed")
            full = (parent / _path(path)).as_posix()
            if (set(PurePosixPath(full).parts) & (IGNORED | PLUGIN_MARKERS) or
                    raw.startswith(b"version https://git-lfs.github.com/spec/v1\n")):
                raise CollectionInputError("Package contains an unsupported or excluded member")
            total += len(raw)
            if total > MAX_BYTES:
                raise CollectionInputError("Collection exceeds workspace transport capacity")
            mode = 0o755 if expected["mode"] == "100755" else 0o644
            packet["files"].append({"path": full, "mode": mode, "kind": "file",
                                    "data": base64.b64encode(raw).decode("ascii")})
            packet["required_files"].append(full)
            if path == "SKILL.md":
                name, problem = manifest_name(raw, pin["entry"])
                if problem or not name:
                    raise CollectionInputError("Skill name cannot be resolved")
        if name is None:
            raise CollectionInputError("Expected one validated Skill entry")
        alias = identifier(skill_alias_for_install_root(name))
        folded = _portable_path_key(alias)
        if folded in aliases:
            raise CollectionInputError("Duplicate native alias requires explicit separate review")
        aliases.add(folded)
        packet["entries"][alias] = str(parent)
        files_evidence[node] = {"alias": alias, "source": key,
                                "package_readback_sha256": physical["readback_sha256"],
                                "files": len(physical["files"])}
    sources = {}
    for key, packet in sorted(groups.items()):
        packet["files"].sort(key=lambda file: file["path"])
        packet["required_files"].sort()
        # Reuse the existing Package boundary: path topology, bytes, exact
        # executable modes, dependency completeness, manifest and alias checks.
        with tempfile.TemporaryDirectory(prefix="skilltrace-collection-handoff-") as temp:
            packet["inspection"] = unpack(packet, Path(temp) / "tree")
        sources[key] = {**packet["origin"], "include": sorted(packet["entries"].values()),
                        "entries": packet["entries"], "platforms": packet["platforms"],
                        "required_files": packet["required_files"]}
    release = seal({"schema_version": PREFIX + "release/v1", "sources": groups}, "release_id")
    if len(json.dumps(release).encode()) > MAX_BYTES:
        raise CollectionInputError("Encoded collection exceeds workspace transport capacity")
    project = declaration({"schema_version": PREFIX + "declaration/v1",
                           "baseline": sorted(groups), "platforms": sorted(platforms),
                           "sources": sources})
    receipt = {"schema_version": "skilltrace-collection-handoff/v1", "status": "package_prepared",
               "observation_sha256": graph["observation_sha256"], "review_sha256": graph["review_sha256"],
               "release_id": release["release_id"], "declaration_sha256": _digest(project),
               "verification_order": graph["verification_order"], "packages": files_evidence,
               "platforms": sorted(platforms), "semantic_completeness": "unknown",
               "owner_binding": "claimed_locator_not_authenticated",
               "runtime_readiness": "not_established", "authorization": "separate_workspace_plan_required"}
    return {"receipt": receipt, "declaration": project, "release": release}


def preview_native_handoff(manifest, review, *, platform, project=None):
    """Index upstream-native copy installation; never run an installer.

    This is the separate path for marketplaces/plugin owners that cannot be
    converted into managed standalone releases. Verify only selected Skill
    folders, not the entire plugin, host trust, or semantic execution.
    """
    require_enabled(COLLECTION)
    if platform not in ("codex", "claude-code"):
        raise CollectionInputError("Preview supports Codex or Claude Code")
    graph = preview_git_graph(manifest, review)
    if graph["status"] != "reviewed_source_graph_available":
        raise CollectionInputError("Review the complete active graph before native handoff")
    from .cli import skill_alias_for_install_root, validate_skill_metadata
    from .lifecycle.snapshots import inspect_source
    roots = {_digest({"repository": repository_url(s["repository"]), "commit": s["commit"],
                      "entry": s["entry"]}): s["local_repo"] for s in manifest["sources"]}
    packages, aliases = {}, set()
    for node in graph["verification_order"]:
        row = graph["nodes"][node]
        pin = row["pin"]
        git = _Git(roots[node], pin["commit"])
        physical = row["physical_readback"]
        root = physical["files"]["SKILL.md"]
        raw = git.object(root["oid"], "blob")
        if _sha(raw) != root["sha256"]:
            raise CollectionInputError("Native manifest changed")
        name, problem = manifest_name(raw, pin["entry"])
        if problem or not name:
            raise CollectionInputError("Native manifest cannot be resolved")
        with tempfile.TemporaryDirectory(prefix="skilltrace-native-manifest-") as temp:
            md = Path(temp) / "SKILL.md"
            md.write_bytes(raw)
            if validate_skill_metadata(md):
                raise CollectionInputError("Native Skill metadata is invalid")
        alias = identifier(skill_alias_for_install_root(name))
        folded = _portable_path_key(alias)
        if folded in aliases:
            raise CollectionInputError("Native alias collision")
        aliases.add(folded)
        for expected in physical["files"].values():
            raw = git.object(expected["oid"], "blob")
            if raw.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                raise CollectionInputError("Native source contains a Git LFS pointer")
            if _sha(raw) != expected["sha256"] or len(raw) != expected["bytes"]:
                raise CollectionInputError("Native source evidence changed")
        packages[alias] = {"pin": pin, "files": physical["files"]}
    receipt = {"schema_version": "skilltrace-collection-native-handoff/v1",
               "status": "native_selection_prepared", "platform": platform,
               "observation_sha256": graph["observation_sha256"], "review_sha256": graph["review_sha256"],
               "packages": packages, "semantic_completeness": "unknown",
               "owner_binding": "claimed_locator_not_authenticated",
               "runtime_readiness": "not_established", "installation_authority": "native_installer_only"}
    if project is None:
        return receipt
    project = Path(project).resolve(strict=True)
    if not project.is_dir() or project == project.parent or project == Path.home().resolve():
        raise CollectionInputError("Select one explicit project, not a home or filesystem root")
    relative = (".agents", "skills") if platform == "codex" else (".claude", "skills")
    root = project
    for name in relative:
        root = root / name
        if root.is_symlink() or not root.is_dir():
            raise CollectionInputError("Native copy root is missing or redirected")
    results = {}
    for alias, package in packages.items():
        folder = root / alias
        if folder.is_symlink() or not folder.is_dir():
            results[alias] = "missing_or_redirected"
            continue
        expected = package["files"]
        # Only inspect the selected package, with bounded preflight on bytes
        # and entries. Existing secure snapshot scanner rejects racing changes.
        import os
        import stat
        actual_paths = set()
        invalid = False
        for parent, dirs, files in os.walk(folder, followlinks=False):
            for name in dirs:
                path = Path(parent) / name
                if not stat.S_ISDIR(path.lstat().st_mode):
                    invalid = True
                relative_dir = path.relative_to(folder).as_posix()
                if not any(item.startswith(relative_dir + "/") for item in expected):
                    invalid = True
            for name in files:
                path = Path(parent) / name
                key = path.relative_to(folder).as_posix()
                info = path.lstat()
                if (key not in expected or not stat.S_ISREG(info.st_mode) or
                        info.st_size != expected[key]["bytes"]):
                    invalid = True
                actual_paths.add(key)
            if invalid or len(actual_paths) > len(expected):
                break
        if invalid or actual_paths != set(expected):
            results[alias] = "file_inventory_mismatch"
            continue
        inventory = []
        inspect_source(folder, inventory=inventory)
        actual = {}
        for row in inventory:
            if row[0] == "directory":
                continue
            if row[0] != "file":
                invalid = True
                break
            actual[row[1]] = (row[3], bool(int(row[2], 8) & 0o111))
        desired = {p: (r["sha256"], r["mode"] == "100755") for p, r in expected.items()}
        results[alias] = "verified" if not invalid and actual == desired else "bytes_or_mode_mismatch"
    return {**receipt, "status": "native_copy_verified" if set(results.values()) == {"verified"}
            else "native_copy_mismatch", "verification": results}

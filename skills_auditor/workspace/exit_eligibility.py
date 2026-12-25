"""Read local Codex handoff evidence. No candidate staging, verification runs or plans."""
import os
from collections import Counter, defaultdict
import stat
from pathlib import Path

from ..cli import _IGNORE_SKILL_SCAN_SEGMENTS, parse_skill_name, skill_alias_for_install_root
from ..domains import collection
from ..lifecycle.common import LifecycleError, path_components, paths_overlap
from ..lifecycle.engine import Manager, _entry, installation_entry
from ..lifecycle.snapshots import verify_snapshot
from . import dependencies, migration_review, routing_guard
from .common import PREFIX, declaration, digest, fail, identifier, read_json
from .handoff import _resolve, managed_history
from .handoff_inspection import pending
from .sources import IGNORED, PLUGIN_MARKERS


def _native(path, scope, name=None):
    return {"native_path": str(path), "scope": scope, "name": name or path.name,
            "kind": "native", "owner": "unmanaged" if name else "unknown",
            "choices": ["leave-untouched"], "reasons": ["outside_management" if name else "ownership_unknown"]}


def _discover(node, workspace, targets):
    """Inspect physical metadata only. Ancestors and home can conflict, never join the selection."""
    project = Path(workspace["path"])
    for root in node._roots(workspace):
        scope = ("project" if root.parent.parent == project else
                 "home" if root.parent.parent == Path.home() else "ancestor")
        if root.parent.is_symlink() or root.is_symlink():
            entry = root.parent if root.parent.is_symlink() else root
            yield dict(_native(entry, scope), reasons=["redirected_discovery_root"])
            continue
        if _entry(root)["kind"] == "missing":
            continue
        folders = [root]
        while folders:
            folder = folders.pop()
            if folder in targets:
                continue
            try:
                if folder.is_symlink() or not folder.is_dir():
                    yield _native(folder, scope)
                    continue
                if any(os.path.lexists(folder / marker) for marker in PLUGIN_MARKERS):
                    yield dict(_native(folder, scope), kind="plugin", reasons=["plugin_boundary"])
                    continue
                md = folder / "SKILL.md"
                if _entry(md)["kind"] != "missing":
                    info = md.lstat()
                    if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
                        yield _native(folder, scope)
                        continue
                    name = skill_alias_for_install_root(parse_skill_name(md))
                    yield _native(folder, scope, name)
                for item in sorted(folder.iterdir(), reverse=True):
                    if item.name.startswith(".") or item.name in IGNORED | _IGNORE_SKILL_SCAN_SEGMENTS:
                        continue
                    if item.is_symlink() or item.is_dir():
                        folders.append(item)
            except (OSError, RuntimeError, LifecycleError):
                yield _native(folder, scope)


def _evidence(row, manager, current, previous, declared, sources, excluded):
    """Verify the installed package and activation lineage independently of mutable source HEAD."""
    name = row["name"]
    target = Path(row["native_path"])
    repo = manager.repository
    authority = current["authorization"]
    row.update(installation_id=current["installation_id"], skill_id=current["skill_id"],
               version_id=current["version_id"], generation=current["generation"],
               authorization_state=authority["state"], state=current["state"], receipt_id=current["receipt_id"])
    local = repo.get("workspace_skill_uuid", digest([row["workspace"], name]))
    projection = repo.get("authorization", authority["grant_id"])
    if (current["target"] != str(target) or current["name"] != name or current.get("native_snapshot")
            or not local or local["data"]["skill_id"] != current["skill_id"]
            or declared.get("skill_ids", {}).get(name, current["skill_id"]) != current["skill_id"]
            or (previous and (previous["installation_id"] != current["installation_id"]
                              or previous["state"] != "enrolled"))):
        row["reasons"].append("ownership_mismatch")
        return
    if (current["state"] != "active" or authority["state"] != "valid"
            or not projection or projection["data"] != authority):
        row["reasons"].append("inactive_or_unauthorized")
        return
    version = manager._version(current["version_id"])
    migration = managed_history(manager, current, target, previous, leaving=True)
    row["kind"] = "migrated" if migration else "standalone"
    pointer = _entry(target)
    expected = installation_entry(version, current)
    if (pointer.get("link") != expected or (previous and previous.get("managed_pointer")
            and previous["installation_id"] == current["installation_id"]
            and current["generation"] == 1 and previous["managed_pointer"] != pointer)):
        row["reasons"].append("pointer_changed")
        return
    snapshot = verify_snapshot(version["snapshot"])
    tree = Path(snapshot["path"])
    entry = version.get("entrypoint", ".")
    if (tree != manager.store_root / snapshot["snapshot_tree_sha256"] / "tree"
            or version["skill_id"] != current["skill_id"] or version["version_id"] != current["version_id"]
            or version["provenance"]["operation"] not in {"install", "update", "migrate"}
            or target.resolve(strict=True) != Path(expected)):
        row["reasons"].append("package_mismatch")
        return
    row.update(owner="managed", resolved_entry=expected, artifact_sha256=snapshot["snapshot_tree_sha256"])
    matches = [(key, source) for key, source in sources.items() if name in source.get("entries", {})]
    if (len(matches) != 1 or matches[0][1]["entries"][name] != entry
            or matches[0][1]["kind"] != "local" or matches[0][1].get("environment")
            or paths_overlap(matches[0][1]["root"], excluded[0])):
        row["reasons"].append("source_unverified")
    else:
        row["source"] = matches[0][0]
    if list(tree.rglob("SKILL.md")) != [tree / entry / "SKILL.md"]:
        row["reasons"].append("multi_entry_package")
    if os.path.lexists(tree / entry / dependencies.MANIFEST):
        row["reasons"].append("dependency_review")
    if row["reasons"]:
        return
    if migration:
        review = migration_review.compare(manager, migration, version, target, excluded)
        original = review["original"]
        row.update(original={"entry": original["entry"], "status": original["status"],
                             "version_id": original["retained"]["version_id"],
                             "expected_source_sha256": original["expected_source_sha256"],
                             "artifact_sha256": original["retained"]["snapshot_tree_sha256"]},
                   integration_receipt_id=review["integration_receipt_id"],
                   migration_receipt_id=review["migration_receipt_id"])
        if original["status"] != "verified":
            row["reasons"].append("original_" + original["status"])
            return
    else:
        migration_review._retained(version, manager.store_root)
    destination = excluded[0] / ("native-" + current["installation_id"])
    if _entry(destination)["kind"] == "missing":
        row["choices"].append("keep-current")
    else:
        row["reasons"].append("destination_occupied")
    if migration:
        row["choices"].append("restore-original")
    if _entry(target) != pointer:
        row.update(owner="unknown", choices=[])
        row["reasons"].append("pointer_changed")


def _conflicts(node, workspace, rows, constraints):
    targets = {Path(r["native_path"]) for r in rows}
    native = []
    for item in _discover(node, workspace, targets):
        matches = [r for r in rows if r["name"].casefold() == item["name"].casefold()]
        if "redirected_discovery_root" in item["reasons"]:
            constraints.add("redirected_discovery_root")
            for row in rows:
                row["reasons"].append("redirected_discovery_root")
                row["choices"] = []
        if item["scope"] != "project" and not matches:
            continue
        native.append(item)
        constraints.add("preserve_unmanaged" if item["owner"] == "unmanaged" else "ownership_unknown")
        for row in matches:
            row["reasons"].append("same_name")
            row["choices"] = []
    # Compare native names and lexical link destinations without traversing foreign links.
    paths = {}
    for row in rows + native:
        path = Path(row["native_path"])
        link = _entry(path).get("link")
        keys = {path_components(path)}
        if link:
            keys.add(path_components(path.parent / link))
        for key in keys:
            other = paths.setdefault(key, row)
            if other is not row:
                constraints.add("same_path")
                for affected in (row, other):
                    if "workspace" in affected:
                        affected["reasons"].append("same_path")
                        affected["choices"] = []
    return native


def _shared_artifacts(manager, mapping, installations):
    # Immutable packages can be shared even when portable Skill IDs differ.
    refs = defaultdict(list)
    for link in mapping:
        item = link["data"]
        current = installations.get(item["installation_id"])
        if current and current["state"] == "active":
            version = manager.repository.get("version", current["version_id"])
            if not version:
                continue
            refs[version["data"]["snapshot"]["snapshot_tree_sha256"]].append({
                "workspace": item["workspace"], "native_path": current["target"],
                "installation_id": current["installation_id"]})
    return refs


def _dependencies(manager, project, rows):
    """Mark both ends of declared edges. Never inspect unbound user project files."""
    if not any("dependency_review" in r["reasons"] for r in rows):
        return []
    selected, owners = {}, {}
    for row in rows:
        if row["owner"] == "managed":
            version = manager._version(row["version_id"])
            snapshot = version["snapshot"]
            selected[row["name"]] = collection.SelectedEntry(
                row["skill_id"], Path(snapshot["path"]), version.get("entrypoint", "."), snapshot["source_tree_sha256"])
            owners[row["skill_id"]] = row
    edges = []
    for check in collection.inspect_declared_dependencies(selected, project, {}):
        if check["kind"] != "skill":
            continue
        target = owners.get(check["target"])
        edges.append({"from": check["skill"], "to": target["name"] if target else None,
                      "skill_id": check["target"], "required": check["required"]})
        if target:
            target["reasons"].append("dependency_review")
            target["choices"] = []
    return edges


def _review(service, node, manager, name, state, config, workspace):
    project = Path(workspace["path"])
    root = project / ".agents" / "skills"
    if (workspace["platforms"] != ["codex"] or workspace["roots"] != {"codex": str(root)}
            or str(project) != config["path"] or project.resolve(strict=True) != project
            or root.resolve(strict=True) != root or paths_overlap(project, node.root)
            or paths_overlap(project, service.registry.root)):
        fail("workspace_eligibility", "Select a registered local Codex project with independent state and native paths.")
    declared = declaration(read_json(config["declaration"]))
    sources = {k: state["sources"].get(k, {}) for k in declared["baseline"]}
    repo = manager.repository
    mapping = repo.list("workspace_installation")
    records = [r for r in mapping if r["data"]["workspace"] == name]
    installations = {r["installation_id"]: r for r in manager.list_installations()}
    member = repo.get("workspace_membership", name)
    view = repo.get("workspace_view", name)
    inflight = pending(node, manager, name)
    constraints, stops = set(), set()
    if len(records) > 1:
        constraints.add("mixed_writer_unsupported")
    if inflight:
        stops.add("handoff_incomplete")
    if any(paths_overlap(project, other["path"]) for key, other in node._workspaces().items() if key != name):
        stops.add("overlapping_workspace")
    guard = routing_guard.status(node, name)
    if (guard["active_readers"] or guard["pending_plan_id"]
            or os.path.lexists(service.registry.root / "routing" / (name + ".json"))):
        stops.add("routing_in_use")
    if (declared.get("overrides") or declared.get("sources") or declared.get("cursor_shared_discovery")
            or declared.get("platforms", ["codex"]) != ["codex"] or not all(sources.values())):
        stops.add("selection_unverified")
    selected = {n for source in sources.values() for n in source.get("entries", {})}
    if selected != {r["data"]["name"] for r in records}:
        stops.add("selection_unverified")
    if declared.get("dependency_files"):
        stops.add("dependency_review")
    active = {i["installation_id"]: {k: i[k] for k in ("version_id", "generation", "target")}
              for r in records for i in [installations.get(r["data"]["installation_id"])] if i and i["state"] == "active"}
    if records and (not view or view["data"]["installations"] != active):
        stops.add("active_set_changed")
    if any(i["state"] == "active" and i["installation_id"] not in active and paths_overlap(i["target"], project)
           for i in installations.values()):
        stops.add("overlapping_installation")

    counts = Counter(r["data"]["installation_id"] for r in mapping)
    artifacts = _shared_artifacts(manager, mapping, installations)
    rows = []
    for record in sorted(records, key=lambda r: r["data"]["name"]):
        slot = record["data"]
        alias = identifier(slot["name"])
        row = {"workspace": name, "name": alias, "scope": "project", "native_path": str(root / alias),
               "owner": "unknown", "kind": "unverified", "choices": [], "reasons": [], "shared_with": []}
        rows.append(row)
        if (set(slot) != {"workspace", "platform", "name", "installation_id"} or slot["platform"] != "codex"
                or record["id"] != node._record_key(name, "codex", alias)
                or counts[slot["installation_id"]] != 1):
            row["reasons"].append("ownership_mismatch")
            continue
        try:
            current = installations[slot["installation_id"]]
            _evidence(row, manager, current, member and member["data"], declared, sources,
                      (project / ".agents", node.root, service.registry.root))
        except (LifecycleError, OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
            row["choices"] = []
            row["reasons"].append(getattr(error, "code", "evidence_unavailable"))
        for key, evidence in (("current", row), ("original", row.get("original", {}))):
            for ref in artifacts.get(evidence.get("artifact_sha256"), ()):
                if ref["installation_id"] != row["installation_id"]:
                    row["shared_with"].append(dict(ref, package=key))
                    constraints.add("shared_artifact")

    edges = _dependencies(manager, project, rows)
    native = _conflicts(node, workspace, rows, constraints)
    for row in rows:
        constraints.update(row["reasons"])
        if stops:
            row["reasons"].extend(sorted(stops))
            row["choices"] = []
        row["reasons"] = sorted(set(row["reasons"]))
    return {"schema_version": PREFIX + "exit-eligibility/v1", "workspace": name, "project": str(project),
            "read_only": True, "executable": False, "entries": rows + native,
            "status": "incomplete" if inflight else "review", **({"valid": False} if inflight else {}),
            "combination": {"supported": False, "constraints": sorted(constraints | stops), "dependencies": edges,
                            "pending_transactions": [item["transaction_id"] for item in inflight]},
            "next_step": ("Inspect the original handoff with workspace recover FILE." if inflight else
                          "Review each entry. No combined exit is available. Preserve unmanaged and unknown files.")}


def inspect(service, name):
    node, state, config, env = _resolve(service, name)
    node._binding({"environment": config["environment"], "generation": env["generation"]})
    workspace = node._workspace(name)
    manager = Manager(node.root / "managed", create=False)
    try:
        # A coordinator lock can initialize files. Detect concurrent metadata
        # changes without joining a writer or returning a stale approval basis.
        before = _entry(manager.repository.path)
        report = _review(service, node, manager, name, state, config, workspace)
        if (before != _entry(manager.repository.path) or service.registry.read() != state
                or node._workspace(name) != workspace):
            fail("workspace_stale", "Workspace evidence changed during inspection. Retry the read-only review.")
        return report
    finally:
        manager.repository.close()

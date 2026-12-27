"""Owner-local read-only inventory for explicitly selected registered projects.

A recorded version is not an assertion about current bytes or a model's use.
Unmanaged entries never acquire an identity from similarity or a name.
"""
import asyncio
import hashlib
import os
from pathlib import Path
import stat

from ..features import CROSS_ENVIRONMENT_INVENTORY
from ..lifecycle.common import LifecycleError
from ..lifecycle.engine import Manager, installation_entry
from .common import PREFIX, digest, fail, fields, identifier, relative, require_capability, utc_now
from .directory import skill_uuid
from .providers import provider

MAX_PROJECTS = 64
MAX_DIRS = 4096
MAX_ENTRIES = 4096
MAX_TOTAL_ENTRIES = 16384


def ignore_paths(project, rules):
    if not isinstance(rules, list) or len(rules) > 256:
        fail("inventory_scope", "Expected up to 256 project-relative ignore paths.")
    return [project / relative(value) for value in rules]


def ignored(path, rules):
    return any(path.is_relative_to(rule) for rule in rules)


def records(node, name, workspace, manager, rules):
    out = []
    for record in node._records(manager, name):
        inst = manager.get_installation(record["installation_id"])
        if inst["state"] != "active":
            continue
        root = Path(workspace["roots"][record["platform"]])
        target = Path(inst["target"])
        if not target.is_relative_to(root) or ignored(target, rules) or ignored(target / "SKILL.md", rules):
            continue
        version = manager.repository.get("version", inst["version_id"])
        identity = manager.repository.get("workspace_skill_uuid", digest([name, record["name"]]))
        identity_id = identity["data"]["skill_id"] if identity else None
        declared = version["data"] if version else {}
        # Historical workspaces may have an installation-owned Skill UUID from
        # before the portable workspace UUID was introduced. The two are not
        # required to be equal (Node.plan deliberately preserves before.skill_id).
        # Join only via the exact current workspace/platform/alias record and
        # its explicit portable binding, with completed installation evidence.
        receipt_valid = bool(version and declared.get("skill_id") == inst["skill_id"]
                             and all(c["valid"] for c in manager._evidence_checks(inst)))
        slot = manager.repository.get("workspace_installation", node._record_key(name, record["platform"], record["name"]))
        portable = None
        if receipt_valid and slot and slot["data"] == record and inst["name"] == record["name"]:
            try:
                portable = skill_uuid(identity_id)
            except LifecycleError:
                pass
        source = Path(installation_entry(declared, inst)) if receipt_valid else None
        if source and ignored(source, rules):
            continue
        pointer = "unknown"
        try:
            if target.is_symlink():
                if source is not None:
                    pointer = "recorded_target" if os.readlink(target) == str(source) else "diverged"
            elif not target.exists():
                pointer = "missing"
            elif source is not None:
                pointer = "diverged"
        except OSError:
            pass
        # Keep the registered identity separate from actual native discovery
        # and the version of on-disk bytes (neither is proved by this receipt).
        out.append({"host": record["platform"], "name": record["name"],
                    "entry": str(target / "SKILL.md"), "source_file": str(source / "SKILL.md") if source else None,
                    "skill_id": portable,
                    "identity_basis": ("completed_receipt" if portable == inst["skill_id"] else
                                       "workspace_uuid_mapping_with_completed_receipt") if portable else
                                       "receipt_without_portable_mapping" if receipt_valid else "unconfirmed",
                    "recorded_installation_skill_id": inst["skill_id"] if receipt_valid else None,
                    "recorded_version_id": inst["version_id"] if receipt_valid else None,
                    "source_tree_sha256": declared["snapshot"]["source_tree_sha256"] if receipt_valid else None,
                    "installation_id": inst["installation_id"], "pointer": pointer,
                    "native": "unknown"})
    return sorted(out, key=lambda row: (row["host"], row["entry"]))


def unmanaged(root, host, rules, managed):
    """Do not follow arbitrary links, including a link to another project."""
    from ..cli import _IGNORE_SKILL_SCAN_SEGMENTS, _extract_frontmatter, _parse_frontmatter_scalars
    from ..resource_scope import directory
    from ..resource_scope import read_file

    stack = [root]
    visits = 0
    rows = []
    while stack:
        folder = stack.pop()
        if ignored(folder, rules) or folder.is_symlink() or not folder.is_dir():
            continue
        visits += 1
        if visits > MAX_DIRS or len(rows) >= MAX_ENTRIES:
            fail("inventory_capacity", "Inventory directory/entry limit reached; select a smaller scope.")
        with directory(folder) as fd:
            names = sorted(os.listdir(fd))
            if len(names) > MAX_ENTRIES:
                fail("inventory_capacity", "Too many directory entries; select a smaller scope.")
            for name in names:
                path = folder / name
                if ignored(path, rules) or name.startswith(".") or name in _IGNORE_SKILL_SCAN_SEGMENTS:
                    continue
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    stack.append(path)
                elif stat.S_ISLNK(info.st_mode) and name != "SKILL.md":
                    # A pointer may refer to a Skill, but has not been inspected.
                    if str(path / "SKILL.md") not in managed and not ignored(path / "SKILL.md", rules):
                        rows.append({"host": host, "name": path.name, "entry": str(path / "SKILL.md"),
                                     "source_file": None, "skill_id": None, "identity_basis": "unconfirmed",
                                     "pointer": "unresolved_symlink", "native": "unknown"})
                elif name == "SKILL.md" and stat.S_ISREG(info.st_mode) and str(path) not in managed:
                    raw = read_file(folder, "SKILL.md")
                    lines, error = _extract_frontmatter(raw.decode("utf-8", errors="replace"))
                    fields, _ = _parse_frontmatter_scalars(lines, path) if error is None else ({}, [])
                    observed = {"name": (fields.get("name", "").strip() or folder.name)[:240], "sha256": hashlib.sha256(raw).hexdigest()}
                    rows.append({"host": host, "name": observed["name"], "entry": str(path),
                                 "source_file": str(path), "skill_id": None, "identity_basis": "unconfirmed",
                                 "entry_sha256": observed["sha256"], "pointer": "regular_file",
                                 "native": "unknown"})
                if len(rows) > MAX_ENTRIES:
                    fail("inventory_capacity", "Inventory entry limit reached; select a smaller scope.")
    return rows


def collect(node, request):
    require_capability(CROSS_ENVIRONMENT_INVENTORY)
    node._binding(request)
    name = identifier(request["workspace"])
    workspace = node._workspace(name)
    project = Path(workspace["path"])
    if request["path"] != str(project):
        fail("inventory_scope", "Controller and target project bindings differ.")
    rules = ignore_paths(project, request["ignore"])
    if type(request.get("native", False)) is not bool:
        fail("inventory_scope", "Native observation needs an explicit boolean.")
    manager = Manager(node.root / "managed", create=False)
    try:
        before = records(node, name, workspace, manager, rules)
        if len(before) > MAX_ENTRIES:
            fail("inventory_capacity", "Too many managed installations in the selected workspace.")
        rows = [dict(row) for row in before]
        for host, root in sorted(workspace["roots"].items()):
            managed = {r["entry"] for r in before if r["host"] == host}
            rows.extend(unmanaged(Path(root), host, rules, managed))
        if len(rows) > MAX_ENTRIES:
            fail("inventory_capacity", "Too many entries in the selected workspace.")
        native_status = "not_requested"
        if request.get("native") and rules:
            # A native host cannot be forced to apply our filesystem ignores.
            # Do not ask it to scan potentially excluded material.
            native_status = "scope_not_supported"
        elif request.get("native") and "codex" in workspace["roots"]:
            from .directory import _codex_entries
            native_status = "unknown"
            try:
                entries = asyncio.run(_codex_entries(str(project)))
                listed = {}
                for row in entries:
                    path = Path(row["path"])
                    if not path.is_absolute() or path.name != "SKILL.md" or type(row["enabled"]) is not bool:
                        raise ValueError("Invalid native entry")
                    if str(path) in listed and listed[str(path)] != row["enabled"]:
                        raise ValueError("Ambiguous native entry")
                    listed[str(path)] = row["enabled"]
                native_status = "observed"
                for row in rows:
                    if row["host"] == "codex":
                        if row["entry"] in listed:
                            row["native"] = "enabled" if listed[row["entry"]] else "disabled"
                        elif (row.get("recorded_version_id") is not None and row["pointer"] == "recorded_target"
                              and row["source_file"] in listed):
                            # Codex can list the resolved immutable source rather
                            # than its logical project entry. This proves the
                            # source is listed, not which alias the host selected.
                            row["native"] = ("enabled_recorded_source_path" if listed[row["source_file"]]
                                             else "disabled_recorded_source_path")
                        else:
                            row["native"] = "not_listed_exact_path"
            except (LifecycleError, OSError, ValueError, KeyError, TypeError):
                pass
        if records(node, name, workspace, manager, rules) != before or node._workspace(name) != workspace:
            fail("inventory_changed", "Managed records changed during inventory; retry explicitly.")
    finally:
        manager.repository.close()
    return {"environment": request["environment"], "workspace": name, "observed_at": utc_now(),
            "native_status": native_status, "entries": rows}


def inventory(service, scope, *, native=False, counts=False):
    require_capability(CROSS_ENVIRONMENT_INVENTORY)
    fields(scope, {"projects"})
    selected = scope["projects"]
    if not isinstance(selected, dict) or not selected or len(selected) > MAX_PROJECTS:
        fail("inventory_scope", "Explicitly select up to 64 registered projects.")
    state = service.registry.read()
    for name, options in selected.items():
        identifier(name)
        if name not in state["workspaces"]:
            fail("inventory_scope", "Selected project is not registered.")
        fields(options, set(), {"ignore"})
        ignore_paths(Path("/"), options.get("ignore", []))
    views = {}
    identities = {}
    total_entries = 0
    for name, options in sorted(selected.items()):
        binding = state["workspaces"][name]
        env = binding["environment"]
        try:
            observation = provider(env, state["environments"][env]).call("inventory", workspace=name,
                path=binding["path"], ignore=options.get("ignore", []), native=native)
            if (observation["environment"] != env or observation["workspace"] != name
                    or not isinstance(observation.get("entries"), list) or len(observation["entries"]) > MAX_ENTRIES
                    or any(not isinstance(row, dict) or not {"skill_id", "host", "entry", "pointer"} <= set(row)
                           or (row["skill_id"] is not None and not {"recorded_version_id", "source_tree_sha256"} <= set(row))
                           for row in observation["entries"])):
                fail("inventory_scope", "Invalid response binding.")
            for row in observation["entries"]:
                if row["skill_id"] is not None:
                    skill_uuid(row["skill_id"])
            view = {**observation, "status": "observed"}
        except (LifecycleError, OSError, ValueError, KeyError, TypeError) as error:
            view = {"status": "unknown", "environment": env, "workspace": name,
                    "observed_at": None, "entries": [], "error": getattr(error, "code", "inventory_unavailable")}
        views[name] = view
        total_entries += len(view["entries"])
        if total_entries > MAX_TOTAL_ENTRIES:
            fail("inventory_capacity", "Aggregate inventory exceeds its bound; select fewer projects.")
        for row in view["entries"]:
            key = row["skill_id"]
            if key is None:
                continue
            identities.setdefault(key, []).append({"environment": env, "workspace": name,
                "host": row["host"], "entry": row["entry"], "recorded_version_id": row["recorded_version_id"],
                "source_tree_sha256": row["source_tree_sha256"], "pointer": row["pointer"],
                "recorded_installation_skill_id": row.get("recorded_installation_skill_id"),
                "identity_basis": row.get("identity_basis", "unknown"),
                "native": row.get("native", "unknown")})
    if service.registry.read() != state:
        fail("inventory_changed", "Controller selection changed during inventory; retry explicitly.")
    unknown = sum(view["status"] != "observed" for view in views.values())
    missing_native = sum(view.get("native_status") != "observed" for view in views.values()) if native else 0
    result = {"schema_version": PREFIX + "inventory/v1", "status": "partial" if unknown or missing_native else "observed",
              "summary": {"projects": len(views), "unknown_projects": unknown,
                          "native_unobserved_projects": missing_native, "confirmed_identities": len(identities),
                          "entries": sum(len(view["entries"]) for view in views.values()),
                          "unconfirmed_entries": sum(row["skill_id"] is None for view in views.values() for row in view["entries"])}}
    if not counts:
        result.update(projects=views, skills=identities)
    return result

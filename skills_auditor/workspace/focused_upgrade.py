"""Bounded upgrade planning over reviewed, existing managed selections.

Preserved records describe current bytes (not the stale declaration's candidate)
and are checked as optimistic fences at application, recovery and verification.
"""
from pathlib import Path

from ..cli import _IGNORE_SKILL_SCAN_SEGMENTS, parse_skill_name, skill_alias_for_install_root
from ..domains import collection, delivery, evolution
from ..lifecycle.engine import Manager, installation_entry
from .common import PREFIX, atomic_json, digest, fail, identifier, read_json, seal, utc_now
from .sources import IGNORED


def focus_names(names):
    if not isinstance(names, (list, tuple)) or not 1 <= len(names) <= 512:
        fail("workspace_upgrade_scope", "Choose one or more bounded aliases for a focused upgrade.")
    result = sorted(identifier(name) for name in names)
    if len(set(result)) != len(result):
        fail("workspace_upgrade_scope", "Focused aliases must be distinct.")
    return result


def portable_id(manager, workspace, record, before):
    slot = manager.repository.get("workspace_skill_uuid", digest([workspace, record["name"]]))
    return slot["data"]["skill_id"] if slot else before["skill_id"]


def preserve(manager, workspace, records, focus, selected, packets, findings, expectations):
    actions, entries = [], {}
    for record in records:
        if record["name"] in focus:
            continue
        before = manager.get_installation(record["installation_id"])
        version = manager._version(before["version_id"])
        name = record["name"]
        choice = selected.get(name)
        alignment = "not-declared"
        if choice is not None:
            alignment = ("aligned" if evolution.compare_selection(
                version, packets[choice["source"]]["inspection"], choice["entry"]).unchanged else "differs")
        pid = portable_id(manager, workspace, record, before)
        action = {"action": "preserve", "name": name, "platform": record["platform"],
                  "target": before["target"], "installation_id": before["installation_id"], "skill_id": pid,
                  "version_id": before["version_id"], "entry": version.get("entrypoint", "."),
                  "state": before["state"], "declaration_alignment": alignment}
        expectations.append(before)
        actions.append(action)
        if before["state"] != "active":
            continue
        if not delivery.verify(manager, before["installation_id"])["valid"]:
            findings.append({"code": "workspace_active_invalid", "name": name, "platform": record["platform"]})
        entry = collection.SelectedEntry(pid, Path(version["snapshot"]["path"]), action["entry"],
                                         version["snapshot"]["source_tree_sha256"])
        if name in entries and entries[name] != entry:
            findings.append({"code": "workspace_upgrade_scope", "name": name, "reason": "ambiguous_preserved_platform_versions"})
        entries[name] = entry
    return actions, entries


def check_scope(node, plan, manager):
    if "focus_skills" not in plan:
        return
    if sorted(r["installation_id"] for r in node._records(manager, plan["workspace"])) != plan["focused_installation_ids"]:
        fail("workspace_upgrade_scope_stale", "Managed installation identities changed after focused review.")
    for row in plan["actions"]:
        if row["action"] != "preserve":
            continue
        expected = next(v for v in plan["expectations"] if v["installation_id"] == row["installation_id"])
        if (manager.get_installation(row["installation_id"]) != expected
                or row["state"] == "active" and not delivery.verify(manager, row["installation_id"])["valid"]):
            fail("workspace_upgrade_scope_stale", "An installation outside the focused scope changed since review.", name=row["name"])


def future_shadows(manager, actions, children):
    """Check the prospective complete native graph before publishing any pointer.

    One owned pack may expose the same exact nested entry as its flat alias;
    updating only one of those routes creates independent visible copies.
    """
    by_id = {c["plan"]["installation_id"]: c["plan"] for c in children}
    selected, projections = {}, []
    for row in actions:
        if row.get("state", "active") != "active" or row["action"] == "disable":
            continue
        core = by_id.get(row["installation_id"])
        value = core["after"] if core else manager.get_installation(row["installation_id"])
        version = core["version"] if core else manager._version(value["version_id"])
        staged = Path(core["source"] if core and core["source"] else version["snapshot"]["path"])
        candidate = staged / version.get("entrypoint", ".")
        target = Path(installation_entry(version, value))
        selected.setdefault(row["name"], set()).add(target)
        projections.append((row["name"], staged, candidate, target))
    findings = []
    for name, staged, candidate, target in projections:
        # Match native discovery's non-hidden, cycle-safe directory traversal.
        def scan(folder, ancestors):
            canonical = folder.resolve(strict=True)
            if canonical in ancestors or not folder.is_dir():
                return
            if (folder / "SKILL.md").is_file():
                yield folder, canonical
            for child in folder.iterdir():
                if child.name not in IGNORED | _IGNORE_SKILL_SCAN_SEGMENTS and not child.name.startswith(".") and (child.is_dir() or child.is_symlink()):
                    yield from scan(child, ancestors | {canonical})
        for folder, canonical in scan(candidate, set()):
            if folder == candidate:
                continue
            child = skill_alias_for_install_root(parse_skill_name(folder / "SKILL.md"))
            if child not in selected:
                continue
            # A relative link can expose a sibling inside the reviewed package.
            prospective = target
            for _ in Path(candidate.resolve().relative_to(staged.resolve())).parts:
                prospective = prospective.parent
            prospective = prospective / canonical.relative_to(staged.resolve())
            if prospective not in selected[child]:
                findings.append({"code": "workspace_upgrade_nested_scope", "name": name, "nested": child,
                                 "reason": "select_parent_and_flat_alias_together"})
    return findings


def rollback(node, old, workspace, enrollment):
    if old.get("enrollment_id") != enrollment:
        fail("workspace_stale", "Cannot roll back a previous enrollment.")
    focus = old["focus_skills"]
    journal = read_json(node.root / "transactions" / (old["plan_id"] + ".json"))
    if journal["status"] != "completed":
        fail("workspace_recovery_required", "Focused rollback requires a completed transaction.")
    manager = Manager(node.root / "managed", create=False)
    try:
        records = node._records(manager, old["workspace"])
        if sorted(r["installation_id"] for r in records) != old["focused_installation_ids"]:
            fail("workspace_upgrade_scope_stale", "Managed installation identities changed after focused upgrade.")
        findings, expectations, children = [], [], []
        actions, entries = preserve(manager, old["workspace"], records, focus, {}, {}, findings, expectations)
        by_id = {r["installation_id"]: r for r in records}
        original_children = {c["plan"]["installation_id"]: (index, c["plan"]) for index, c in enumerate(old["children"])}
        for action in old["actions"]:
            if action["action"] == "preserve":
                continue
            iid = action["installation_id"]
            current = manager.get_installation(iid)
            if not delivery.verify(manager, iid)["valid"]:
                fail("workspace_active_invalid", "Current installation is not valid for rollback.")
            expectations.append(current)
            mapping = by_id[iid]
            row = {k: action[k] for k in ("name", "platform", "target", "skill_id", "installation_id")}
            if iid in original_children:
                index, original = original_children[iid]
                if (current["version_id"] != original["after"]["version_id"]
                        or current["last_transaction_id"] != journal["results"][index]["transaction_id"]
                        or current["state"] != "active"):
                    fail("workspace_stale", "A selected version changed since the upgrade; review a new rollback.", name=row["name"])
                inverse = delivery.plan(manager, "rollback", installation_id=iid, version_id=original["before"]["version_id"])
                children.append({"plan": inverse, **{k: mapping[k] for k in ("workspace", "name", "platform")}})
                row["action"] = "rollback"
                version = inverse["version"]
            else:
                prior = next(v for v in old["expectations"] if v["installation_id"] == iid)
                if current != prior:
                    fail("workspace_stale", "A selected no-op changed since the upgrade.", name=row["name"])
                version = manager._version(current["version_id"])
                row["action"] = "noop"
            row["entry"] = version.get("entrypoint", ".")
            entry = collection.SelectedEntry(row["skill_id"], Path(version["snapshot"]["path"]), row["entry"],
                                             version["snapshot"]["source_tree_sha256"])
            if row["name"] in entries and entries[row["name"]] != entry:
                findings.append({"code": "workspace_upgrade_scope", "name": row["name"], "reason": "ambiguous_rollback_platform_versions"})
            entries[row["name"]] = entry
            actions.append(row)
        desired = [a for a in actions if a.get("state", "active") == "active"]
        checks = collection.inspect_declared_dependencies(entries, Path(workspace["path"]), old["declaration"].get("dependency_files", {}))
        findings.extend({"code": "workspace_dependency", **row} for row in collection.required_blockers(checks))
        findings.extend(node._conflicts(workspace, desired))
        findings.extend(future_shadows(manager, actions, children))
        result = seal({"schema_version": PREFIX + "node-plan/v1", "binding": read_json(node.binding_path),
                       **({"enrollment_id": enrollment} if enrollment else {}),
                       "workspace": old["workspace"], "workspace_binding": workspace, "declaration": old["declaration"],
                       "focus_skills": focus, "focused_installation_ids": old["focused_installation_ids"],
                       "created_at": utc_now(), "children": children, "actions": actions, "desired": desired,
                       "expectations": expectations, "findings": findings, "dependencies": checks,
                       **({"discovery": node._discovery(workspace)} if "grok" in workspace["platforms"] else {}),
                       "status": "blocked" if findings else "planned",
                       "summary": {"changes": len(children), "unchanged": len(actions) - len(children),
                                   "preserved": sum(a["action"] == "preserve" for a in actions)}}, "plan_id")
        atomic_json(node.root / "plans" / (result["plan_id"] + ".json"), result)
        return result
    finally:
        manager.repository.close()

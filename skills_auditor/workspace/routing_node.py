"""Target-side validated routing plans, using retained lifecycle snapshots."""
from pathlib import Path

from ..lifecycle.engine import Manager
from .common import PREFIX, atomic_json, fail, fields, identifier, read_json, seal, utc_now
from ..domains import collection


def _pair(node, request):
    old = node._check_plan(request, require_approval=False)
    if old["workspace"] != request["workspace"]:
        fail("routing_scope", "The approved update belongs to another workspace.")
    journal = read_json(node.root / "transactions" / (old["plan_id"] + ".json"))
    if journal["status"] != "completed":
        fail("routing_history", "The original update must be completed.")
    actions = {a["installation_id"]: a for a in old["actions"]}
    children = {c["plan"]["installation_id"]: c["plan"] for c in old["children"]}
    before = {i["installation_id"]: i for i in old["expectations"]}
    if (not children or set(actions) != set(before) or set(children) - set(before)
            or any(a["action"] not in {"update", "noop"} for a in actions.values())):
        fail("routing_scope", "Only a completed version-only update of existing active installations can define routing.")
    bindings = {}
    for iid, action in actions.items():
        default = before[iid]
        routed = children[iid]["after"] if iid in children else default
        if (default["state"] != "active" or default["authorization"]["state"] != "valid"
                or routed["state"] != "active" or (iid in children and children[iid]["before"] != default)
                or any(default[k] != routed[k] for k in ("installation_id", "skill_id", "target"))
                or default.get("native_snapshot", False) != routed.get("native_snapshot", False)):
            fail("routing_scope", "Both configurations must use the same authorized installations and native layout.")
        bindings[iid] = {"installation_id": iid, "skill_id": default["skill_id"],
                         "portable_skill_id": action["skill_id"], "target": default["target"],
                         "name": action["name"], "platform": action["platform"],
                         "native_snapshot": default.get("native_snapshot", False),
                         "off": default["version_id"], "on": routed["version_id"]}
    if not any(b["off"] != b["on"] for b in bindings.values()):
        fail("routing_scope", "The update must contain at least one distinct retained version.")
    return old, bindings


def _configurations(node, request):
    """Each route points to a target-local saved, completed update, never arbitrary bytes."""
    old, pair = _pair(node, request)
    if "profile_plans" not in request:
        return old, pair, ("on", "off")
    plans = request["profile_plans"]
    if not isinstance(plans, list) or not 1 <= len(plans) <= 32:
        fail("routing_profile_scope", "Expected a bounded set of reviewed profile updates.")
    def shape(rows):
        return {iid: {k: v for k, v in b.items() if k not in ("off", "on")}
                for iid, b in rows.items()}
    baseline = shape(pair)
    bindings = {iid: {**b, "off": pair[iid]["off"]} for iid, b in baseline.items()}
    modes = ["off"]
    for record in plans:
        fields(record, {"route", "plan"})
        route = identifier(record["route"])
        if route in modes:
            fail("routing_profile_scope", "Duplicate or reserved route identity.")
        orig, candidate = _pair(node, {**request, "plan": record["plan"]})
        if (shape(candidate) != baseline or orig["binding"] != old["binding"]
                or orig["declaration"] != old["declaration"]):
            fail("routing_profile_scope", "All profiles must use the same authorized installations and layout.")
        if len(modes) == 1 and record["plan"] != request["plan"]:
            fail("routing_profile_scope", "The first profile update defines the original baseline.")
        if not any(all(candidate[iid]["off"] == b[m] for iid, b in bindings.items()) for m in modes):
            fail("routing_profile_scope", "Profile update must begin at a retained reviewed configuration.")
        for iid, b in bindings.items():
            b[route] = candidate[iid]["on"]
        modes.append(route)
    return old, bindings, tuple(modes)

def _observe(node, request, bindings, manager, modes=("on", "off")):
    workspace = request["workspace"]
    records = node._records(manager, workspace)
    active = {}
    for r in records:
        value = manager.get_installation(r["installation_id"])
        if value["state"] == "active":
            active[r["installation_id"]] = (r, value)
    def matches(mode):
        return set(active) == set(bindings) and all(
            (r["name"], r["platform"], v["skill_id"], v["target"], v.get("native_snapshot", False), v["version_id"]) ==
            (b["name"], b["platform"], b["skill_id"], b["target"], b["native_snapshot"], b[mode])
            for iid, b in bindings.items() for r, v in [active[iid]])
    observation = node.verify({**request, "workspace": workspace})
    mode = next((m for m in modes if matches(m)), "unknown") if observation["valid"] else "unknown"
    return mode, active


def status(node, request):
    old, bindings, modes = _configurations(node, request)
    manager = Manager(node.root / "managed", create=False)
    try:
        mode, _ = _observe(node, request, bindings, manager, modes)
        from .routing_guard import status as guard_status
        result = {"schema_version": PREFIX + "routing-status/v1", "guard": guard_status(node, old["workspace"]), "workspace": old["workspace"],
                "status": "observed" if mode != "unknown" else "blocked", "mode": mode,
                "bindings": list(bindings.values()), "effective_boundary": "next-fresh-host-session",
                "native_agent_read": "unverified"}
        if "profile_plans" in request:
            matches = [] if mode == "unknown" else [
                m for m in modes if all(b[m] == b[mode] for b in bindings.values())]
            result.update(active_routes=matches, mode="off" if "off" in matches else "on" if matches else "unknown")
        return result
    finally:
        manager.repository.close()


def plan(node, request):
    old, bindings, modes = _configurations(node, request)
    mode = request["mode"]
    if mode not in modes:
        fail("routing_mode", "Choose an explicitly retained approved configuration.")
    workspace = old["workspace_binding"]
    manager = Manager(node.root / "managed", create=False)
    try:
        current, active = _observe(node, request, bindings, manager, modes)
        if current == "unknown":
            fail("routing_drift", "Active entries differ from the reviewed configurations; inspect or recover first.")
        actions, children, expectations, desired, entries = [], [], [], [], {}
        for iid, b in sorted(bindings.items()):
            r, value = active[iid]
            # Keep the exact before-state as an optimistic fence even for no-op entries.
            expectations.append(value)
            if value["version_id"] != b[mode]:
                core = manager.plan("rollback", installation_id=iid, version_id=b[mode])
                if core["before"] != value or core["after"]["version_id"] != b[mode]:
                    fail("routing_drift", "Installation changed while planning.")
                children.append({"plan": core, **{k: r[k] for k in ("workspace", "name", "platform")}})
                version = core["version"]
                operation = "rollback"
            else:
                version = manager._version(value["version_id"])
                operation = "noop"
            target = {"name": b["name"], "platform": b["platform"], "target": b["target"],
                      "skill_id": b["portable_skill_id"], "entry": version.get("entrypoint", ".")}
            desired.append(target)
            actions.append({**target, "installation_id": iid, "action": operation})
            entries[target["name"]] = collection.SelectedEntry(b["portable_skill_id"],
                Path(version["snapshot"]["path"]), target["entry"], version["snapshot"]["source_tree_sha256"])
        checks = collection.inspect_declared_dependencies(entries, Path(workspace["path"]), old["declaration"].get("dependency_files", {}))
        findings = node._conflicts(workspace, desired)
        findings.extend({"code": "workspace_dependency", **row} for row in collection.required_blockers(checks))
        result = seal({"schema_version": PREFIX + "node-plan/v1", "binding": old["binding"],
            "routing_active_ids": sorted(bindings),
            **({"enrollment_id": old["enrollment_id"]} if "enrollment_id" in old else {}),
            "workspace": old["workspace"], "workspace_binding": workspace, "declaration": old["declaration"],
            "created_at": utc_now(), "children": children, "actions": actions, "desired": desired,
            "expectations": expectations, "findings": findings, "dependencies": checks,
            **({"discovery": node._discovery(workspace)} if "grok" in workspace["platforms"] else {}),
            "status": "blocked" if findings else "planned",
            "summary": {"changes": len(children), "unchanged": len(expectations) - len(children)}}, "plan_id")
        atomic_json(node.root / "plans" / (result["plan_id"] + ".json"), result)
        return result
    finally:
        manager.repository.close()


def check_active_set(node, plan, manager):
    if "routing_active_ids" not in plan:
        return
    active = sorted(r["installation_id"] for r in node._records(manager, plan["workspace"])
                    if manager.get_installation(r["installation_id"])["state"] == "active")
    if active != plan["routing_active_ids"]:
        fail("routing_drift", "Workspace gained or lost an active installation since routing review.")

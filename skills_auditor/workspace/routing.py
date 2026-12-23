"""Workspace-wide routing between two already reviewed, retained configurations.

This does not select a model, intercept a host, change capture consent, or
disable a Skill. The native entry advances only through a reviewed lifecycle
plan, before a subsequent host invocation/session.
"""
from ..lifecycle.locking import locked_paths
from .common import PREFIX, atomic_json, checked, declaration, digest, fail, identifier, read_json, seal, utc_now
from .providers import provider


def _file(service, workspace):
    return service.registry.root / "routing" / (identifier(workspace) + ".json")


def _source(service, workspace, profile):
    state = service.registry.read()
    binding = state["workspaces"].get(workspace)
    if binding is None:
        fail("workspace_missing", "Routing requires an enrolled workspace.")
    environment = binding["environment"]
    config = state["environments"][environment]
    if profile["binding_digest"] != digest([binding, config]):
        fail("routing_binding", "Workspace or environment binding changed; review a new baseline.")
    original = checked(read_json(service.registry.root / "plans" / (profile["source_plan_id"] + ".json")),
                       "plan_id", "plan")
    journal = read_json(service.registry.root / "transactions" / (original["plan_id"] + ".json"))
    if journal["status"] != "completed" or original.get("operation") != "deploy":
        fail("routing_history", "Routing requires a completed, approved workspace update.")
    if len(original["targets"]) != 1 or original["targets"][0]["workspace"] != workspace:
        fail("routing_scope", "Choose an update for exactly this workspace.")
    if (original.get("catalog_consent") or original.get("catalog_digest")
            or declaration(read_json(binding["declaration"])) != original["declarations"][workspace]):
        fail("routing_scope", "Use a local reviewed declaration; catalog routing or changed declarations are outside this first milestone.")
    return state, environment, config, original


def _profile(service, workspace):
    path = _file(service, workspace)
    if not path.is_file():
        fail("routing_unconfigured", "Bind a completed, reviewed workspace update first.")
    value = checked(read_json(path), "profile_id", "routing-profile")
    if value["workspace"] != workspace:
        fail("routing_binding", "Routing profile does not identify this workspace.")
    return value


def bind(service, workspace, plan, approval):
    checked(plan, "plan_id", "plan")
    if approval != plan["plan_id"]:
        fail("workspace_approval", "Confirm the exact completed update plan ID.")
    state = service.registry.read()
    binding = state["workspaces"].get(workspace)
    if binding is None:
        fail("workspace_missing", "Routing requires an enrolled workspace.")
    candidate = seal({"schema_version": PREFIX + "routing-profile/v1", "workspace": workspace,
                      "source_plan_id": plan["plan_id"],
                      "binding_digest": digest([binding, state["environments"][binding["environment"]]])},
                     "profile_id")
    _, env, config, original = _source(service, workspace, candidate)
    if original != plan:
        fail("routing_history", "The supplied update differs from the saved reviewed plan.")
    with locked_paths([service.registry.root / "coordinator"]):
        observation = provider(env, config).call("routing_status", workspace=workspace, plan=original["targets"][0]["plan"])
        if observation["guard"]["active_readers"] or observation["guard"]["pending_plan_id"]:
            fail("routing_guard_busy", "Release readers and resolve pending switching before rebinding.")
        if observation["mode"] != "on":
            fail("routing_drift", "Bind while the reviewed routed configuration is active.")
        path = _file(service, workspace)
        atomic_json(path, candidate)
    return {**observation, "profile_id": candidate["profile_id"]}


def status(service, workspace):
    profile = _profile(service, workspace)
    _, env, config, original = _source(service, workspace, profile)
    return {**provider(env, config).call("routing_status", workspace=workspace, plan=original["targets"][0]["plan"]),
            "profile_id": profile["profile_id"]}


def plan(service, workspace, mode):
    if mode not in {"on", "off"}:
        fail("routing_mode", "Choose on or off.")
    profile = _profile(service, workspace)
    state, env, config, original = _source(service, workspace, profile)
    node = provider(env, config).call("routing_plan", workspace=workspace, mode=mode,
                                     plan=original["targets"][0]["plan"])
    return service._save_plan({"schema_version": PREFIX + "plan/v1", "registry_digest": digest(state),
        "created_at": utc_now(), "operation": "routing", "routing_profile": profile["profile_id"],
        "routing_mode": mode, "declarations": original["declarations"], "sources": {},
        "targets": [{"workspace": workspace, "environment": env, "status": node["status"], "plan": node}]})


def check_plan(service, plan):
    if plan.get("operation") == "routing":
        workspace = plan["targets"][0]["workspace"]
        if _profile(service, workspace)["profile_id"] != plan["routing_profile"]:
            fail("routing_stale", "Routing profile changed after review.")

def turn_begin(service, workspace, platform, turn_id):
    profile = _profile(service, workspace)
    _, env, config, original = _source(service, workspace, profile)
    return provider(env, config).call("routing_begin", workspace=workspace, platform=platform,
        turn_id=turn_id, plan=original["targets"][0]["plan"])


def turn_confirm(service, workspace, lease_id, selected):
    profile = _profile(service, workspace)
    _, env, config, original = _source(service, workspace, profile)
    return provider(env, config).call("routing_confirm", workspace=workspace, lease_id=lease_id,
        selected=selected, plan=original["targets"][0]["plan"])


def _guard_provider(service, workspace):
    state = service.registry.read()
    config = state["workspaces"].get(identifier(workspace))
    if config is None:
        fail("workspace_missing", "Routing guard requires an enrolled workspace.")
    env = config["environment"]
    return provider(env, state["environments"][env])


def turn_end(service, workspace, lease_id):
    return _guard_provider(service, workspace).call("routing_end", workspace=workspace, lease_id=lease_id)


def cancel(service, workspace, pending_plan_id):
    return _guard_provider(service, workspace).call("routing_cancel", workspace=workspace,
        pending_plan_id=pending_plan_id)

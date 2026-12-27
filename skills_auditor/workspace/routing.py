"""Workspace-wide routing between two already reviewed, retained configurations.

This does not select a model, intercept a host, change capture consent, or
disable a Skill. The native entry advances only through a reviewed lifecycle
plan, before a subsequent host invocation/session.
"""
import re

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
    value = read_json(path)
    schema = "routing-profile-set" if isinstance(value, dict) and value.get("schema_version") == PREFIX + "routing-profile-set/v1" else "routing-profile"
    value = checked(value, "profile_id", schema)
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
        if _file(service, workspace).is_file() and _multi(_profile(service, workspace)):
            fail("routing_profile_scope", "Use bind-profile for an enrolled multi-profile workspace.")
        observation = provider(env, config).call("routing_status", workspace=workspace, plan=original["targets"][0]["plan"])
        if observation["guard"]["active_readers"] or observation["guard"]["pending_plan_id"]:
            fail("routing_guard_busy", "Release readers and resolve pending switching before rebinding.")
        if observation["mode"] != "on":
            fail("routing_drift", "Bind while the reviewed routed configuration is active.")
        path = _file(service, workspace)
        atomic_json(path, candidate)
    return {**observation, "profile_id": candidate["profile_id"]}


def _multi(profile):
    return profile.get("schema_version") == PREFIX + "routing-profile-set/v1"


def _key(platform, model, effort):
    if platform != "codex":
        fail("routing_profile_scope", "This first profile adapter supports Codex-only workspaces.")
    if (not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,159}", model)
            or not isinstance(effort, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,49}", effort)):
        fail("routing_profile_input", "Report the exact model and thinking level; no inferred aliases or missing values.")
    return {"platform": platform, "model": model, "effort": effort}


def _history_route(service, workspace, profile):
    state, env, config, original = _source(service, workspace, profile)
    routes = []
    seen = set()
    for pid in [profile["source_plan_id"], *(r["source_plan_id"] for r in profile["profiles"])]:
        if pid in seen:
            continue
        _, _, _, previous = _source(service, workspace, {**profile, "source_plan_id": pid})
        if previous["declarations"][workspace].get("platforms") != ["codex"]:
            fail("routing_profile_scope", "Use a Codex-only declared workspace for model profiles.")
        routes.append({"route": pid, "plan": previous["targets"][0]["plan"]})
        seen.add(pid)
    return state, env, config, original, {"plan": original["targets"][0]["plan"], "profile_plans": routes}


def _select(profile, platform, model, effort, revision=None, allow_default=False, use_default=False):
    key = _key(platform, model, effort)
    if use_default:
        if revision is not None or allow_default:
            fail("routing_profile_input", "Choose the original configuration or an exact profile revision/fallback, not both.")
        return {**key, "route": "off", "revision": None, "fallback": True}
    matches = [r for r in profile["profiles"] if all(r[k] == v for k, v in key.items())]
    if revision is not None:
        matches = [r for r in matches if r["source_plan_id"] == identifier(revision)]
        if not matches:
            fail("routing_profile_missing", "The exact requested profile revision is not approved.")
    if not matches:
        if not allow_default:
            fail("routing_profile_missing", "No exact approved profile; explicitly choose the retained original or review a new one.")
        return {**key, "route": "off", "revision": None, "fallback": True}
    record = matches[-1]
    return {**key, "route": record["route"], "revision": record["source_plan_id"], "fallback": False}


def _describe(profile, observation):
    latest = {}
    for row in profile["profiles"]:
        latest[(row["platform"], row["model"], row["effort"])] = row
    return {**observation, "profile_id": profile["profile_id"], "profiles": list(latest.values()),
            "profile_history": profile["profiles"], "matching_profiles": [r for r in latest.values()
                if r["route"] in observation.get("active_routes", [])],
            "concurrency": "one-active-version-set-per-workspace-cooperating-turns-only"}


def bind_profile(service, workspace, plan, approval, platform, model, effort, use_default=False):
    from ..features import MODEL_PROFILE_ADMISSION
    from .common import require_capability
    require_capability(MODEL_PROFILE_ADMISSION)
    checked(plan, "plan_id", "plan")
    if approval != plan["plan_id"]:
        fail("workspace_approval", "Confirm the exact completed update plan ID.")
    key = _key(platform, model, effort)
    with locked_paths([service.registry.root / "coordinator"]):
        state = service.registry.read()
        binding = state["workspaces"].get(workspace)
        if binding is None:
            fail("workspace_missing", "Routing requires an enrolled workspace.")
        path = _file(service, workspace)
        existing = _profile(service, workspace) if path.is_file() else None
        if existing and not _multi(existing) and existing["source_plan_id"] != plan["plan_id"]:
            fail("routing_profile_scope", "First bind the existing reviewed routed snapshot to a named profile.")
        if use_default and (not existing or not _multi(existing) or plan["plan_id"] != existing["source_plan_id"]):
            fail("routing_profile_scope", "Associate the retained original using the first reviewed update in an existing profile set.")
        anchor = existing["source_plan_id"] if existing else plan["plan_id"]
        candidate = {"schema_version": PREFIX + "routing-profile-set/v1", "workspace": workspace,
                     "source_plan_id": anchor,
                     "binding_digest": digest([binding, state["environments"][binding["environment"]]]),
                     "profiles": list(existing["profiles"]) if existing and _multi(existing) else []}
        if existing and existing["binding_digest"] != candidate["binding_digest"]:
            fail("routing_binding", "Workspace or environment binding changed; do not silently replace retained profiles.")
        _, _, _, supplied = _source(service, workspace, {**candidate, "source_plan_id": plan["plan_id"]})
        if supplied != plan:
            fail("routing_history", "The supplied update differs from the saved reviewed plan.")
        record = {**key, "source_plan_id": plan["plan_id"], "route": "off" if use_default else plan["plan_id"]}
        previous = [r for r in candidate["profiles"] if all(r[k] == v for k, v in key.items())]
        if any(r["source_plan_id"] == record["source_plan_id"] and r["route"] != record["route"] for r in previous):
            fail("routing_profile_scope", "A profile revision must uniquely identify one retained configuration.")
        if not previous or previous[-1] != record:
            if len(candidate["profiles"]) >= 64:
                fail("routing_profile_scope", "Profile registration history exceeds the bounded first-release capacity.")
            candidate["profiles"].append(record)
        seal(candidate, "profile_id")
        _, env, config, _, opts = _history_route(service, workspace, candidate)
        obs = provider(env, config).call("routing_status", workspace=workspace, **opts)
        if obs["guard"]["active_readers"] or obs["guard"]["pending_plan_id"]:
            fail("routing_guard_busy", "Release readers and resolve pending switching before binding a profile.")
        if record["route"] not in obs["active_routes"]:
            fail("routing_drift", "Bind while the exact newly approved version configuration is active.")
        atomic_json(path, candidate)
    return _describe(candidate, obs)


def profile_plan(service, workspace, platform, model, effort, revision=None, allow_default=False, use_default=False):
    profile = _profile(service, workspace)
    if not _multi(profile):
        fail("routing_profile_scope", "Bind a reviewed version to a named profile first.")
    selection = _select(profile, platform, model, effort, revision, allow_default, use_default)
    return _multi_plan(service, workspace, profile, selection["route"], selection)


def _multi_plan(service, workspace, profile, route, selection=None):
    state, env, config, original, opts = _history_route(service, workspace, profile)
    node = provider(env, config).call("routing_plan", workspace=workspace, mode=route, **opts)
    return service._save_plan({"schema_version": PREFIX + "plan/v1", "registry_digest": digest(state),
        "created_at": utc_now(), "operation": "routing", "routing_profile": profile["profile_id"],
        "routing_mode": route, **({"profile_selection": selection} if selection else {}),
        "declarations": original["declarations"], "sources": {},
        "targets": [{"workspace": workspace, "environment": env, "status": node["status"], "plan": node}]})


def status(service, workspace):
    profile = _profile(service, workspace)
    if _multi(profile):
        _, env, config, _, opts = _history_route(service, workspace, profile)
        return _describe(profile, provider(env, config).call("routing_status", workspace=workspace, **opts))
    _, env, config, original = _source(service, workspace, profile)
    return {**provider(env, config).call("routing_status", workspace=workspace, plan=original["targets"][0]["plan"]),
            "profile_id": profile["profile_id"]}


def plan(service, workspace, mode):
    if mode not in {"on", "off"}:
        fail("routing_mode", "Choose on or off.")
    profile = _profile(service, workspace)
    if _multi(profile):
        if mode != "off":
            fail("routing_profile_scope", "Select the exact named model and thinking level with profile-plan.")
        return _multi_plan(service, workspace, profile, "off")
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

def turn_begin(service, workspace, platform, turn_id, model=None, effort=None, revision=None, allow_default=False, use_default=False):
    with locked_paths([service.registry.root / "coordinator"]):
        profile = _profile(service, workspace)
        if _multi(profile):
            choice = _select(profile, platform, model, effort, revision, allow_default, use_default)
            _, env, config, _, opts = _history_route(service, workspace, profile)
            return provider(env, config).call("routing_begin", workspace=workspace, platform=platform,
                turn_id=turn_id, profile_selection=choice, **opts)
        if model is not None or effort is not None or revision is not None or allow_default or use_default:
            fail("routing_profile_scope", "This workspace has a legacy default/routed pair, not named profiles.")
        _, env, config, original = _source(service, workspace, profile)
        return provider(env, config).call("routing_begin", workspace=workspace, platform=platform,
            turn_id=turn_id, plan=original["targets"][0]["plan"])


def turn_confirm(service, workspace, lease_id, selected, model=None, effort=None):
    with locked_paths([service.registry.root / "coordinator"]):
        profile = _profile(service, workspace)
        if _multi(profile):
            report = _key("codex", model, effort)
            _, env, config, _, opts = _history_route(service, workspace, profile)
            return provider(env, config).call("routing_confirm", workspace=workspace, lease_id=lease_id,
                selected=selected, profile_report=report, **opts)
        if model is not None or effort is not None:
            fail("routing_profile_scope", "Named profile confirmation requires a bound profile set.")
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

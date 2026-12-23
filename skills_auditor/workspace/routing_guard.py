"""Cooperative, target-local reader leases and a queued routing writer.

All mutations enter through Node.dispatch's coordinator. Leases persist across
process death: elapsed time never proves a host has stopped reading. A host
must acquire before resolving Skills, confirm freshly resolved native paths,
and release only after its turn and tool work are terminal. This is not an
interception mechanism for uncooperative hosts or direct filesystem writers.
"""
import uuid
from pathlib import Path

from .common import PREFIX, atomic_json, digest, fail, fields, identifier, read_json, utc_now

SCHEMA = PREFIX + "routing-guard/v1"


def _key(node, workspace):
    bound = node._workspace(identifier(workspace))
    return digest([bound["path"], bound["path_identity"]])


def _path(node, workspace):
    return node.root / "routing-guards" / (_key(node, workspace) + ".json")


def _state(node, workspace):
    binding = digest([read_json(node.binding_path), node._workspace(workspace)])
    p = _path(node, workspace)
    if not p.is_file():
        return {"schema_version": SCHEMA, "binding": binding, "readers": {}, "pending": None}
    value = fields(read_json(p), {"schema_version", "binding", "readers", "pending"})
    if (value["schema_version"] != SCHEMA or not isinstance(value["readers"], dict)
            or not (value["pending"] is None or isinstance(value["pending"], str))):
        fail("routing_guard_binding", "Routing guard state is invalid; inspect before proceeding.")
    if value["binding"] != binding:
        # A supported workspace registration change may add a platform after
        # every reader and writer is finished. Never discard live lease state.
        if value["readers"] or value["pending"]:
            fail("routing_guard_binding", "Routing guard binding changed with live state; inspect before proceeding.")
        return {"schema_version": SCHEMA, "binding": binding, "readers": {}, "pending": None}
    return value


def _save(node, workspace, value):
    atomic_json(_path(node, workspace), value)


def _cancelled(node, workspace, plan_id):
    return node.root / "routing-guards" / _key(node, workspace) / (identifier(plan_id) + ".cancelled.json")


def status(node, workspace):
    value = _state(node, workspace)
    return {"active_readers": len(value["readers"]), "pending_plan_id": value["pending"],
            "readers": [{**{k: r[k] for k in ("lease_id", "turn_id", "platform", "confirmed")},
                         **({"profile_selection": r["profile_selection"]} if "profile_selection" in r else {})}
                        for r in value["readers"].values()],
            "coverage": "cooperating-hosts-only"}


def _expected(observation, platform, selection=None):
    if selection is not None:
        mode = selection["route"]
        if mode not in observation.get("active_routes", []):
            fail("routing_profile_switch_required", "Apply the reviewed plan for this exact model and thinking level before starting the turn.")
    elif "active_routes" in observation:
        fail("routing_profile_input", "A named profile turn must identify the model and thinking level.")
    else:
        mode = observation["mode"]
    if mode == "unknown":
        fail("routing_guard_unknown", "No verified routed or default configuration; inspect before starting a managed turn.")
    rows = [{"installation_id": b["installation_id"], "name": b["name"], "version_id": b[mode],
             "native_path": str(Path(b["target"]) / "SKILL.md"),
             "resolved_path": str((Path(b["target"]) / "SKILL.md").resolve(strict=True))}
            for b in observation["bindings"] if b["platform"] == platform]
    if not rows:
        fail("routing_guard_platform", "No routed installations for this agent platform in this workspace.")
    return sorted(rows, key=lambda r: r["installation_id"])


def begin(node, request):
    from . import routing_node
    node._binding(request)
    workspace = request["workspace"]
    turn_id = identifier(request["turn_id"])
    platform = request["platform"]
    selection = request.get("profile_selection")
    if selection is not None:
        fields(selection, {"platform", "model", "effort", "route", "revision", "fallback"})
        if selection["platform"] != platform or "profile_plans" not in request:
            fail("routing_profile_input", "Profile selection does not match the named host platform.")
    elif "profile_plans" in request:
        fail("routing_profile_input", "Named profile selection must precede discovery.")
    value = _state(node, workspace)
    existing = next((r for r in value["readers"].values() if r["turn_id"] == turn_id), None)
    if existing:
        if existing["platform"] != platform or existing.get("profile_selection") != selection:
            fail("routing_guard_turn", "Turn ID is already bound to another platform or profile.")
        return {"status": "acquired", **existing}
    if value["pending"]:
        return {"status": "pending", "pending_plan_id": value["pending"], "active_readers": len(value["readers"])}
    observation = routing_node.status(node, request)
    expected = _expected(observation, platform, selection)
    lease_id = uuid.uuid4().hex
    record = {"lease_id": lease_id, "turn_id": turn_id, "platform": platform,
              "mode": observation["mode"], "expected": expected, "confirmed": False, "acquired_at": utc_now(),
              **({"profile_selection": selection} if selection is not None else {})}
    value["readers"][lease_id] = record
    _save(node, workspace, value)
    return {"status": "acquired", **record}


def confirm(node, request):
    from . import routing_node
    node._binding(request)
    workspace = request["workspace"]
    value = _state(node, workspace)
    lease_id = identifier(request["lease_id"])
    reader = value["readers"].get(lease_id)
    if not reader:
        fail("routing_guard_lease", "Reader lease is not active.")
    selection = reader.get("profile_selection")
    if selection is not None:
        report = request.get("profile_report")
        if report != {k: selection[k] for k in ("platform", "model", "effort")}:
            fail("routing_profile_changed", "Host-reported model or thinking level changed after acquiring this lease.")
    elif request.get("profile_report") is not None or "profile_plans" in request:
        fail("routing_profile_changed", "A legacy lease cannot confirm a named profile.")
    observation = routing_node.status(node, request)
    if (_expected(observation, reader["platform"], selection) != reader["expected"]
            or (selection is None and observation["mode"] != reader["mode"])):
        fail("routing_guard_drift", "Installed versions or paths changed while the reader lease was held.")
    supplied = request["selected"]
    expected = {r["installation_id"]: r for r in reader["expected"]}
    if not isinstance(supplied, dict) or set(supplied) != set(expected):
        fail("routing_guard_selection", "Refresh the native catalog and provide exactly the routed installation path set.")
    for iid, raw in supplied.items():
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            fail("routing_guard_selection", "Native discovery evidence must include absolute paths.")
        try:
            resolved = str(Path(raw).resolve(strict=True))
        except (OSError, RuntimeError):
            fail("routing_guard_selection", "Selected Skill path is not readable.", installation_id=iid)
        row = expected[iid]
        if (raw not in {row["native_path"], row["resolved_path"]}
                or resolved != row["resolved_path"]):
            fail("routing_guard_selection", "Cached or foreign selector does not match the currently leased Skill entry.", installation_id=iid)
    reader["confirmed"] = True
    _save(node, workspace, value)
    return {"status": "confirmed", **reader, "evidence": "host-reported-native-selection-not-model-input"}


def end(node, request):
    node._binding(request)
    workspace = request["workspace"]
    value = _state(node, workspace)
    lease_id = identifier(request["lease_id"])
    if lease_id not in value["readers"]:
        fail("routing_guard_lease", "Reader lease is not active; inspect before retrying.")
    value["readers"].pop(lease_id)
    _save(node, workspace, value)
    return {"status": "released", "lease_id": lease_id, "active_readers": len(value["readers"]),
            "pending_plan_id": value["pending"]}


def before_write(node, plan):
    workspace, plan_id = plan["workspace"], plan["plan_id"]
    value = _state(node, workspace)
    routing = "routing_active_ids" in plan
    if routing and _cancelled(node, workspace, plan_id).exists():
        fail("routing_guard_cancelled", "This queued routing plan was cancelled; review a new plan.")
    if value["pending"] and value["pending"] != plan_id:
        fail("routing_guard_pending", "A different routing switch is awaiting completion or cancellation.")
    if not routing:
        if value["readers"] or value["pending"]:
            fail("routing_guard_busy", "Managed workspace writer is blocked by reader leases or a queued route.")
        return None
    if not value["pending"]:
        value["pending"] = plan_id
        _save(node, workspace, value)
    if value["readers"]:
        return {"status": "pending", "plan_id": plan_id, "active_readers": len(value["readers"])}
    return None


def complete(node, plan):
    if "routing_active_ids" not in plan:
        return
    value = _state(node, plan["workspace"])
    if value["pending"] == plan["plan_id"]:
        value["pending"] = None
        _save(node, plan["workspace"], value)


def cancel(node, request):
    node._binding(request)
    workspace = request["workspace"]
    plan_id = identifier(request["pending_plan_id"])
    value = _state(node, workspace)
    tombstone = _cancelled(node, workspace, plan_id)
    if value["pending"] != plan_id:
        if tombstone.exists():
            return {"status": "cancelled", "plan_id": plan_id}
        fail("routing_guard_pending", "Cancel only the exact pending routing plan.")
    if (node.root / "transactions" / (plan_id + ".json")).exists():
        fail("routing_guard_recovery", "Routing effects have started; recover or compensate instead of cancelling.")
    atomic_json(tombstone, {"plan_id": plan_id, "cancelled_at": utc_now()})
    value["pending"] = None
    _save(node, workspace, value)
    return {"status": "cancelled", "plan_id": plan_id}

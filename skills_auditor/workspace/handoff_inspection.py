"""Read an interrupted local handoff without adopting an entry or changing the journal."""
from pathlib import Path
import re

from ..lifecycle.common import LifecycleError, digest, paths_overlap
from ..lifecycle.engine import Manager, _entry, _matches
from ..lifecycle.status import DEFAULT_MAX_AGE_SECONDS, _verification, read_status
from .common import checked, identifier

_REVIEW = ("Preserve the target and staging entry. Check ownership and other writers. "
           "Do not delete, move or execute an unknown entry. Inspect the saved plan again after manual review.")
_BLOCK = ("Do not resume or reissue approval. Preserve the files and journal. "
          "Resolve the conflicting evidence with the workspace owner first.")
_PLAN = ("Inspect the original file with skills-audit workspace recover PLAN. "
         "A journal or an old client's aggregate verification is not approval.")


def decision(report, state, reason, instruction):
    return dict(report, resolution=state, reason=reason, next_step=instruction, can_resume=state == "resumable")


def blocked(report, reason):
    return decision(report, "blocked", reason, _BLOCK)


def same_link(path, observed, witness):
    """Rename preserves link mtime. A recycled inode with equal text is insufficient."""
    pointer = witness["pointer"]
    if not pointer or observed["kind"] != "symlink" or observed["link"] != pointer["link"]:
        return False
    try:
        info = Path(path).lstat()
    except OSError:
        return False
    # Earlier returns recorded ctime at creation, before rename changed ctime.
    # If that cannot be corroborated by the link's own mtime, stop.
    return (observed["identity"] == [info.st_dev, info.st_ino, info.st_ctime_ns]
            and observed["identity"][:2] == pointer["identity"][:2]
            and info.st_mtime_ns == witness.get("link_mtime_ns", pointer["identity"][2])
            and witness["published"] in (None, observed))


def inspect_pointer(manager, tx, target):
    """Only inspect the registered leaf and its deterministic sibling. Never follow either link."""
    txid = tx["transaction_id"]
    core = tx["plan"]
    report = {"transaction_id": txid, "journal_state": tx["state"], "target": str(target),
              "action": "leave" if core["operation"] == "uninstall" else "re-enroll",
              "installation_id": core["installation_id"]}
    if (not re.fullmatch(r"handoff-[0-9a-f]{48}", txid) or len(tx["steps"]) != 1 or len(core["steps"]) != 1
            or core["operation"] not in {"uninstall", "install-retained"}
            or core["plan_id"] != tx["approved_plan_id"]
            or core["plan_id"] != digest({k: v for k, v in core.items() if k != "plan_id"})
            or tx["state"] not in {"prepared", "applying", "recovery_needed"}):
        return blocked(report, "journal_mismatch")
    step = tx["steps"][0]
    if (step["path"] != str(target) or step["state"] not in {"pending", "intent", "completed"}
            or step != dict(core["steps"][0], state=step["state"]) or step["after"]["kind"] != "symlink"):
        return blocked(report, "step_mismatch")
    stage = target.parent / (".skills-auditor-tx-" + txid + "-0")
    report.update(stage_path=str(stage), step_state=step["state"])
    try:
        parent = target.parent.stat()
        if (target.parent.resolve(strict=True) != target.parent
                or step["parent_identity"] != [parent.st_dev, parent.st_ino]):
            return blocked(report, "parent_changed")
        observed, staged = _entry(target), _entry(stage)
    except (LifecycleError, OSError, RuntimeError):
        return blocked(report, "entry_unreadable")
    row = manager.repository.get("workspace_return_pointer", txid)
    witness = row["data"] if row else {}
    pointer = witness.get("pointer")
    report.update(stage_kind=staged["kind"], target_kind=observed["kind"], recorded_stage=bool(pointer))
    if row and witness.get("stage") != str(stage):
        return blocked(report, "witness_path_mismatch")
    if staged["kind"] != "missing":
        if not pointer:
            reason = "stage_unproven" if _matches(staged, step["after"]) else "stage_occupied"
            return decision(report, "inspection_required", reason, _REVIEW)
        if (staged != pointer or not same_link(stage, staged, witness)
                or not _matches(staged, step["after"]) or witness.get("published")
                or step["state"] != "intent"):
            return decision(report, "inspection_required", "stage_replaced", _REVIEW)
    if observed == step["before"]:
        if step["state"] == "completed" or witness.get("published"):
            return blocked(report, "publication_reversed")
        if pointer and staged["kind"] == "missing":
            return blocked(report, "recorded_stage_missing")
        phase = "staged" if pointer else "before_switch"
    elif step["state"] in {"intent", "completed"} and _matches(observed, step["after"]):
        if staged["kind"] != "missing":
            return decision(report, "inspection_required", "stage_and_target_present", _REVIEW)
        if not pointer:
            # Before pointer witnesses, a leave could already have delivered a
            # complete package. Only the existing exit owner can finish its denial.
            owner = manager.repository.get("native_publication", core["installation_id"])
            if (row or core["operation"] != "uninstall" or not owner or not owner["data"]["ready"]
                    or owner["data"].get("witness_required")
                    or owner["data"]["transaction_id"] != txid):
                return blocked(report, "publication_unproven")
            phase = "legacy_exit_readback"
        elif not _matches(pointer, step["after"]) or not same_link(target, observed, witness):
            return blocked(report, "published_pointer_changed")
        else:
            phase = "published" if witness.get("published") else "renamed_before_readback"
    else:
        return blocked(report, "target_changed")
    return decision(dict(report, phase=phase), "needs_plan", "pending_transaction", _PLAN)


def pending(node, manager, workspace=None):
    """Match returns by registered target, as their new installation does not exist yet."""
    projects = node._workspaces()
    paths = {}
    for row in manager.repository.list("workspace_installation"):
        mapping = row["data"]
        name = mapping["workspace"]
        if (workspace is not None and name != workspace) or name not in projects or mapping["platform"] != "codex":
            continue
        path = Path(projects[name]["path"]) / ".agents/skills" / identifier(mapping["name"])
        paths[str(path)] = mapping
    if not paths:
        return []
    results = []
    for record in manager.repository.list("transaction"):
        tx = record["data"]
        if not record["id"].startswith("handoff-") or tx["state"] in {"completed", "compensated"}:
            continue
        path = tx["plan"]["after"]["target"]
        if path not in paths:
            continue
        mapping = paths[path]
        installation = manager.get_installation(mapping["installation_id"])
        report = inspect_pointer(manager, tx, Path(path))
        if (tx["transaction_id"] != record["id"] or installation["target"] != path
                or installation["skill_id"] != tx["plan"]["after"]["skill_id"]):
            report = blocked(report, "ownership_mismatch")
        results.append(dict(report, workspace=mapping["workspace"], current={**mapping, "state": installation["state"],
                            "version_id": installation["version_id"], "valid": False,
                            "authorization_state": installation["authorization"]["state"]}))
    return results


def local_pending(node, workspace=None):
    if not (node.root / "managed/.skills-auditor-local/lifecycle/state.sqlite3").exists():
        return []
    manager = Manager(node.root / "managed", create=False)
    try:
        return pending(node, manager, workspace)
    finally:
        manager.repository.close()


def review(node, manager, name, plan, saved, validate):
    """Only a matching saved plan can upgrade a pointer observation to resumable."""
    tx = saved["data"]
    try:
        target = Path(node._workspace(name)["path"]) / ".agents/skills" / identifier(plan["name"])
    except (LifecycleError, OSError, RuntimeError) as error:
        return blocked({"transaction_id": tx["transaction_id"], "message": str(error)}, "workspace_changed")
    if (tx["plan"] != plan["child"] or tx["transaction_id"] != "handoff-" + plan["plan_id"][:48]
            or plan["workspace"] != name or plan["target"] != str(target)):
        return blocked({"transaction_id": tx["transaction_id"]}, "plan_mismatch")
    report = inspect_pointer(manager, tx, target)
    if report["resolution"] != "needs_plan":
        return report
    try:
        validate()
        if manager.repository.get("transaction", tx["transaction_id"]) != saved:
            return blocked(report, "journal_changed")
    except (LifecycleError, OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        return blocked(dict(report, message=str(error)[:1000], details=getattr(error, "details", {})),
                       getattr(error, "code", "evidence_unavailable"))
    return decision(report, "resumable", "reviewed_evidence_matches",
                    "Review the original plan and full ID. Only with explicit approval run "
                    "skills-audit workspace recover PLAN --mode resume --approve-plan-id FULL_PLAN_ID.")


def _workspace_owner(service, name):
    from .handoff import _resolve

    node, state, config, env = _resolve(service, name)
    binding = node._binding({"environment": config["environment"], "generation": env["generation"]})
    workspace = node._workspace(name)
    project = Path(workspace["path"])
    root = node.root / "managed"
    if (root.resolve() != root or project.resolve() != project or str(project) != config["path"]
            or paths_overlap(project, service.registry.root) or paths_overlap(project, node.root)
            or any(paths_overlap(project, other["path"]) for key, other in node._workspaces().items() if key != name)
            or workspace["platforms"] != ["codex"] or workspace["roots"] != {"codex": str(project / ".agents/skills")}):
        raise LifecycleError("ownership_mismatch", "Expected a registered local Codex project.")
    return node, workspace, state, binding


def _current_slot(node, manager, workspace, name, installation_id):
    records = node._records(manager, name)
    if len(records) != 1:
        raise LifecycleError("ownership_mismatch", "Select a workspace with one managed installation.")
    record, = records
    skill = identifier(record["name"])
    target = Path(workspace["roots"]["codex"]) / skill
    mapping = manager._get("workspace_installation", node._record_key(name, "codex", skill))
    current = manager.get_installation(installation_id)
    identity = manager._get("workspace_skill_uuid", digest([name, skill]))["data"]
    authority = current["authorization"]
    projection = manager._get("authorization", authority["grant_id"])
    member = manager.repository.get("workspace_membership", name)
    view = manager._get("workspace_view", name)["data"]
    active = current["state"] == "active"
    expected = {installation_id: {k: current[k] for k in ("version_id", "generation", "target")}} if active else {}
    if (record != {"workspace": name, "platform": "codex", "name": skill, "installation_id": installation_id}
            or mapping["data"] != record or current["installation_id"] != installation_id
            or current["target"] != str(target) or current["name"] != skill or current.get("native_snapshot")
            or authority != projection["data"] or not all(c["valid"] for c in manager._evidence_checks(current))
            or current["skill_id"] != identity["skill_id"] or current["state"] not in {"active", "uninstalled"}
            or view != {"workspace": name, "installations": expected} or (not active and not member)
            or (member and (member["data"]["installation_id"] != installation_id
                            or member["data"]["state"] != ("enrolled" if active else "left")))):
        raise LifecycleError("ownership_mismatch", "The installation does not own this workspace slot.")
    return current


def _prior_observation(repository, before):
    """The denial fence can invalidate the projection. Retain only bound historical facts."""
    iid = before["installation_id"]
    run = repository.get("verification-run", iid)
    latest = repository.get("latest-verification", iid)
    if not run or not latest:
        return None
    marker = run["data"]
    vid = latest["data"]["verification_id"]
    if (marker["state"] != "completed" or marker["verification_id"] != vid
            or marker["grant_id"] != before["authorization"]["grant_id"]
            or any(marker[k] != before[k] for k in ("generation", "version_id"))):
        return None
    row = repository.get("verification", vid)
    if row and row["data"]["verification_id"] == vid and _verification(row["data"], before):
        return {key: row["data"][key] for key in ("verification_id", "observed_at", "grant_id")}
    return None


def _guidance(service, manager, name, current, cached, plan):
    from .handoff import run

    iid, target = current["installation_id"], current["target"]
    action = cached.pop("recommended_next_action")
    cached.pop("schema_version")
    result = {"cached": cached, "resolution": "review", "reason": "ownership_uncertain",
              "next_step": "Preserve files and check workspace ownership and unfinished operations."}
    # A return can reserve this target under a *new* ID. Never attach that
    # transaction to its predecessor, or ignore an ID with a conflicting path.
    rows = [row for row in manager.repository.list("transaction")
            if row["data"]["state"] not in {"completed", "compensated"}
            and (row["data"]["plan"]["installation_id"] == iid
                 or row["data"]["plan"]["after"]["target"] == target)]
    if not rows:
        if plan is not None:
            return dict(result, reason="no_matching_transaction")
        if current["state"] == "uninstalled":
            return dict(result, resolution="historical", reason="lifecycle_uninstalled",
                        next_step="This installation is historical. Check current enrollment separately.")
        if cached["freshness"]["state"] == "unknown":
            return dict(result, reason="observation_unavailable")
        if manager.repository.get("native_publication", iid):
            return result
        return {"cached": cached, "resolution": "cached", "recommended_next_action": action}
    if len(rows) != 1:
        return result
    row, = rows
    tx = row["data"]
    core = tx["plan"]
    if (tx["transaction_id"] != row["id"] or core["project_root"] != str(manager.project_root)
            or core["operation"] != "uninstall" or core["installation_id"] != iid
            or core["after"]["target"] != target or current["state"] != "active"
            or core["before"]["authorization"]["grant_id"] != current["authorization"]["grant_id"]
            or any(core["before"][k] != current[k] for k in current if k != "authorization")):
        return result
    owner = manager.repository.get("native_publication", iid)
    if owner and owner["data"]["transaction_id"] != row["id"]:
        return result
    report = inspect_pointer(manager, tx, Path(target))
    if report["resolution"] != "needs_plan":
        return dict(result, reason=report["reason"], next_step=report["next_step"])
    if cached["observed_at"] is None:
        result["historical_observation"] = _prior_observation(manager.repository, core["before"])
    if plan is None:
        return dict(result, reason="original_plan_required", transaction_id=row["id"], phase=report["phase"],
                    next_step="This exit is incomplete. Locate and inspect the original saved plan.")
    try:
        checked(plan, "plan_id", "handoff")
    except (LifecycleError, TypeError, ValueError, RecursionError):
        return dict(result, reason="plan_mismatch")
    if (plan.get("workspace") != name or plan.get("action") != "leave" or plan.get("installation_id") != iid
            or plan.get("child") != core or row["id"] != "handoff-" + plan["plan_id"][:48]):
        return dict(result, reason="plan_mismatch")
    check = run(service, name, "leave", plan=plan, mode="inspect")
    recovery = check["recovery"]
    if check["transaction_id"] != row["id"] or recovery["resolution"] != "resumable":
        return dict(result, reason=recovery.get("reason", "inspection_required"))
    return dict(result, resolution="review_recovery", reason="pending_transaction",
                transaction_id=row["id"], phase=recovery["phase"],
                next_step="Inspect recovery with the original saved exit plan. This observation gives no approval.")


def read_workspace_status(service, workspace, installation_id, *, saved_plan=None, now=None,
                          max_age_seconds=DEFAULT_MAX_AGE_SECONDS):
    """Read one local installation and select at most one next step. Never resume."""
    unknown = {"resolution": "review", "cached": None, "reason": "evidence_unavailable",
               "next_step": "Check the project, installation and original workspace records."}
    try:
        node, project, registry, binding = _workspace_owner(service, workspace)
        manager = Manager(node.root / "managed", create=False)
        with manager.repository:
            before = _entry(manager.repository.path)
            current = _current_slot(node, manager, project, workspace, installation_id)
            cached = read_status(manager, installation_id, now=now, max_age_seconds=max_age_seconds)
            result = _guidance(service, manager, workspace, current, cached, saved_plan)
            # Recheck metadata without taking a writer lock or creating a coordination file.
            reopened, other, state, bound = _workspace_owner(service, workspace)
            if ((reopened.root, other, state, bound) != (node.root, project, registry, binding)
                    or before != _entry(manager.repository.path)):
                return dict(unknown, reason="workspace_stale")
            return result
    except LifecycleError as error:
        return dict(unknown, reason=error.code)
    except (KeyError, OSError, TypeError, AttributeError, ValueError, RuntimeError, IndexError):
        return unknown

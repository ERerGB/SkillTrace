"""Recognize the two workspace pointer transitions during metadata-only discovery."""

from pathlib import Path
import re

from ..lifecycle.common import digest
from ..lifecycle.engine import _timestamp
from ..lifecycle.pending import _rows, _validate
from .common import identifier
from .handoff import managed_history
from .migration_review import recorded_original


def _owner(manager, plan, target):
    """Use the retained slot, never a live link or an inferred workspace name."""
    after = plan["after"]
    skill = identifier(after["name"])
    if (target.parts[-3:] != (".agents", "skills", skill) or after.get("native_snapshot")
            or manager.project_root.name != "managed"):
        raise ValueError("unsupported workspace slot")
    found = None
    for row in _rows(manager.repository, "workspace_installation"):
        record = row["data"]
        if record["platform"] != "codex" or record["name"] != skill:
            continue
        current = manager.get_installation(record["installation_id"])
        if current["target"] != str(target):
            continue
        name = identifier(record["workspace"])
        identity = manager._get("workspace_skill_uuid", digest([name, skill]))
        if (found or row["id"] != digest([name, "codex", skill])
                or set(record) != {"workspace", "platform", "name", "installation_id"}
                or current["installation_id"] != record["installation_id"]
                or current["name"] != skill or current["skill_id"] != after["skill_id"] or identity["data"]["skill_id"] != after["skill_id"]):
            raise ValueError("conflicting workspace slot")
        member = manager.repository.get("workspace_membership", name)
        if member:
            info = member["data"]
            receipt = manager._get("receipt", info["receipt_id"])["data"]
            if (info["installation_id"] != current["installation_id"] or receipt["installation_id"] != info["installation_id"]
                    or not re.fullmatch("[0-9a-f]{64}", info["plan_id"])
                    or receipt["transaction_id"] != "handoff-" + info["plan_id"][:48]
                    or info["state"] != ("left" if current["state"] == "uninstalled" else "enrolled")):
                raise ValueError("conflicting enrollment")
        elif current["state"] == "uninstalled":
            raise ValueError("missing exit membership")
        found = current, member["data"] if member else None
    if not found:
        raise ValueError("missing workspace slot")
    return found


def _exit_entry(manager, plan, target, member):
    before, version = plan["before"], plan["version"]
    migration = managed_history(manager, before, target, member, leaving=True)
    tree = target.parent.parent / ("native-" + before["installation_id"]) / version["snapshot"]["snapshot_tree_sha256"] / "tree"
    kept = str(tree / version.get("entrypoint", "."))
    if plan["steps"][0]["after"]["link"] == kept:
        return kept, version
    if not migration:
        raise ValueError("unknown native destination")
    original, _, entry, _, _ = recorded_original(manager, migration, version, target, (target.parent.parent, manager.project_root.parent))
    return str(entry), original


def _prior_exit(manager, pointer):
    """Match one exact published pointer, even after a later enrollment replaced membership."""
    def matches_pointer(item):
        if item["published"] is not None:
            return item["published"] == pointer
        # Resume after rename can commit without a separate publication readback.
        # Require the staged inode and link, then validate the completed exit below.
        stage = item["pointer"]
        return (stage and stage["link"] == pointer["link"]
                and stage["identity"][:2] == pointer["identity"][:2])

    matches = (row["id"] for row in _rows(manager.repository, "workspace_return_pointer")
               if matches_pointer(row["data"]))
    txid, = matches
    row = manager._get("transaction", txid)
    if row["data"]["plan"]["operation"] != "uninstall" or row["data"]["state"] != "completed":
        raise ValueError("missing completed exit")
    return _validate(manager, "transaction", row)


def _check_witness(manager, tx, target, intent):
    txid = tx["transaction_id"]
    witness = manager.repository.get("workspace_return_pointer", txid)
    if not witness:
        if tx["snapshot_ready"]:
            raise ValueError("missing staging record")
        return
    recorded = witness["data"]
    stage = target.parent / (".skills-auditor-tx-" + txid + "-0")
    if recorded["stage"] != str(stage):
        raise ValueError("workspace staging path")
    staged, published = recorded["pointer"], recorded["published"]
    if staged is None:
        if published is not None or tx["steps"][0]["state"] == "completed":
            raise ValueError("missing staging evidence")
        return
    if type(recorded["link_mtime_ns"]) is not int or tx["steps"][0]["state"] == "pending":
        raise ValueError("invalid staging witness")
    for pointer in (staged, published):
        if pointer is not None and (pointer != dict(intent["after"], identity=pointer["identity"])
                                    or len(pointer["identity"]) != 3
                                    or any(type(i) is not int for i in pointer["identity"])):
            raise ValueError("workspace pointer mismatch")
    if published is not None and staged["identity"][:2] != published["identity"][:2]:
        raise ValueError("publication identity mismatch")


def recorded_native(manager, tx):
    """Return only the proven native link. Never bind a live handoff or grant recovery."""
    txid, plan = tx["transaction_id"], tx["plan"]
    iid = plan["installation_id"]
    target = Path(plan["after"]["target"])
    step, = tx["steps"]
    intent, = plan["steps"]
    completed = tx["state"] == "completed"
    manager._actor(tx["actor"])
    _timestamp(tx["created_at"])
    if (set(tx) != {"transaction_id", "schema_version", "state", "plan", "approved_plan_id", "steps",
                    "actor", "created_at", "error", "recovery_errors", "receipt_id", "grant_id", "snapshot_ready"}
            or type(tx["snapshot_ready"]) is not bool or not isinstance(tx["recovery_errors"], list)
            or (tx["state"] == "prepared" and (step["state"] != "pending" or tx["snapshot_ready"]))
            or (not tx["snapshot_ready"] and (tx["state"] in {"applying", "completed"} or step["state"] != "pending"))
            or not re.fullmatch(r"handoff-[0-9a-f]{48}", txid)
            or tx["schema_version"] != "skills-auditor-lifecycle-transaction/v1"
            or tx["state"] not in {"prepared", "applying", "recovery_needed", "completed"}
            or step["state"] not in {"pending", "intent", "completed"}
            or step != dict(intent, state=step["state"]) or (not completed and tx["receipt_id"] is not None)):
        raise ValueError("invalid workspace journal")
    current, member = _owner(manager, plan, target)
    _check_witness(manager, tx, target, intent)
    if plan["operation"] == "uninstall":
        owner = manager.repository.get("native_publication", iid)
        if (tx["grant_id"] is not None or (tx["snapshot_ready"] and not owner)
                or (owner and owner["data"]["transaction_id"] != txid)):
            raise ValueError("publication owner mismatch")
        if owner and (len(owner["data"]["identity"]) != 2 or any(type(i) is not int for i in owner["data"]["identity"])
                      or type(owner["data"]["ready"]) is not bool or (tx["snapshot_ready"] and not owner["data"]["ready"])):
            raise ValueError("invalid publication owner")
        if owner and "fence" in owner["data"]:
            fence = owner["data"]["fence"]
            if (not re.fullmatch("[0-9a-f]{64}", fence["plan_id"]) or txid != "handoff-" + fence["plan_id"][:48]
                    or fence["prior_projection"]["data"] != plan["before"]["authorization"]):
                raise ValueError("publication approval mismatch")
            if member and member["receipt_id"] == tx["receipt_id"] and member["plan_id"] != fence["plan_id"]:
                raise ValueError("exit approval mismatch")
        if completed:
            installation = manager.get_installation(iid)
            if (not owner or not owner["data"]["ready"] or installation["state"] != "uninstalled"
                    or installation["last_transaction_id"] != txid or installation["receipt_id"] != tx["receipt_id"]):
                raise ValueError("exit history mismatch")
        elif (current["installation_id"] != iid or current["state"] != "active"
              or any(current[k] != plan["before"][k] for k in current if k != "authorization")
              or current["authorization"]["grant_id"] != plan["before"]["authorization"]["grant_id"]):
            raise ValueError("pending exit owner mismatch")
        return _exit_entry(manager, plan, target, member)[0]

    if not re.fullmatch("[0-9a-f]{32}", tx["grant_id"]):
        raise ValueError("invalid return grant")
    if completed:
        grant = manager._get("grant", tx["grant_id"])["data"]
        if (grant["transaction_id"] != txid or grant["installation_id"] != iid
                or grant["plan_id"] != plan["plan_id"] or grant["skill_id"] != plan["after"]["skill_id"]):
            raise ValueError("return grant mismatch")
    prior = _prior_exit(manager, intent["before"])
    exit_plan = prior["plan"]
    if (exit_plan["after"]["target"] != str(target) or exit_plan["installation_id"] == iid
            or exit_plan["steps"][0]["parent_identity"] != intent["parent_identity"]
            or (not completed and (not member or member["state"] != "left"
                                   or member["native_pointer"] != intent["before"]
                                   or current["last_transaction_id"] != prior["transaction_id"]
                                   or manager.repository.get("installation", iid)))):
        raise ValueError("return owner mismatch")
    link, selected = _exit_entry(manager, exit_plan, target, member)
    if selected != plan["version"] or intent["before"]["link"] != link:
        raise ValueError("return version mismatch")
    return link

"""Verify a local migration and the exact native package selected for return."""
from pathlib import Path
import stat

from ..integration import IntegrationError, validate_receipt
from ..lifecycle.common import LifecycleError, paths_overlap
from ..lifecycle.snapshots import inspect_source, verify_snapshot
from .common import fail
from .dependencies import MANIFEST


def _require(ok, message, path):
    if not ok:
        fail("workspace_migration", message, path=str(path))


def _inventory(root):
    _require(root.resolve(strict=True) == root, "Package path was redirected.", root)
    start = root.stat()
    rows = []
    hashes = inspect_source(root, inventory=rows)
    files = {}
    for kind, path, mode, *extra in rows:
        _require(kind in {"file", "directory"}, "Only physical package contents are supported.", root / path)
        files[path] = {"kind": kind, "mode": mode}
        if kind == "file":
            files[path]["sha256"] = extra[0]
    info = root.stat()
    _require(root.resolve(strict=True) == root and start.st_dev == info.st_dev
             and start.st_ino == info.st_ino and start.st_ctime_ns == info.st_ctime_ns, "Package changed during review.", root)
    return {**hashes, "path": str(root), "identity": [info.st_dev, info.st_ino],
            "root_mode": format(stat.S_IMODE(info.st_mode), "04o"), "files": files}


def _retained(version, store):
    snapshot = verify_snapshot(version["snapshot"])
    tree = Path(snapshot["path"])
    _require(tree == store / snapshot["snapshot_tree_sha256"] / "tree", "Unexpected snapshot store.", tree)
    content = _inventory(tree)
    entry = Path(version.get("entrypoint", "."))
    _require(content["source_tree_sha256"] == snapshot["snapshot_tree_sha256"]
             and [p for p in content["files"] if Path(p).name == "SKILL.md"] == [str(entry / "SKILL.md")]
             and str(entry / MANIFEST) not in content["files"], "Expected one self-contained Skill.", tree)
    return {**content, "version_id": version["version_id"], "entry": str(tree / entry)}


def recorded_original(manager, migration, active, target, excluded):
    """Validate the retained migration receipt without reading the live source."""
    child = migration["plan"]
    manager._validate_plan(child, metadata_only=True)
    original = child["version"]
    root = Path(child["source"])
    source = root / original.get("entrypoint", ".")
    proof = child["legacy_receipt"]
    try:
        validate_receipt(proof)
    except IntegrationError as error:
        fail("workspace_migration", "Cannot verify the original integration receipt.", path=str(target),
             reason=error.code)
    _require(proof["status"] == "completed" and len(proof["results"]) == 1 and not proof.get("dependencies"),
             "Expected one completed local integration without external dependencies.", target)
    item = proof["results"][0]
    step = child["steps"][0]
    _require(item["scope"] == "project" and item["environment"] == "codex"
             and item["action"] == "create_link" and item["archive_path"] is None
             and Path(item["root"]) / item["name"] == target and step["path"] == str(target)
             and item["expected_target"] == str(source)
             and item["entry_after"] == {"kind": "symlink", "target": str(source), "resolved": str(source)}
             and step["before"]["kind"] == "symlink" and step["before"]["link"] == str(source)
             and original.get("entrypoint", ".") == active.get("entrypoint", ".")
             and all(not paths_overlap(root, reserved) for reserved in excluded),
             "The original entry, ownership or package layout is unsupported.", target)
    return original, root, source, proof, item


def compare(manager, migration, active, target, excluded):
    """The original link no longer exists. Verify the recorded entry and live source separately."""
    original, root, source, proof, item = recorded_original(manager, migration, active, target, excluded)
    prior = _retained(original, manager.store_root)
    selected = _retained(active, manager.store_root)
    status, observed = "unavailable", None
    try:
        if root.resolve(strict=True) != root:
            status = "redirected"
        else:
            observed = _inventory(root)
            if (observed["source_tree_sha256"] != original["snapshot"]["source_tree_sha256"]
                    or observed["snapshot_tree_sha256"] != prior["snapshot_tree_sha256"]):
                status = "changed"
            elif inspect_source(source)["source_tree_sha256"] != item["expected_tree_sha256"]:
                status = "entry_changed"
            else:
                status = "verified"
    except FileNotFoundError:
        status = "missing"
    except (OSError, RuntimeError, LifecycleError):
        status = "unavailable"
    changed = sorted(path for path in set(prior["files"]) | set(selected["files"])
                     if prior["files"].get(path) != selected["files"].get(path))
    return {"original": {"status": status, "path": str(root), "entry": str(source),
                         "expected_source_sha256": original["snapshot"]["source_tree_sha256"],
                         "retained": prior, "observed": observed},
            "active": selected, "changed_paths": changed,
            "integration_receipt_id": proof["receipt_id"], "migration_receipt_id": migration["receipt_id"],
            "migration_transaction_id": migration["transaction_id"]}


def verify_original(observed):
    """Read back the user-owned tree without changing any of its contents."""
    root = Path(observed["path"])
    try:
        actual = _inventory(root)
    except (OSError, RuntimeError):
        fail("workspace_migration", "The reviewed original is unavailable.", path=str(root))
    _require(actual == observed, "The reviewed original changed.", root)


def adoption(manager, name, member, current, target, native, review, leave, workspace, binding):
    """Match the saved exit to its durable approval and re-read both physical alternatives."""
    ident = current["installation_id"]
    tx = manager.inspect_transaction(current["last_transaction_id"])
    publication = manager._get("native_publication", ident)["data"]
    choice = leave["migration_choice"]
    step = tx["plan"]["steps"][0]
    _require(leave["plan_id"] == member["plan_id"] == publication["fence"]["plan_id"]
             and current["last_transaction_id"] == publication["transaction_id"] == "handoff-" + leave["plan_id"][:48]
             and member["receipt_id"] == current["receipt_id"] == tx["receipt_id"]
             and leave["child"] == tx["plan"] and publication["ready"]
             and leave["workspace"] == name and leave["binding"] == binding
             and leave["workspace_identity"] == workspace["path_identity"]
             and leave["installation_id"] == ident and leave["skill_id"] == current["skill_id"]
             and leave["version_id"] == current["version_id"] and leave["target"] == str(target)
             and leave["native_package"] == native and member["migration_choice"] == choice
             and leave["native_entry"] == member["native_pointer"]["link"] == step["after"]["link"]
             and leave["migration"] == review,
             "The approved exit, ownership or migration evidence changed.", target)
    parent = target.parent.stat()
    restoring = choice == "restore-original"
    root = Path(native["path"])
    directory = root if restoring else root.parents[1]
    info = directory.stat()
    _require(step["parent_identity"] == [parent.st_dev, parent.st_ino]
             and directory.resolve(strict=True) == directory and publication["identity"] == [info.st_dev, info.st_ino],
             "The native package or discovery parent was replaced.", target)
    selected = review["original"]["retained"] if restoring else review["active"]
    version = manager._version(selected["version_id"])
    observed = review["original"]["observed"] if restoring else _inventory(root)
    _require(version["skill_id"] == current["skill_id"]
             and observed["snapshot_tree_sha256"] == selected["snapshot_tree_sha256"]
             and (restoring or observed["root_mode"] == selected["root_mode"]),
             "The native package no longer matches the selected version.", root)
    return version, {"prior_exit": leave, "migration_choice": choice,
                     "native_identity": _identities(observed),
                     "original_identity": _identities(review["original"]["observed"]),
                     "exit_receipt_id": tx["receipt_id"], "exit_version_id": current["version_id"]}


def _identities(inventory):
    """Bind replacements, including byte-identical files, from review through commit."""
    root = Path(inventory["path"])
    identities = {}
    for name in [".", *inventory["files"]]:
        info = (root / name).lstat()
        _require(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                 "A return needs physical, unshared native files.", root / name)
        identities[name] = [info.st_dev, info.st_ino, info.st_ctime_ns]
    return identities


def check_return(manager, member, installation, plan):
    """A completed return may be replayed only while its exact grant and pointer remain current."""
    from ..lifecycle.engine import _entry
    target = Path(installation["target"])
    auth = installation["authorization"]
    original = plan["prior_exit"]["migration"]["original"]["observed"]
    verify_original(original)
    native = original if plan["migration_choice"] == "restore-original" else _inventory(Path(plan["native_package"]["path"]))
    _require(_identities(original) == plan["original_identity"] and _identities(native) == plan["native_identity"]
             and native["source_tree_sha256"] == plan["native_package"]["source_tree_sha256"]
             and member["managed_pointer"] == _entry(target) and member["state"] == "enrolled"
             and member["migration_choice"] == plan["migration_choice"]
             and member["migration_transaction_id"] == plan["prior_exit"]["migration"]["migration_transaction_id"]
             and manager._get("authorization", auth["grant_id"])["data"] == auth
             and all(c["valid"] for c in manager._evidence_checks(installation))
             and installation["version_id"] == plan["version_id"],
             "Only a historical return receipt remains.", target)

"""Read-only comparison of a single local migration and its active package."""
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


def compare(manager, migration, active, target, excluded):
    """The original link no longer exists. Verify the recorded entry and live source separately."""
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
    _require(_inventory(root) == observed, "The reviewed original changed.", root)

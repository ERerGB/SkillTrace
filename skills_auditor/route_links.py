"""Keep explicitly scanned root Skill aliases usable during legacy routing.

The legacy route command is not a workspace transaction. Repoint only root
directory symlinks directly exposing a superseded SKILL.md in the same
visible pack; ambiguous layouts must be reviewed rather than rewritten.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from typing import Optional, Tuple
import uuid

from .lifecycle.common import LifecycleError


class RouteLinkError(LifecycleError):
    def __init__(self, message):
        super().__init__("route_root_link", message)


@dataclass(frozen=True)
class RootLink:
    path: Path
    raw_target: str
    device: int
    inode: int


@dataclass(frozen=True)
class RootLinkPlan:
    duplicate: Path
    canonical: Path
    duplicate_sha256: str
    canonical_sha256: str
    links: Tuple[RootLink, ...]
    blocker: Optional[str] = None


def _contains(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _entry(path: Path) -> Path:
    # Resolve the parent before retargeting any aliases. Do not dereference the
    # final component: route archive/delete operates on that entry.
    return path.parent.resolve() / path.name


def _snapshot(path: Path) -> RootLink:
    stat = path.lstat()
    return RootLink(path, os.readlink(path), stat.st_dev, stat.st_ino)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def root_link_plan(action, root: Path) -> Optional[RootLinkPlan]:
    if action.action not in {"archive", "delete"} or not root.is_dir():
        return None
    duplicate = _entry(Path(action.duplicate_path))
    canonical = _entry(Path(action.canonical_path))
    links = []
    indirect = False
    children = sorted(root.iterdir(), key=str)
    for child in children:
        if not child.is_symlink():
            continue
        active = child / "SKILL.md"
        try:
            if not active.is_file():
                continue
            exposed = _entry(active)
            # Also detect a SKILL.md file symlink to the file being removed.
            depends = exposed == duplicate or active.resolve(strict=True) == duplicate
            if duplicate.is_dir():
                depends = depends or _contains(exposed, duplicate)
            if not depends:
                continue
            links.append(_snapshot(child))
            indirect = indirect or exposed != duplicate
        except (OSError, RuntimeError) as exc:
            raise RouteLinkError("Cannot safely inspect an active root Skill symlink.") from exc
    if not links:
        return None

    blocker = None
    if indirect or duplicate.name != "SKILL.md" or canonical.name != "SKILL.md":
        blocker = "indirect Skill link or non-SKILL.md route target; review aliases explicitly"
    elif not duplicate.is_file() or not canonical.is_file() or duplicate.parent == canonical.parent:
        blocker = "selected and superseded Skill directories are not independently usable"
    else:
        # Shared top-level bundle (possibly a symlinked pack) within the
        # explicit scan, never an arbitrary same-name Skill across packs.
        shared = False
        for child in children:
            if not child.is_dir():
                continue
            try:
                pack = child.resolve(strict=True)
                if pack != root.resolve() and _contains(duplicate.parent, pack) and _contains(canonical.parent, pack):
                    shared = True
                    break
            except (OSError, RuntimeError):
                continue
        if not shared:
            blocker = "selected and superseded Skill directories do not share a visible pack; review aliases explicitly"
        elif _contains(canonical.parent, duplicate.parent) or _contains(duplicate.parent, canonical.parent):
            blocker = "selected and superseded Skill directories overlap; review aliases explicitly"
    return RootLinkPlan(
        duplicate, canonical,
        _sha(duplicate) if duplicate.is_file() else "",
        _sha(canonical) if canonical.is_file() else "",
        tuple(links), blocker,
    )


def check_plan(action, root: Path) -> Optional[RootLinkPlan]:
    current = root_link_plan(action, root)
    planned = getattr(action, "_root_link_plan", None)
    if current != planned:
        raise RouteLinkError("Root Skill symlinks or selected bytes changed since routing plan; preview again.")
    if current and current.blocker:
        raise RouteLinkError(f"Cannot safely archive/delete while root Skill symlinks remain active: {current.blocker}.")
    return current


def _replace(link: RootLink, target: str) -> RootLink:
    # Stage on the same filesystem and atomically replace the symlink, keeping
    # an active directory visible. A stale entry is never intentionally removed.
    if _snapshot(link.path) != link:
        raise RouteLinkError("Root Skill symlink changed before apply; preview again.")
    staged = link.path.with_name(".route-link-" + uuid.uuid4().hex)
    from .lifecycle.guards import assert_legacy_mutation_allowed
    assert_legacy_mutation_allowed([link.path, staged])
    os.symlink(target, staged, target_is_directory=True)
    try:
        if _snapshot(link.path) != link:
            raise RouteLinkError("Root Skill symlink changed before apply; preview again.")
        os.replace(staged, link.path)
    finally:
        if staged.is_symlink():
            staged.unlink()
    return _snapshot(link.path)


def apply_with_root_links(plan: RootLinkPlan, mutate) -> None:
    """Repoint aliases before the old file is removed; restore them on error."""
    changed = []
    try:
        for link in plan.links:
            target = os.path.relpath(plan.canonical.parent, link.path.parent)
            replacement = _replace(link, target)
            changed.append((link, replacement))
        for link, _ in changed:
            if not (link.path / "SKILL.md").is_file() or _entry(link.path / "SKILL.md") != plan.canonical:
                raise RouteLinkError("Replacement root Skill entry does not expose the selected Skill.")
        mutate()
    except BaseException:
        # If mutation failed after actually removing the old entry, retaining
        # selected aliases is safer than restoring inactive ones.
        if plan.duplicate.is_file():
            for old, replacement in reversed(changed):
                _replace(replacement, old.raw_target)
        raise

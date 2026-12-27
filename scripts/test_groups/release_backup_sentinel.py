"""Synthetic historical backup/restore sentinel; NOT a production restore tool.

Only the existing disposable migration fixture may be swapped. Staged links
are compared as link text, never followed. Historical bytes and authority are
restored only at an unchanged, quiescent synthetic checkpoint.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile


class BackupBoundaryError(ValueError):
    pass


def manifest(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise BackupBoundaryError("expected ordinary fixture root directory")
    rows = {}

    def visit(path, relative):
        info = path.lstat()
        row = {"mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid}
        if stat.S_ISLNK(info.st_mode):
            row.update(kind="link", target=os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):
            row["kind"] = "directory"
        elif stat.S_ISREG(info.st_mode):
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(path, flags), "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                    raise BackupBoundaryError("fixture file changed while opening")
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(65536), b""):
                    digest.update(chunk)
            row.update(kind="file", sha256=digest.hexdigest(), size=info.st_size)
        else:
            raise BackupBoundaryError("special file excluded from fixture backup")
        rows[relative] = row
        if row["kind"] == "directory":
            for child in sorted(path.iterdir(), key=lambda p: p.name):
                visit(child, child.name if relative == "." else relative + "/" + child.name)

    visit(root, ".")
    return rows


def manifests(root, names):
    return {name: manifest(Path(root) / name) for name in names}


def assert_quiescent(guard):
    if guard.get("active_readers", 0) or guard.get("pending_plan_id"):
        raise BackupBoundaryError("active reader or pending activation; do not restore")


class FixtureBackup:
    """Scoped test-only image/restore helper requiring the disposable fixture."""
    names = ("state", "isolated-home")

    def __init__(self, root):
        self.root = Path(root).resolve()
        if (not self.root.name.startswith("skilltrace-upgrade-") or
                self.root.parent != Path(tempfile.gettempdir()).resolve() or
                self.root.stat().st_uid != os.getuid()):
            raise BackupBoundaryError("not a disposable migration fixture")
        if any((self.root / n).is_symlink() or not (self.root / n).is_dir() for n in self.names):
            raise BackupBoundaryError("fixture roots missing or redirected")
        self.scratch = self.root / "backup-audit"
        self.scratch.mkdir(mode=0o700)
        self.image = self.scratch / "image"
        self.expected = manifests(self.root, self.names)
        self.copy(self.root, self.image)
        self.verify(self.image)
        # Private fixture-only evidence. Do not publish paths, state or credentials.
        (self.scratch / "manifest.json").write_text(json.dumps(self.expected, sort_keys=True), encoding="utf-8")
        os.chmod(self.scratch / "manifest.json", 0o600)

    def copy(self, source, destination):
        destination.mkdir(mode=0o700)
        for name in self.names:
            if (source / name).is_symlink():
                raise BackupBoundaryError("refusing redirected backup root")
            shutil.copytree(source / name, destination / name, symlinks=True)

    def verify(self, image):
        if not image.is_dir() or image.is_symlink():
            raise BackupBoundaryError("missing backup image")
        try:
            actual = manifests(image, self.names)
        except (FileNotFoundError, NotADirectoryError, OSError) as exc:
            raise BackupBoundaryError("incomplete backup image") from exc
        if actual != self.expected:
            raise BackupBoundaryError("backup bytes, links, permissions or owner differ")

    def untouched(self):
        if manifests(self.root, self.names) != self.expected:
            raise BackupBoundaryError("live state diverged; do not replace with stale backup")

    def stage(self, label):
        staged = self.scratch / label
        self.verify(self.image)
        self.copy(self.image, staged)
        self.verify(staged)
        return staged

    def restore_fixture(self, stage, *, guard=None, interrupt_after_quarantine=False):
        """Only an unchanged synthetic checkpoint may be swapped.

        This is a test simulation of interruption between same-filesystem
        renames; it does not claim multi-root atomicity or power-loss recovery.
        """
        assert_quiescent(guard or {})
        self.verify(stage)
        self.untouched()
        previous = self.scratch / (stage.name + "-previous")
        previous.mkdir(mode=0o700)
        moved = []
        installed = []
        try:
            for name in self.names:
                (self.root / name).rename(previous / name)
                moved.append(name)
                if interrupt_after_quarantine:
                    raise BackupBoundaryError("simulated interruption after quarantine")
                (stage / name).rename(self.root / name)
                installed.append(name)
            self.untouched()
        except BaseException:
            for name in reversed(installed):
                (self.root / name).rename(stage / name)
            for name in reversed(moved):
                (previous / name).rename(self.root / name)
            self.untouched()
            raise
        # Retain original roots in fixture quarantine until fixture cleanup.
        return previous


def rejected(call, contains):
    try:
        call()
    except BackupBoundaryError as error:
        return contains in str(error)
    return False


def audit(root, check, old_verify, clone_verify):
    backup = FixtureBackup(root)
    check("backup manifest preserves complete fixture bytes links modes and owner",
          manifests(backup.image, backup.names), backup.expected)
    check("backup private evidence directory mode", stat.S_IMODE(backup.scratch.stat().st_mode), 0o700)
    check("backup missing image refused", rejected(lambda: backup.verify(backup.scratch/"absent"), "missing"))
    partial = backup.scratch/"partial"
    partial.mkdir(mode=0o700)
    shutil.copytree(backup.image/"state", partial/"state", symlinks=True)
    check("backup partial image refused", rejected(lambda: backup.verify(partial), "fixture root"))
    corrupt = backup.stage("corrupt")
    custom = corrupt/"state/sibling/.agents/skills/user-owned/SKILL.md"
    with custom.open("ab") as stream:
        stream.write(b"\nSYNTHETIC CORRUPTION\n")
    check("backup corrupt image refused", rejected(lambda: backup.restore_fixture(corrupt), "differ"))
    backup.untouched()
    check("backup negatives leave original state unchanged", True)
    interrupted = backup.stage("interrupted")
    check("backup interruption after quarantine recovered",
          rejected(lambda: backup.restore_fixture(interrupted, interrupt_after_quarantine=True), "simulated interruption"))
    backup.untouched()
    check("backup interrupted restore restores original state", True)
    stage = backup.stage("complete")
    previous = backup.restore_fixture(stage)
    backup.untouched()
    check("backup same checkpoint restored exact full fixture bytes", True)
    # Copied directories have different inodes even at the same path. A
    # registry must refuse the replaced workspace, not treat copied grants
    # as live. Restore original *objects* before operating the original.
    try:
        clone_verify()
    finally:
        rejected_copy = backup.scratch / "rejected-copy"
        rejected_copy.mkdir(mode=0o700)
        for name in backup.names:
            (backup.root / name).rename(rejected_copy / name)
            (previous / name).rename(backup.root / name)
    backup.untouched()
    check("backup original objects recovered after clone refusal", True)
    old_verify()
    check("backup original historical CLI verification passed", True)
    return backup


def refuse_live_restore(backup, check, guard=None):
    if guard is not None:
        check("backup active reader and pending activation refuse restore",
              rejected(lambda: backup.restore_fixture(backup.image, guard=guard), "active reader"))
    else:
        before = manifests(backup.root, backup.names)
        check("backup stale checkpoint refused after candidate changes",
              rejected(lambda: backup.restore_fixture(backup.image), "live state diverged"))
        check("backup stale refusal preserves newer live bytes links modes and owner",
              manifests(backup.root, backup.names), before)

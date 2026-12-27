"""Explicit capability boundary for native Windows, not a filesystem emulation.

The managed backend requires POSIX descriptor-relative no-follow traversal,
directory fsync, permission normalization and process-death-safe flock. A
Windows locking shim alone cannot supply those guarantees. Until a native
backend is independently verified, allow only the tested inspection subset.
"""
import sys

from .lifecycle.common import LifecycleError


class PlatformUnsupportedError(LifecycleError):
    def __init__(self, operation):
        super().__init__(
            "platform_unsupported",
            "Native Windows does not yet support this operation. SkillTrace's "
            "managed filesystem backend requires Linux/macOS. Use an existing "
            "Linux/macOS environment (including WSL on its Linux filesystem), "
            "retain existing state and revalidate before any managed change. "
            "Native help/version and read-only audit, metadata, discovery, "
            "feature-flags and Skill Trace status/check are supported.",
            details={"platform": "win32", "operation": operation},
        )


def is_native_windows():
    return sys.platform == "win32"


def require_posix_backend(operation):
    """Reject native Windows before opening or creating managed state."""
    if is_native_windows():
        raise PlatformUnsupportedError(operation)


def windows_cli_supported(args):
    """Positive capability list: untested new commands do not gain authority."""
    command = args.command
    if command == "audit":
        return not args.with_drift
    if command == "skill-trace":
        return args.action in {"status", "check"}
    return command in {"metadata", "audit-discovery", "feature-flags"}


def require_cli_capability(args):
    if is_native_windows() and not windows_cli_supported(args):
        raise PlatformUnsupportedError(args.command)

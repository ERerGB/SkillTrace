"""Plan supported managed exits. The delivery executor owns every effect."""

from ..lifecycle.common import LifecycleError


OPERATIONS = frozenset({"disable", "archive", "uninstall"})


def plan(manager, operation, **inputs):
    """Preserve each existing transition. Never approximate detach by uninstall."""
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise LifecycleError("invalid_operation", "Expected disable, archive or uninstall.")
    return manager.plan(operation, **inputs)


__all__ = ["OPERATIONS", "plan"]

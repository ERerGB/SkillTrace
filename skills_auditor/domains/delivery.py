"""Managed delivery and the shared lifecycle executor for reviewed effects."""

from ..lifecycle.common import LifecycleError
from ..lifecycle.context import project_context
from ..lifecycle.status import DEFAULT_MAX_AGE_SECONDS, read_status, unknown_status
from ..workspace.handoff_inspection import read_workspace_status


OPERATIONS = frozenset({
    "install", "install-retained", "migrate", "update", "edit", "enable",
    "enable-from-source", "move", "rename", "rollback",
})


def plan(manager, operation, **inputs):
    """Use an explicitly scoped lifecycle owner. Planning may observe damage."""
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise LifecycleError("invalid_operation", "Expected a managed delivery operation.")
    return manager.plan(operation, **inputs)


def apply_reviewed(manager, plan, *, approve_plan_id, transaction_id=None, actor="local-operator"):
    """Delegate approval, locks, journal, and receipt to the same owner for all intents."""
    return manager.apply(plan, approve_plan_id=approve_plan_id, transaction_id=transaction_id, actor=actor)


def recover(manager, transaction_id, *, mode, approve_plan_id=None, actor="local-operator"):
    return manager.recover(transaction_id, mode=mode, approve_plan_id=approve_plan_id, actor=actor)


def read_cached_status(project_root, installation_id, *, now=None, max_age_seconds=DEFAULT_MAX_AGE_SECONDS):
    """Read point-in-time evidence without creating a repository or verifying.

    A fresh observation can predate a moved target or pending workspace operation.
    This is neither a live integrity check nor permission to invoke a Skill.
    """
    from ..lifecycle.engine import Manager

    root = project_context(project_root)["project_root"]
    if root is None:
        raise LifecycleError("invalid_context", "An explicit project root is required.", exit_code=2)
    if installation_id is None:
        raise LifecycleError("invalid_status_input", "An installation ID is required.", exit_code=2)
    try:
        manager = Manager(root, create=False)
    except LifecycleError as error:
        return unknown_status(installation_id, reason=error.code, project_root=root,
                              now=now, max_age_seconds=max_age_seconds)
    try:
        return read_status(manager, installation_id, now=now, max_age_seconds=max_age_seconds)
    finally:
        manager.repository.close()


def verify(manager, installation_id):
    """Actively verify the installation, persisting evidence and possible grant invalidation."""
    return manager.verify(installation_id)


__all__ = ["OPERATIONS", "plan", "apply_reviewed", "recover", "read_cached_status", "read_workspace_status", "verify"]

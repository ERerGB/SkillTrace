"""Managed delivery and the shared lifecycle executor for reviewed effects."""

from ..lifecycle.common import LifecycleError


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


def verify(manager, installation_id):
    """Installed verification may record invalidation. It is not an artifact inspection."""
    return manager.verify(installation_id)


__all__ = ["OPERATIONS", "plan", "apply_reviewed", "recover", "verify"]

"""Compare a retained selection and a candidate. No planning or activation."""

from dataclasses import dataclass

from ..lifecycle.common import LifecycleError
from ..lifecycle.engine import _entrypoint
from ..lifecycle.snapshots import _HASH


@dataclass(frozen=True)
class SelectionComparison:
    source_changed: bool
    entry_changed: bool

    @property
    def unchanged(self):
        return not (self.source_changed or self.entry_changed)


def compare_selection(version, inspection, entrypoint):
    """Compare evidence for the same Skill and package scope supplied by the caller.

    This is the workspace's source/entry comparison. Ownership, local edits,
    installed health and target layout need independent checks.
    """
    try:
        before = version["snapshot"]["source_tree_sha256"]
        after = inspection["source_tree_sha256"]
    except (KeyError, TypeError) as error:
        raise LifecycleError("invalid_comparison", "Both source observations are required.") from error
    if not all(isinstance(value, str) and _HASH.fullmatch(value) for value in (before, after)):
        raise LifecycleError("invalid_comparison", "Expected two exact source tree hashes.")
    return SelectionComparison(before != after, _entrypoint(version.get("entrypoint", ".")) != _entrypoint(entrypoint))


__all__ = ["SelectionComparison", "compare_selection"]

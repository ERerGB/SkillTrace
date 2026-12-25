"""Collection: inspect already-declared selected dependencies.

This surface does not infer new dependency edges, choose unrelated skills,
seal a new graph, or assert native runtime readiness.
"""

from ..workspace.dependencies import SelectedEntry
from ..workspace.dependencies import blockers as required_blockers
from ..workspace.dependencies import inspect as inspect_declared_dependencies

__all__ = ["SelectedEntry", "inspect_declared_dependencies", "required_blockers"]

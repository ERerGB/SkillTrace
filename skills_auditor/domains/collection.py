"""Collection: inspect already-declared selected dependencies.

Declared dependency preflight remains unchanged. The opt-in Git detector
proposes source references and previews explicit reviewed scopes; it never
implicitly activates a dependency, seals a graph or asserts runtime readiness.
"""

from ..workspace.dependencies import SelectedEntry
from ..workspace.dependencies import blockers as required_blockers
from ..workspace.dependencies import inspect as inspect_declared_dependencies

from ..collection_detection import detect_git, preview_git_scope
from ..collection_graph import preview_git_graph
from ..collection_rebuild import CollectionVerificationSession, rebuild_git_collection
from ..collection_handoff import prepare_git_handoff, preview_native_handoff

__all__ = ["SelectedEntry", "inspect_declared_dependencies", "required_blockers",
           "detect_git", "preview_git_scope", "preview_git_graph",
           "CollectionVerificationSession", "rebuild_git_collection", "prepare_git_handoff", "preview_native_handoff"]

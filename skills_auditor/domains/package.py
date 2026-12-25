"""Package: inspect/capture existing source and immutable artifact evidence.

Capture uses the existing bounded standalone packet format and its native
plugin exclusion. It may use temporary staging; it never installs a Skill.
Artifact verification is not installation or host verification.
"""

from ..lifecycle.snapshots import inspect_source as inspect_artifact
from ..lifecycle.snapshots import verify_snapshot as verify_artifact
from ..workspace.sources import capture as capture_source_packet

__all__ = ["capture_source_packet", "inspect_artifact", "verify_artifact"]

"""Package: inspect/capture existing source and immutable artifact evidence.

Capture uses the existing bounded standalone packet format and its native
plugin exclusion. It may use temporary staging; it never installs a Skill.
Artifact verification is not installation or host verification.
"""

from ..lifecycle.common import LifecycleError, operation_failure
from ..lifecycle.snapshots import inspect_source as inspect_artifact
from ..lifecycle.snapshots import verify_snapshot as verify_artifact
from ..workspace.sources import capture as capture_source_packet


def inspect_retained_protocol(manager, version_id, *, claude_code=False, resources=None):
    """Read one exact version through its opened lifecycle owner.

    The explicit version may be historical. Do not resolve a live link, infer
    a host from truthy input or fall back to inspecting a mutable file.
    """
    from ..lifecycle.engine import Manager
    from ..protocol_resources import HOSTS

    if not isinstance(manager, Manager) or not isinstance(version_id, str):
        raise LifecycleError("invalid_arguments", "An opened manager and version ID are required.", exit_code=2)
    invalid_host = resources is not None and (
        not isinstance(resources, str) or resources not in HOSTS)
    if type(claude_code) is not bool or invalid_host or (claude_code and resources is not None):
        raise LifecycleError("invalid_arguments", "Select one supported retained protocol.", exit_code=2)
    try:
        return manager.protocol_relations(version_id, claude_code=claude_code, resources=resources)
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise operation_failure(error) from error


__all__ = ["capture_source_packet", "inspect_artifact", "verify_artifact", "inspect_retained_protocol"]

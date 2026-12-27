"""Owner-local addresses and source bindings, separate from shared declarations."""
import copy
import os
from pathlib import Path

from ..lifecycle.common import LifecycleError, paths_overlap
from ..lifecycle.locking import locked_paths
from .common import PREFIX, atomic_json, digest, fail, fields, identifier, read_json
from .sources import source_binding


def default_root():
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "skills-auditor/workspaces"


class Registry:
    def __init__(self, root=None):
        from ..platform_support import require_posix_backend
        require_posix_backend("workspace registry")
        self.root = Path(root or default_root()).expanduser().resolve()
        self.path = self.root / "registry.json"

    def read(self):
        if not self.path.exists():
            return {"schema_version": PREFIX + "registry/v1", "revision": 0,
                    "environments": {}, "sources": {}, "workspaces": {}}
        value = read_json(self.path)
        fields(value, {"schema_version", "revision", "environments", "sources", "workspaces"})
        if value["schema_version"] != PREFIX + "registry/v1" or type(value["revision"]) is not int:
            fail("workspace_registry", "Unsupported or corrupt workspace registry.")
        for key in ("environments", "sources", "workspaces"):
            if not isinstance(value[key], dict):
                fail("workspace_registry", "Registry collections must be objects.")
        return value

    def put(self, kind, name, value):
        identifier(name)
        if kind == "sources":
            source_binding(value)
        elif kind == "environments":
            fields(value, {"generation", "provider", "state_dir"},
                   {"connection", "python", "python_path", "potology_state", "potology_tools", "potology_target", "pairing"})
            identifier(value["generation"])
            if value["provider"] not in {"local", "ssh", "potology"} or not Path(value["state_dir"]).is_absolute():
                fail("workspace_registry", "Environment needs local/ssh/potology provider and absolute target state directory.")
            if value["provider"] == "ssh" and not value.get("connection"):
                fail("workspace_registry", "SSH provider requires an existing native connection alias.")
            if value["provider"] == "potology" and not all(value.get(k) for k in ("potology_state", "potology_tools", "potology_target", "pairing")):
                fail("workspace_registry", "Potology provider requires its existing owner-local tools, state, target and pairing.")
        elif kind == "workspaces":
            fields(value, {"environment", "path", "declaration"})
            identifier(value["environment"])
            if not all(Path(value[k]).is_absolute() for k in ("path", "declaration")):
                fail("workspace_registry", "Workspace and local declaration bindings must be absolute.")
        else:
            fail("workspace_registry", "Unknown registry collection.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with locked_paths([self.root / "registry"]):
            current = self.read()
            if kind == "workspaces" and value["environment"] not in current["environments"]:
                fail("workspace_registry", "Register the execution environment first.")
            if kind == "sources" and "environment" in value and value["environment"] not in current["environments"]:
                fail("workspace_registry", "Register the source's owning environment first.")
            previous = current[kind].get(name)
            if previous == value:
                return current
            current[kind][name] = copy.deepcopy(value)
            current["revision"] += 1
            atomic_json(self.path, current)
            self.path.chmod(0o600)
            return current

    def identity(self):
        return digest(self.read())

    def matches_deployment(self, state, plan):
        """Accept one provably independent local registration on an ordinary deploy."""
        expected = plan["registry_digest"]
        if digest(state) == expected:
            return True
        # The stored v1 digest includes the revision. Reconstruct the entire
        # reviewed registry, including all unrelated bindings. Never compare
        # only today's selected values, which would miss change-then-revert.
        if (plan.get("operation") != "deploy" or set(plan) != {
                "schema_version", "registry_digest", "created_at", "operation", "declarations",
                "release_id", "source_specs", "source_owners", "sources", "targets",
                "status", "summary", "plan_id"} or state["revision"] < 1):
            return False
        environments = state["environments"]
        # Bound worst-case rehashing. Larger and non-local registries re-plan.
        try:
            if len(environments) > 32 or self.path.stat().st_size > 1024 * 1024:
                return False
            roots = [self.root]
            for name, config in environments.items():
                identifier(name)
                fields(config, {"provider", "state_dir", "generation"})
                identifier(config["generation"])
                if config["provider"] != "local" or not Path(config["state_dir"]).is_absolute():
                    return False
            used = {target["environment"] for target in plan["targets"]}
            for workspace in state["workspaces"].values():
                fields(workspace, {"environment", "path", "declaration"})
                used.add(workspace["environment"])
                roots.extend((workspace["path"], workspace["declaration"]))
            for source in state["sources"].values():
                source_binding(source)
                if "environment" in source:
                    used.add(source["environment"])
                roots.append(source["root"])
            if not used <= environments.keys():
                return False
            for name in environments.keys() - used:
                previous = dict(environments)
                added = previous.pop(name)
                if digest(dict(state, environments=previous, revision=state["revision"] - 1)) != expected:
                    continue
                roots.extend(value["state_dir"] for value in previous.values())
                # A not-yet-initialized leaf has no pre-existing owner.
                # Check lexical and resolved ancestry with the lifecycle's
                # case/Unicode rules, including aliases in either direction.
                path = Path(added["state_dir"])
                if ".." in path.parts:
                    return False
                try:
                    path.lstat()
                except FileNotFoundError:
                    pass
                else:
                    return False
                parent = path.parent.resolve(strict=True)
                if not parent.is_dir():
                    return False
                for root in map(Path, roots):
                    if (not root.is_absolute() or paths_overlap(path, root)
                            or paths_overlap(parent / path.name, root.resolve(strict=True))):
                        return False
                return True
        except (LifecycleError, OSError, RuntimeError, ValueError, TypeError, KeyError):
            return False
        return False

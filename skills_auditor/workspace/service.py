"""On-demand orchestration with exact approval and per-environment results."""
import json
from pathlib import Path

from ..lifecycle.common import LifecycleError
from ..lifecycle.locking import locked_paths
from .common import DEFAULT_PLATFORMS, MAX_BYTES, PREFIX, atomic_json, checked, declaration, digest, fail, identifier, read_json, seal, utc_now
from .providers import provider
from .registry import Registry
from ..domains.package import capture_source_packet as capture


class WorkspaceService:
    def __init__(self, registry_root=None):
        from ..platform_support import require_posix_backend
        require_posix_backend("workspace")
        self.registry = Registry(registry_root)

    def _capture(self, binding, state):
        owner = binding.get("environment")
        if owner is None:
            return capture(binding)
        if owner not in state["environments"]:
            fail("workspace_registry", "Source owner is not a registered environment.", environment=owner)
        source = {k: v for k, v in binding.items() if k != "environment"}
        return provider(owner, state["environments"][owner]).call("capture", source=source)

    def register(self, name, environment, path, declaration_path):
        identifier(name)
        state = self.registry.read()
        if environment not in state["environments"]:
            fail("workspace_registry", "Register an environment before its workspaces.")
        declared = declaration(read_json(declaration_path))
        result = provider(environment, state["environments"][environment]).call("register", workspace=name,
            path=str(path), platforms=declared.get("platforms", list(DEFAULT_PLATFORMS)))
        self.registry.put("workspaces", name, {"environment": environment, "path": str(path),
                          "declaration": str(Path(declaration_path).resolve())})
        return {**result, "leave_preview": f"skills-audit workspace leave {name} --keep-native",
                "migration_comparison": f"skills-audit workspace leave {name} --compare"}

    def leave_eligibility(self, workspace):
        from .exit_eligibility import inspect
        return inspect(self, workspace)

    def handoff(self, workspace, action, *, choice=None, exit_plan=None):
        from .handoff import run
        return run(self, workspace, action, choice=choice, exit_plan=exit_plan)

    def status(self):
        state = self.registry.read()
        result = {"schema_version": PREFIX + "status/v1", "environments": {},
                  "workspaces": state["workspaces"], "observed_at": utc_now()}
        from ..skill_trace import read_settings
        try:
            capture = read_settings()["enabled"]
        except (OSError, ValueError):
            capture = None
        result["capture"] = {"enabled": capture, "control": "skills-audit skill-trace disable"}
        result["leave_preview"] = "skills-audit workspace leave WORKSPACE --keep-native"
        result["migration_comparison"] = "skills-audit workspace leave WORKSPACE --compare"
        for name, config in state["environments"].items():
            try:
                result["environments"][name] = {"status": "observed", **provider(name, config).call("inspect")}
            except LifecycleError as error:
                result["environments"][name] = {"status": "unknown", "code": error.code, "message": error.message}
        if any(env.get("handoffs") for env in result["environments"].values()):
            result.update(status="incomplete", valid=False)
        return result

    def plan(self, workspaces=(), *, legacy_receipts=None, release=None, catalog_release=None, catalog_digest=None,
             catalog_selected=None, catalog_consent=None, preview=False, focus_skills=None):
        from .focused_upgrade import focus_names
        if focus_skills is not None:
            from ..features import FOCUSED_UPGRADE_ADMISSION
            from .common import require_capability
            require_capability(FOCUSED_UPGRADE_ADMISSION)
            focus_skills = focus_names(focus_skills)
            if not workspaces or release is not None or legacy_receipts or preview or any(
                    v is not None for v in (catalog_release, catalog_digest, catalog_selected, catalog_consent)):
                fail("workspace_upgrade_scope", "Focused upgrades require explicitly selected workspaces and live sources; do not combine with catalog, restore or migration.")
        if any(v is not None for v in (catalog_release, catalog_digest, catalog_selected, catalog_consent)):
            from .catalog import require_enabled
            require_enabled()
        state = self.registry.read()
        selected = list(workspaces) or sorted(state["workspaces"])
        if not selected or len(selected) != len(set(selected)):
            fail("workspace_input", "Select distinct registered workspaces.")
        if any(name not in state["workspaces"] for name in selected):
            fail("workspace_missing", "Requested workspace is not registered.")
        # Stop before source capture, release retention or any target planning.
        from .handoff_inspection import local_pending
        from .node import Node
        interrupted, observed = [], {}
        for name in selected:
            environment = state["workspaces"][name]["environment"]
            config = state["environments"][environment]
            if config["provider"] == "local":
                if environment not in observed:
                    observed[environment] = local_pending(Node(config["state_dir"]))
                reports = [item for item in observed[environment] if item["workspace"] == name]
                if reports:
                    interrupted.append({"workspace": name, "environment": environment, "status": "blocked",
                                        "error": {"code": "pending_transaction", "message": reports[0]["next_step"],
                                                  "details": {"transaction_id": reports[0]["transaction_id"],
                                                              "handoffs": reports}}})
        if interrupted:
            return {"status": "blocked", "targets": interrupted, "summary": {"changes": 0, "unchanged": 0,
                    "blocked": len(interrupted), "workspaces": len(selected)}, "reason": "handoff_incomplete"}
        declarations, source_ids, source_specs = {}, set(), {}
        for name in selected:
            value = declaration(read_json(state["workspaces"][name]["declaration"]))
            declarations[name] = value
            for source, spec in value.get("sources", {}).items():
                if source in source_specs and source_specs[source] != spec:
                    fail("workspace_source_conflict", "Workspaces declare different releases for the same source ID; use distinct IDs.", source=source)
                source_specs[source] = spec
            source_ids.update(value["baseline"])
            source_ids.update(v["source"] for v in value.get("overrides", {}).values() if v is not None)
        if catalog_release is not None and (catalog_selected is None or not catalog_consent):
            fail("catalog_selection", "Subscription-aware planning requires an enrolled reader and pinned release.")
        live_overrides = set()
        if catalog_release is not None:
            checked(catalog_release, "release_id", "release")
            baseline = {key for value in declarations.values() for key in value["baseline"]}
            published = catalog_release["sources"]
            local_baseline = {key for key in baseline - published.keys()
                              if key in state["sources"] and
                              source_specs.get(key, state["sources"][key]).get("kind") == "local"}
            if baseline - published.keys() - local_baseline:
                fail("catalog_baseline", "Declared baseline is absent from the pinned catalog.")
            packets = {}
            for key in sorted(source_ids):
                spec = source_specs.get(key)
                if (key not in baseline or key in local_baseline) and key in state["sources"]:
                    live_overrides.add(key)
                    packets[key] = self._capture({**state["sources"][key], **(spec or {})}, state)
                elif key in published:
                    packet = packets[key] = published[key]
                    if spec and (any(spec.get(k) != v for k, v in packet["origin"].items())
                            or spec["entries"] != packet["entries"] or spec["platforms"] != packet["platforms"]
                            or spec.get("required_files", []) != packet["required_files"]
                            or any(not any(i == "." or f["path"] == i or f["path"].startswith(i + "/")
                                           for i in spec["include"]) for f in packet["files"])
                            or any(not any(i == "." or f["path"] == i or f["path"].startswith(i + "/")
                                           for f in packet["files"]) for i in spec["include"])):
                        fail("catalog_spec", "Project source declaration differs from the catalog pin.", source=key)
                else:
                    fail("catalog_override", "Project override requires its own source binding.", source=key)
            release = seal({"schema_version": PREFIX + "release/v1", "sources": packets}, "release_id")
        if release is not None:
            checked(release, "release_id", "release")
            packets = release["sources"]
            if source_ids - set(packets):
                fail("workspace_source", "Retained release does not contain all selected sources.")
            packets = {k: packets[k] for k in sorted(source_ids)}
        elif source_ids - set(state["sources"]):
            fail("workspace_source", "A declared source has no owner-local binding.", sources=sorted(source_ids - set(state["sources"])))
        else:
            packets = {name: self._capture({**state["sources"][name], **source_specs.get(name, {})}, state) for name in sorted(source_ids)}
        retained = seal({"schema_version": PREFIX + "release/v1", "sources": packets}, "release_id")
        if len(json.dumps(retained).encode()) > MAX_BYTES:
            fail("workspace_capacity", "Aggregate release exceeds the portable transport bound; split the plan.")
        if not preview:
            atomic_json(self.registry.root / "releases" / (retained["release_id"] + ".json"), retained)
        targets = []
        for name in selected:
            config = state["workspaces"][name]
            environment = config["environment"]
            try:
                value = provider(environment, state["environments"][environment]).call("plan", workspace=name,
                    declaration=declarations[name], packets=packets,
                    **({"preview": True} if preview else {}),
                    **({"focus_skills": focus_skills} if focus_skills is not None else {}),
                    **({"catalog_selection": {"entries": catalog_selected, "local_sources": sorted(live_overrides),
                                               "workspace": catalog_consent["workspace"]}} if catalog_selected is not None else {}),
                    legacy_receipts=(legacy_receipts or {}).get(environment, []))
                targets.append({"workspace": name, "environment": environment, "status": value["status"], "plan": value})
            except LifecycleError as error:
                targets.append({"workspace": name, "environment": environment, "status": "blocked",
                                "error": {"code": error.code, "message": error.message, "details": error.details}})
        if preview:
            return {"targets": targets}
        return self._save_plan({"schema_version": PREFIX + "plan/v1", "registry_digest": digest(state),
            "created_at": utc_now(), "operation": "restore" if release else "deploy",
            **({"catalog_consent": catalog_consent} if catalog_consent else {}),
            **({"catalog_digest": catalog_digest, "live_overrides": sorted(live_overrides)} if catalog_release else {}), "declarations": declarations,
            **({"focus_skills": focus_skills} if focus_skills is not None else {}),
            "release_id": retained["release_id"],
            "source_specs": {name: source_specs[name] for name in sorted(source_ids) if name in source_specs},
            "source_owners": {} if release else {name: {
                "environment": state["sources"][name].get("environment", "controller"),
                "generation": state["environments"][state["sources"][name]["environment"]]["generation"]
                    if "environment" in state["sources"][name] else None,
                "root": state["sources"][name]["root"]} for name in sorted(source_ids)},
            "sources": {key: {"inspection": p["inspection"], "origin": p["origin"]} for key, p in packets.items()},
            "targets": targets})

    def _save_plan(self, value):
        value["status"] = "blocked" if any(t["status"] == "blocked" for t in value["targets"]) else "planned"
        value["summary"] = {"workspaces": len(value["targets"]),
            "changes": sum(t.get("plan", {}).get("summary", {}).get("changes", 0) for t in value["targets"]),
            "unchanged": sum(t.get("plan", {}).get("summary", {}).get("unchanged", 0) for t in value["targets"]),
            "blocked": sum(t["status"] == "blocked" for t in value["targets"])}
        if "focus_skills" in value:
            value["summary"]["preserved"] = sum(t.get("plan", {}).get("summary", {}).get("preserved", 0) for t in value["targets"])
        seal(value, "plan_id")
        atomic_json(self.registry.root / "plans" / (value["plan_id"] + ".json"), value)
        return value

    def _plan(self, value, approve_plan_id):
        checked(value, "plan_id", "plan")
        if value.get("catalog_consent") or value.get("catalog_digest"):
            from .catalog import require_enabled
            require_enabled()
        if approve_plan_id != value["plan_id"]:
            fail("workspace_approval", "Use the exact reviewed workspace plan ID.")
        if value["status"] != "planned":
            fail("workspace_blocked", "Resolve blocked workspaces before applying this plan.")
        from .routing import check_plan
        check_plan(self, value)
        state = self._reviewed_bindings(value)
        if value.get("catalog_consent"):
            from .directory import recheck
            recheck(value["catalog_consent"])
        elif value.get("catalog_digest"):
            fail("catalog_selection", "Regenerate this legacy catalog plan with environment subscriptions.")
        return state

    def _reviewed_bindings(self, value):
        state = self.registry.read()
        if not self.registry.matches_deployment(state, value):
            fail("workspace_stale", "Environment, source or workspace bindings changed after review.")
        # Reject superseded local enrollment before writing a controller
        # journal. The target repeats this check under its own coordinator.
        from .node import Node
        for target in value["targets"]:
            config = state["environments"][target["environment"]]
            if config["provider"] == "local":
                enrollment = Node(config["state_dir"])._enrollment(target["workspace"])
                if enrollment != target["plan"].get("enrollment_id"):
                    fail("workspace_stale", "The reviewed enrollment has been superseded.")
        for name, declared in value["declarations"].items():
            if declaration(read_json(state["workspaces"][name]["declaration"])) != declared:
                fail("workspace_stale", "Workspace declaration changed after review.", workspace=name)
        return state

    def apply(self, plan, *, approve_plan_id):
        if isinstance(plan, dict) and plan.get("schema_version") == PREFIX + "handoff/v1":
            from .handoff import run
            return run(self, plan["workspace"], plan["action"], plan=plan, approval=approve_plan_id, mode="apply")
        state = self._plan(plan, approve_plan_id)
        retained = checked(read_json(self.registry.root / "releases" / (plan["release_id"] + ".json")), "release_id", "release") if plan.get("release_id") else None
        for name, expected in plan["sources"].items():
            current = retained["sources"][name] if plan["operation"] == "restore" and name not in plan.get("live_overrides", []) else self._capture({**state["sources"][name], **plan.get("source_specs", {}).get(name, {})}, state)
            if {"inspection": current["inspection"], "origin": current["origin"]} != expected:
                fail("workspace_stale", "Selected source changed after review; no target effects started.", source=name)
        path = self.registry.root / "transactions" / (plan["plan_id"] + ".json")
        with locked_paths([self.registry.root / "coordinator", self.registry.root / "registry"]):
            # Pin the exact state used for capture through dispatch. Registry.put
            # takes the same lock. A concurrent change requires a fresh check.
            if digest(self._reviewed_bindings(plan)) != digest(state):
                fail("workspace_stale", "Registry changed during deployment preflight.")
            from .routing import check_plan
            check_plan(self, plan)
            if path.exists():
                result = read_json(path)
                if result["status"] != "completed":
                    fail("workspace_recovery_required", "Inspect/recover the recorded operation before retrying.")
                for target in plan["targets"]:
                    provider(target["environment"], state["environments"][target["environment"]]).call("apply",
                        plan=target["plan"], approve_plan_id=target["plan"]["plan_id"])
                if not self.verify([t["workspace"] for t in plan["targets"]])["valid"]:
                    fail("workspace_active_invalid", "Completed receipt is historical; current targets did not verify.")
                return result
            result = {"schema_version": PREFIX + "execution/v1", "plan_id": plan["plan_id"],
                      "created_at": utc_now(), "status": "running", "targets": []}
            atomic_json(path, result)
            for target in plan["targets"]:
                environment = target["environment"]
                result["in_flight"] = {"environment": environment, "workspace": target["workspace"]}
                atomic_json(path, result)
                try:
                    value = provider(environment, state["environments"][environment]).call("apply",
                        plan=target["plan"], approve_plan_id=target["plan"]["plan_id"])
                    result["targets"].append({"environment": environment, "workspace": target["workspace"], "status": value["status"], "result": value})
                except LifecycleError as error:
                    result["targets"].append({"environment": environment, "workspace": target["workspace"],
                        "status": "uncertain" if error.code == "workspace_uncertain" else "failed",
                        "code": error.code, "message": error.message, "details": error.details})
                result.pop("in_flight", None)
                atomic_json(path, result)
            result["status"] = ("completed" if all(t["status"] == "completed" for t in result["targets"]) else
                                "pending" if len(result["targets"]) == 1 and result["targets"][0]["status"] == "pending" else "partial")
            atomic_json(path, result)
            return result

    def verify(self, workspaces=(), *, native_platforms=()):
        if any(name != "grok" for name in native_platforms) or len(native_platforms) != len(set(native_platforms)):
            fail("workspace_platform", "Explicit native verification currently supports Grok Build only.")
        state = self.registry.read()
        results = []
        for name in list(workspaces) or sorted(state["workspaces"]):
            if name not in state["workspaces"]:
                fail("workspace_missing", "Workspace is not registered.")
            environment = state["workspaces"][name]["environment"]
            try:
                options = {"native_platforms": list(native_platforms)} if native_platforms else {}
                value = provider(environment, state["environments"][environment]).call("verify", workspace=name, **options)
            except LifecycleError as error:
                value = {"workspace": name, "valid": False, "status": "unknown", "code": error.code, "message": error.message}
            results.append({"environment": environment, **value})
        return {"schema_version": PREFIX + "verification/v1", "valid": bool(results) and all(t["valid"] for t in results), "targets": results}

    def rollback(self, plan):
        checked(plan, "plan_id", "plan")
        if plan.get("catalog_consent") or plan.get("catalog_digest"):
            from .catalog import require_enabled
            require_enabled()
        state = self.registry.read()
        journal = self.registry.root / "transactions" / (plan["plan_id"] + ".json")
        if not journal.is_file() or read_json(journal)["status"] != "completed":
            fail("workspace_recovery_required", "Rollback requires a completed deployment; inspect partial operations first.")
        consent = plan.get("catalog_consent")
        if consent:
            from .directory import recheck
            recheck(consent)
            # An inverse can expose a previous package (including nested native
            # entries). Re-plan that retained version against current consent.
            if any(child["plan"]["before"] and child["plan"]["before"]["state"] == "active"
                   for t in plan["targets"] for child in t["plan"]["children"]):
                fail("catalog_rollback", "Plan the retained version to revalidate its native entries against current subscriptions.")
        elif plan.get("catalog_digest"):
            fail("catalog_selection", "Use subscription-aware planning for this legacy catalog.")
        targets = []
        for target in reversed(plan["targets"]):
            environment = target["environment"]
            value = provider(environment, state["environments"][environment]).call("rollback", plan=target["plan"])
            targets.append({"workspace": target["workspace"], "environment": environment, "status": value["status"], "plan": value})
        return self._save_plan({"schema_version": PREFIX + "plan/v1", "registry_digest": digest(state), "created_at": utc_now(),
            "operation": "rollback", **({"focus_skills": plan["focus_skills"]} if "focus_skills" in plan else {}), **({"catalog_consent": consent} if consent else {}), "declarations": {n: declaration(read_json(state["workspaces"][n]["declaration"])) for n in plan["declarations"]},
            "sources": {}, "targets": targets})

    def export_release(self, plan, destination):
        checked(plan, "plan_id", "plan")
        if not plan.get("release_id"):
            fail("workspace_release", "This plan does not name a deployable source release.")
        # A focused update captures the live declaration's source packets,
        # while explicitly preserving non-selected installed versions. Do not
        # export that candidate packet as if it were the reviewed production
        # configuration. A fresh restore would use the declaration's bytes,
        # not the retained, possibly user-customized package.
        if "focus_skills" in plan:
            if plan["status"] != "planned" or any(t["status"] != "planned" for t in plan["targets"]):
                fail("workspace_release_selection", "Focused selection is not fully reviewable; resolve planning blockers before export.")
            mismatches = [{"workspace": target["workspace"], "name": action["name"],
                           "platform": action["platform"], "state": action["state"],
                           "declaration_alignment": action["declaration_alignment"]}
                          for target in plan["targets"]
                          for action in target.get("plan", {}).get("actions", [])
                          if action["action"] == "preserve" and
                          (action["state"] != "active" or action["declaration_alignment"] != "aligned")]
            if mismatches:
                fail("workspace_release_selection",
                     "Focused source packets do not reproduce preserved production selections. "
                     "Retain the current snapshots and review a complete exact source release before export.",
                     preserved=mismatches)
        value = checked(read_json(self.registry.root / "releases" / (plan["release_id"] + ".json")), "release_id", "release")
        atomic_json(destination, value)
        return {"release_id": value["release_id"], "path": str(Path(destination).resolve()), "contains_approvals": False}

    def recover(self, plan, *, mode="inspect", approve_plan_id=None):
        if isinstance(plan, dict) and plan.get("schema_version") == PREFIX + "handoff/v1":
            from .handoff import run
            return run(self, plan["workspace"], plan["action"], plan=plan, approval=approve_plan_id, mode=mode)
        if mode == "resume":
            if plan.get("catalog_consent") or plan.get("catalog_digest"):
                from .catalog import require_enabled
                require_enabled()
            with locked_paths([self.registry.root / "coordinator", self.registry.root / "registry"]):
                return self._recover(plan, mode=mode, approve_plan_id=approve_plan_id)
        return self._recover(plan, mode=mode, approve_plan_id=approve_plan_id)

    def _recover(self, plan, *, mode, approve_plan_id):
        checked(plan, "plan_id", "plan")
        if mode not in {"inspect", "resume"}:
            fail("workspace_recovery", "Recovery supports inspect and explicitly approved resume.")
        state = self._plan(plan, approve_plan_id) if mode == "resume" else self.registry.read()
        path = self.registry.root / "transactions" / (plan["plan_id"] + ".json")
        if not path.exists():
            fail("workspace_recovery", "No controller operation exists for this plan.")
        journal = read_json(path)
        observations = []
        for target in plan["targets"]:
            environment = target["environment"]
            try:
                value = provider(environment, state["environments"][environment]).call("recover", plan=target["plan"],
                    mode=mode, approve_plan_id=target["plan"]["plan_id"] if mode == "resume" else None)
                observations.append({"environment": environment, "workspace": target["workspace"], "status": value["status"], "result": value})
            except LifecycleError as error:
                observations.append({"environment": environment, "workspace": target["workspace"], "status": "unknown", "code": error.code})
        if mode == "resume":
            journal["targets"] = observations
            journal.pop("in_flight", None)
            journal["status"] = ("completed" if all(t["status"] == "completed" for t in observations) else
                                 "pending" if len(observations) == 1 and observations[0]["status"] == "pending" else "partial")
            atomic_json(path, journal)
        return {"status": journal["status"], "journal": journal, "observations": observations}

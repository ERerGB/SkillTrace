"""Single-entry local handoff. Manager owns WAL, pointer publication and receipt."""

import os
from contextlib import nullcontext
from pathlib import Path

from ..lifecycle.common import fsync_directory, paths_overlap
from ..lifecycle.engine import Manager, _entry, _matches, installation_entry
from ..lifecycle.locking import locked_paths
from ..lifecycle.snapshots import materialize, verify_snapshot
from . import dependencies, routing_guard
from .common import PREFIX, checked, declaration, digest, fail, identifier, read_json, seal
from .node import Node
from .handoff_inspection import inspect_pointer, review


def _identity(path):
    info = path.stat()
    return [info.st_dev, info.st_ino]


def _require(condition, message, **details):
    if not condition:
        fail("workspace_handoff", message, **details)


def _verify_package(package, choice):
    if choice == "restore-original":
        from .migration_review import verify_original
        verify_original(package)
    else:
        verify_snapshot(package)


def _resolve(service, name):
    state = service.registry.read()
    config = state["workspaces"].get(identifier(name))
    _require(config, "Select a registered workspace.")
    env = state["environments"].get(config["environment"])
    _require(env and env["provider"] == "local", "Only a registered local environment can hand back files.")
    node = Node(env["state_dir"])
    _require(node.root.is_dir() and str(node.root) == env["state_dir"], "Local state is missing or redirected.")
    return node, state, config, env


class _Boundary:
    """Reconstruct every path and dependency from the bound registry, never from CLI hints."""

    def __init__(self, service, name, action, node, manager, plan=None, legacy=False, choice=None, exit_plan=None):
        _require(action in {"leave", "re-enroll"}, "Unknown workspace action.")
        self.service, self.name, self.action = service, name, action
        self.node, self.manager, self.repo = node, manager, manager.repository
        self.leaving = action == "leave"
        self.plan = plan
        self.exit_plan = exit_plan
        if exit_plan is not None:
            checked(exit_plan, "plan_id", "handoff")
            _require(not self.leaving and exit_plan.get("action") == "leave"
                     and exit_plan.get("migration_choice") in ("restore-original", "keep-current"),
                     "Supply the approved migrated exit for this workspace.")
            choice = exit_plan["migration_choice"]
        self.choice = choice
        self.restoring = choice == "restore-original"
        self.early_denial = self.leaving and not legacy
        self.basis = self.observe()
        self.target = Path(self.basis["target"])
        self.native = self.basis["native_package"]
        path = Path(self.native["path"])
        self.directory = path if self.restoring else path.parents[1]
        self.outgoing = {"kind": "symlink", "link": self.basis["native_entry"]}
        self.manager._handoff = self

    def _managed_history(self, current, target, previous):
        """Prove each activation back to its installation, independent of version reuse."""
        cursor = current
        if not self.leaving:
            exit_tx = self.manager.inspect_transaction(current["last_transaction_id"])
            _require(exit_tx["plan"]["operation"] == "uninstall", "Missing exit transaction.")
            cursor = exit_tx["plan"]["before"]
            _require(cursor["version_id"] == current["version_id"]
                     and cursor["generation"] + 1 == current["generation"]
                     and cursor["authorization"]["grant_id"] == current["authorization"]["grant_id"],
                     "Exit does not match the last activation.")
        while True:
            _require(cursor["state"] == "active" and cursor["generation"] >= 1
                     and all(cursor[k] == current[k] for k in ("installation_id", "skill_id", "name", "target"))
                     and not cursor.get("native_snapshot") and cursor["authorization"]["state"] == "valid"
                     and all(c["valid"] for c in self.manager._evidence_checks(cursor)),
                     "Cannot verify the active installation history.", path=str(target))
            tx = self.manager.inspect_transaction(cursor["last_transaction_id"])
            child = tx["plan"]
            grant = self.repo.get("grant", cursor["authorization"]["grant_id"])
            _require(grant and all(grant["data"][key] == cursor[key] for key in
                                   ("installation_id", "skill_id", "version_id", "target"))
                     and grant["data"]["installation_generation"] == cursor["generation"]
                     and child["version"] == self.manager._version(cursor["version_id"]),
                     "Activation grant or immutable version changed.", path=str(target))
            if child["operation"] in {"install", "install-retained", "migrate"}:
                _require(cursor["generation"] == 1 and child["before"] is None,
                         "Unknown initial installation.", path=str(target))
                if child["operation"] == "install-retained" and previous and previous.get("migration_choice"):
                    # A new grant must not turn a migrated Skill into an ordinary addition.
                    origin = self.manager.inspect_transaction(previous["migration_transaction_id"])
                    initial = origin["plan"]
                    receipt = self.manager._get("receipt", origin["receipt_id"])["data"]
                    _require(origin["state"] == "completed" and initial["operation"] == "migrate"
                             and initial["plan_id"] == origin["approved_plan_id"] == receipt["plan_id"]
                             and receipt["transaction_id"] == origin["transaction_id"]
                             and initial["after"]["target"] == current["target"]
                             and initial["version"]["skill_id"] == current["skill_id"]
                             and initial["version"] == self.manager._version(initial["version"]["version_id"]),
                             "Cannot verify the original migration after re-enrollment.")
                    return origin
                return tx if child["operation"] == "migrate" else None
            _require(child["operation"] == "update" and child["before"]
                     and child["before"]["generation"] + 1 == cursor["generation"],
                     "Unknown activation history.", path=str(target))
            cursor = child["before"]

    def _reviewed_authority(self, current, projection):
        """Bind a denied installation to its exact pending leave, never to a fresh action."""
        self.fenced = False
        if not self.leaving:
            return current, projection
        owner = self.repo.get("native_publication", current["installation_id"])
        if not owner or not owner["data"].get("fence"):
            return current, projection
        fence = owner["data"]["fence"]
        _require(self.plan and self.early_denial and fence["plan_id"] == self.plan["plan_id"],
                 "Recover the original exit before another action.")
        child = self.plan["child"]
        tx = self.manager.inspect_transaction(owner["data"]["transaction_id"])
        _require(owner["data"]["transaction_id"] == "handoff-" + self.plan["plan_id"][:48]
                 and tx["plan"] == child and tx["approved_plan_id"] == child["plan_id"]
                 and tx["state"] in {"prepared", "applying", "recovery_needed"}
                 and owner["data"]["ready"] and child["before"]["authorization"]["state"] == "valid",
                 "The pending exit does not own this denial.")
        previous = fence["prior_projection"]
        denied = self._denied(child["before"])
        _require(current == denied and projection and projection["data"] == denied["authorization"]
                 and projection["revision"] == previous["revision"] + 1
                 and previous["data"] == child["before"]["authorization"]
                 and self.repo.get("installation", current["installation_id"])["revision"] == child["expected_revision"] + 1,
                 "The exit denial or its revision changed.")
        self.fenced = True
        # Compare the reviewed input with the sealed scope. The lifecycle writer
        # separately requires the exact *revoked* record through final commit.
        return child["before"], previous

    @staticmethod
    def _denied(before):
        return dict(before, authorization=dict(before["authorization"], state="revoked",
                                               reason_codes=["explicit_revocation"]))

    def expected_record(self, core):
        if self.fenced:
            return core["expected_revision"] + 1, self._denied(core["before"])
        return core["expected_revision"], core["before"]

    def _deny_before_switch(self, tx):
        # A durable v1 denial is visible to released verifiers even after SIGKILL.
        # Never restore this grant, even if a later publication check fails.
        with self.repo.atomic():
            core = tx["plan"]
            self.manager._preconditions(core, targets=True)
            if self.fenced:
                return
            ident = core["installation_id"]
            owner = self.repo.get("native_publication", ident)
            _require(owner and owner["data"]["ready"] and tx["steps"][0]["state"] == "pending"
                     and self.manager.inspect_transaction(self.txid) == tx, "Missing durable exit intent.")
            denied = self._denied(core["before"])
            grant_id = denied["authorization"]["grant_id"]
            projection = self.repo.get("authorization", grant_id)
            self.repo.put("authorization", grant_id, denied["authorization"], expected_revision=projection["revision"])
            self.repo.put("installation", ident, denied, expected_revision=core["expected_revision"])
            fence = {"plan_id": self.plan["plan_id"], "prior_projection": projection}
            self.repo.put("native_publication", ident, dict(owner["data"], fence=fence),
                          expected_revision=owner["revision"])
            self.repo.append_event(ident, "exit_grant_revoked", {"transaction_id": self.txid,
                                   "plan_id": self.plan["plan_id"], "grant_id": grant_id},
                                   actor=tx["actor"], tool="lifecycle")

    def observe(self):
        node, state, config, env = _resolve(self.service, self.name)
        _require(node.root == self.node.root, "Environment changed.")
        binding = node._binding({"environment": config["environment"], "generation": env["generation"]})
        workspace = node._workspace(self.name)
        project = Path(workspace["path"])
        _require(str(project) == config["path"] and workspace["platforms"] == ["codex"]
                 and workspace["roots"] == {"codex": str(project / ".agents/skills")},
                 "Select one local Codex-only workspace without redirected roots.", path=str(project))
        _require(not paths_overlap(project, self.service.registry.root),
                 "The native project and controller store must be independent.")
        for name, other in node._workspaces().items():
            if name != self.name:
                _require(not paths_overlap(project, other["path"]), "Overlapping workspace ownership.", path=other["path"])
        guard = routing_guard.status(node, self.name)
        _require(not guard["active_readers"] and not guard["pending_plan_id"] and
                 not os.path.lexists(self.service.registry.root / "routing" / (self.name + ".json")),
                 "Finish active readers and resolve routing before exit.")
        declared = declaration(read_json(config["declaration"]))
        _require(len(declared["baseline"]) == 1 and not declared.get("overrides")
                 and not declared.get("dependency_files") and not declared.get("cursor_shared_discovery")
                 and declared.get("platforms", ["codex"]) == ["codex"],
                 "Mixed selection or external project dependencies need separate review.")
        source = state["sources"].get(declared["baseline"][0])
        _require(source and source["kind"] == "local" and not source.get("environment"),
                 "Only a controller-local source is supported.")
        records = node._records(self.manager, self.name)
        _require(len(records) == 1 and set(records[0]) == {"name", "workspace", "platform", "installation_id"}
                 and records[0]["platform"] == "codex", "Expected one standalone managed addition.",
                 workspace=self.name, entries=[{"platform": r["platform"], "name": r["name"]} for r in records])
        record = records[0]
        slot = node._record_key(self.name, "codex", record["name"])
        mapping = self.repo.get("workspace_installation", slot)
        _require(mapping and mapping["data"] == record, "Workspace ownership mapping is incomplete.")
        current = self.manager.get_installation(record["installation_id"])
        version = self.manager._version(current["version_id"])
        target = project / ".agents/skills" / identifier(record["name"])
        _require(project.resolve(strict=True) == project and target.parent.resolve(strict=True) == target.parent
                 and not paths_overlap(project, node.root), "Workspace or native parent was redirected.")
        _require(str(target) == current["target"] and not current.get("native_snapshot")
                 and not paths_overlap(source["root"], project / ".agents"),
                 "Unknown or overlapping native ownership.", path=str(target))
        membership = self.repo.get("workspace_membership", self.name)
        previous = membership["data"] if membership else None
        _require((not previous and self.leaving) or (previous and previous["installation_id"] == current["installation_id"]
                 and previous["state"] == ("enrolled" if self.leaving else "left")),
                 "The requested action does not match the current enrollment.")
        _require(current["state"] == ("active" if self.leaving else "uninstalled")
                 and version["skill_id"] == current["skill_id"] and version["provenance"]["operation"] in {"install", "update", "migrate"}
                 and source["entries"] == {record["name"]: version.get("entrypoint", ".")}
                 and not declared.get("sources"),
                 "Expected an installation with a known active version.", path=str(target))
        local = self.repo.get("workspace_skill_uuid", digest([self.name, record["name"]]))
        _require(local and local["data"]["skill_id"] == current["skill_id"]
                 and declared.get("skill_ids", {}).get(record["name"], current["skill_id"]) == current["skill_id"],
                 "The portable Skill identity is not bound to this workspace.")
        view = self.repo.get("workspace_view", self.name)
        active = {current["installation_id"]: {k: current[k] for k in ("version_id", "generation", "target")}}
        _require(view and view["data"]["installations"] == (active if self.leaving else {}),
                 "The recorded active set has changed.")
        authority = current["authorization"]
        projection = self.repo.get("authorization", authority["grant_id"])
        reviewed, prior_projection = self._reviewed_authority(current, projection)
        _require(authority["state"] == ("valid" if self.leaving and not self.fenced else "revoked")
                 and projection and projection["data"] == authority
                 and all(c["valid"] for c in self.manager._evidence_checks(current)), "Missing or invalid lifecycle approval.")
        migration = self._managed_history(reviewed, target, previous)
        if migration:
            _require(self.leaving or self.exit_plan is not None,
                     "Re-enrollment requires --exit-plan with the approved migrated exit.", path=str(target))
            _require(self.choice in {"compare", "keep-current", "restore-original"},
                     "Use leave --compare before selecting a migrated package.", path=str(target))
        else:
            _require(self.choice is None, "This entry was not migrated. Use --keep-native.", path=str(target))
        for other in self.manager.list_installations():
            if other["installation_id"] != current["installation_id"] and other["state"] != "uninstalled":
                _require(not paths_overlap(other["target"], project), "Another managed target overlaps this workspace.")
        snap = verify_snapshot(version["snapshot"])
        tree = Path(snap["path"])
        key = snap["snapshot_tree_sha256"]
        _require(tree == self.manager.store_root / key / "tree", "Snapshot belongs to another store.")
        entry = version.get("entrypoint", ".")
        _require(list(tree.rglob("SKILL.md")) == [tree / entry / "SKILL.md"],
                 "Expected one native entry in the complete package.")
        _require(not (tree / entry / dependencies.MANIFEST).exists(),
                 "Packages with dependency declarations require separate handoff review.")
        directory = project / ".agents" / ("native-" + current["installation_id"])
        native = dict(snap, path=str(directory / key / "tree"), source_tree_sha256=key)
        for root in node._roots(workspace):
            if _entry(root)["kind"] != "missing":
                _require(root.is_dir() and not root.is_symlink(), "Cannot establish discovery membership.", path=str(root))
        conflicts = node._conflicts(workspace, [{"name": record["name"], "target": str(target)}])
        _require(not conflicts, "Resolve native discovery conflicts first.", findings=conflicts)
        if migration:
            from .migration_review import compare
            self.migration = compare(self.manager, migration, version, target,
                                     (project / ".agents", node.root, self.service.registry.root))
            original = self.migration["original"]
            if self.choice != "compare":
                _require(original["status"] == "verified", "Cannot verify the original. Review leave --compare.",
                         path=original["path"], reason=original["status"])
                if self.restoring:
                    native = original["observed"]
        evidence = {}
        if not self.leaving:
            _require(previous["native_package"] == native, "Native ownership no longer matches the recorded exit.")
            if migration:
                _require(self.exit_plan["declaration_digest"] == digest(declared)
                         and self.exit_plan["environment"] == config["environment"],
                         "The workspace declaration or environment changed after exit.")
                from .migration_review import adoption
                version, evidence = adoption(self.manager, self.name, previous, current, target, native,
                                             self.migration, self.exit_plan, workspace, binding)
        elif migration:
            evidence = {"migration": self.migration, "migration_choice": self.choice}
        return {"workspace": self.name, "workspace_path": str(project), "action": self.action, **evidence,
                "environment": config["environment"],
                "host": "codex", "binding": binding, "registry_digest": digest(state),
                "declaration_digest": digest(declared), "workspace_identity": workspace["path_identity"],
                "scope_digest": digest([mapping, view, membership, reviewed, local, prior_projection]),
                **({"grant_transition": "revoke-before-switch"} if self.early_denial else {}),
                "installation_id": current["installation_id"], "generation": current["generation"],
                "skill_id": current["skill_id"], "version_id": version["version_id"], "name": record["name"],
                "target": str(target), "managed_entry": installation_entry(version, current),
                "native_package": native, "native_entry": str(Path(native["path"]) / entry),
                "expected_discovery": str(target / "SKILL.md"), "prior_receipt": current["receipt_id"]}

    def comparison(self):
        current = self.manager.get_installation(self.basis["installation_id"])
        self.manager._owned_observation(current, _entry(self.target))
        review = self.migration
        return {"schema_version": PREFIX + "migration-comparison/v1",
                "status": "review" if review["original"]["status"] == "verified" else "blocked",
                **{key: self.basis[key] for key in ("workspace", "workspace_path", "environment", "host",
                   "skill_id", "installation_id", "generation", "target", "managed_entry", "prior_receipt")},
                **review, "options": {"restore-original": {"link": review["original"]["entry"],
                                      "effect": "Relink the verified original at its existing location."},
                                     "keep-current": {"link": self.basis["native_entry"],
                                      "effect": "Copy the complete installed snapshot into this project."}},
                "selected": None, "expected_discovery": self.basis["expected_discovery"]}

    def accepts(self, operation, path, observation):
        return (not self.leaving and operation == "install-retained" and Path(path) == self.target
                and observation == self.repo.get("workspace_membership", self.name)["data"]["native_pointer"])

    def preview(self):
        if self.leaving:
            core = self.manager._build_plan("uninstall", installation_id=self.basis["installation_id"])
        else:
            core = self.manager._build_plan("install-retained", target=self.target, name=self.basis["name"],
                                            version_id=self.basis["version_id"])
            if self.exit_plan:
                self.manager._check_inflight(core)
        return seal({"schema_version": PREFIX + "handoff/v1", **self.basis, "child": core}, "plan_id")

    def bind(self, plan):
        self.plan = plan
        core = plan["child"]
        self.txid = "handoff-" + plan["plan_id"][:48]
        _require(plan == seal({"schema_version": PREFIX + "handoff/v1", **self.basis, "child": core}, "plan_id"),
                 "The original workspace, version or approval basis changed.")
        self.manager._validate_plan(core)
        if not self.leaving:
            _require(core["installation_id"] != self.basis["installation_id"]
                     and not self.repo.get("installation", core["installation_id"]), "A fresh installation ID is required.")
        _require(core["operation"] == ("uninstall" if self.leaving else "install-retained")
                 and core["after"]["target"] == str(self.target) and core["after"]["name"] == self.basis["name"]
                 and core["version"]["version_id"] == self.basis["version_id"] and not core["after"].get("native_snapshot")
                 and (core["installation_id"] == self.basis["installation_id"] if self.leaving
                      else self.accepts(core["operation"], self.target, core["steps"][0]["before"])),
                 "The lifecycle step is not the reviewed handoff.")
        self.recheck(core)

    def recheck(self, core):
        _require(core == self.plan["child"] and self.observe() == self.basis,
                 "The reviewed workspace basis changed.", path=str(self.target))
        tx = self.repo.get("transaction", self.txid)
        if tx:
            report = inspect_pointer(self.manager, tx["data"], self.target)
            _require(report["resolution"] == "needs_plan", report["next_step"], recovery=report)
        else:
            _require(_entry(self.stage_path())["kind"] == "missing", "Staging path is occupied.",
                     path=str(self.stage_path()))
        step = core["steps"][0]
        if self.early_denial and tx and tx["data"]["steps"][0]["state"] != "pending":
            _require(self.fenced, "Missing durable denial before pointer publication.")
        observed = _entry(self.target)
        moved = (tx and tx["data"]["steps"][0]["state"] in {"intent", "completed"}
                 and _matches(observed, step["after"]))
        _require(observed == step["before"] or moved, "The reviewed native entry changed.", path=str(self.target))
        if not self.leaving:
            _verify_package(self.native, self.choice)
            if self.exit_plan and moved:
                self._check_publication(observed)
            return
        owner = self.repo.get("native_publication", self.basis["installation_id"])
        if owner is None:
            if self.restoring:
                return  # observe already rechecked the existing original.
            _require(_entry(self.directory)["kind"] == "missing", "Native package destination occupied.", path=str(self.directory))
        else:
            _require(owner["data"]["transaction_id"] == self.txid and self.directory.resolve() == self.directory
                     and _identity(self.directory) == owner["data"]["identity"],
                     "Native package directory changed.", path=str(self.directory))
            if owner["data"]["ready"]:
                _verify_package(self.native, self.choice)

    def stage_path(self):
        return self.target.parent / (".skills-auditor-tx-" + self.txid + "-0")

    def record_stage(self, stage, *, created):
        """Bind the staged link before rename. Never adopt an existing same-text link."""
        if created:
            row = self.repo.get("workspace_return_pointer", self.txid)
            _require(not row or row["data"] == {"stage": str(stage), "pointer": None, "published": None},
                     "Cannot replace a recorded staging witness.", path=str(stage))
            self.repo.put("workspace_return_pointer", self.txid,
                          {"stage": str(stage), "pointer": _entry(stage), "published": None},
                          expected_revision=row["revision"] if row else 0)
        self.check_stage(stage)

    def check_stage(self, stage):
        witness = self.manager._get("workspace_return_pointer", self.txid)["data"]
        _require(witness["stage"] == str(stage) and witness["published"] is None
                 and witness["pointer"] and _entry(stage) == witness["pointer"]
                 and _matches(witness["pointer"], self.plan["child"]["steps"][0]["after"]),
                 "The staged handoff pointer changed.", path=str(stage))

    def _check_publication(self, observed):
        row = self.manager._get("workspace_return_pointer", self.txid)
        witness = row["data"]
        # A crash just after rename can precede publication readback. The
        # staged inode must now occupy the target and its staging name be gone.
        _require(not os.path.lexists(witness["stage"]) and observed["kind"] == "symlink"
                 and observed["link"] == witness["pointer"]["link"]
                 and observed["identity"][:2] == witness["pointer"]["identity"][:2]
                 and (witness["published"] is None or observed == witness["published"]),
                 "The handoff pointer changed after staging.", path=str(self.target))
        return row

    def record_publication(self):
        pointer = _entry(self.target)
        row = self._check_publication(pointer)
        self.repo.put("workspace_return_pointer", self.txid, dict(row["data"], published=pointer),
                      expected_revision=row["revision"])

    def stage(self, tx):
        # Distinguish a new exit interrupted before link recording from a
        # legacy exit that already published without this witness protocol.
        if tx["steps"][0]["state"] == "pending" and not self.repo.get("workspace_return_pointer", self.txid):
            self.repo.put("workspace_return_pointer", self.txid,
                          {"stage": str(self.stage_path()), "pointer": None, "published": None}, expected_revision=0)
        if not self.leaving:
            return
        owner = self.repo.get("native_publication", self.basis["installation_id"])
        if not owner:
            if not self.restoring:
                self.directory.mkdir(mode=0o700)
                fsync_directory(self.directory.parent)
            owner = self.repo.put("native_publication", self.basis["installation_id"],
                                  {"transaction_id": self.txid, "identity": _identity(self.directory),
                                   "ready": self.restoring, "witness_required": True})
        if self.restoring:
            _require(owner["data"]["ready"], "The original must never require staging.")
        elif not owner["data"]["ready"]:
            key = self.native["snapshot_tree_sha256"]
            materialize(Path(tx["plan"]["version"]["snapshot"]["path"]), self.directory, key, key)
            self.repo.put("native_publication", self.basis["installation_id"], dict(owner["data"], ready=True),
                          expected_revision=owner["revision"])
        _verify_package(self.native, self.choice)
        if self.early_denial and not self.fenced:
            self._deny_before_switch(tx)

    def commit(self, installation, receipt):
        # Called inside Manager._commit's SQLite transaction, after readback.
        _verify_package(self.native, self.choice)
        if self.exit_plan:
            self._check_publication(_entry(self.target))
        record = self.node._records(self.manager, self.name)[0]
        key = self.node._record_key(self.name, "codex", record["name"])
        ident = installation["installation_id"]
        if not self.leaving:
            self.repo.put("workspace_installation", key, dict(record, installation_id=ident),
                          expected_revision=self.repo.get("workspace_installation", key)["revision"])
        view = {} if self.leaving else {ident: {k: installation[k] for k in ("version_id", "generation", "target")}}
        self.repo.put("workspace_view", self.name, {"workspace": self.name, "installations": view},
                      expected_revision=self.repo.get("workspace_view", self.name)["revision"])
        self.repo.put("workspace_membership", self.name, {
            "state": "left" if self.leaving else "enrolled", "installation_id": ident,
            "plan_id": self.plan["plan_id"], "receipt_id": receipt["receipt_id"],
            **({"migration_choice": self.choice, "migration_transaction_id": self.migration["migration_transaction_id"]}
               if self.choice else {}),
            **({"managed_pointer": _entry(self.target)} if self.exit_plan else {}),
            "native_package": self.native, "native_pointer": _entry(self.target) if self.leaving else None},
            expected_revision=(self.repo.get("workspace_membership", self.name) or {}).get("revision", 0))


def run(service, name, action, *, plan=None, approval=None, mode="apply", checkpoint=None, choice=None, exit_plan=None):
    """Preview without initializing state. All effects enter the managed transaction."""
    node, _, _, _ = _resolve(service, name)
    locks = [service.registry.root / "coordinator", service.registry.root / "registry", node.root / "coordinator"]
    _require(mode != "inspect" or plan is not None, "Inspection requires the original plan.")
    with nullcontext() if mode == "inspect" else locked_paths(locks):
        manager = Manager(node.root / "managed", create=False)
        try:
            _require(exit_plan is None or (not plan and action == "re-enroll"), "Unexpected exit evidence.")
            if choice is not None:
                _require(plan is None and action == "leave" and choice in {"compare", "keep-current", "restore-original"},
                         "Unsupported migration review.")
                if choice == "compare":
                    return _Boundary(service, name, action, node, manager, choice=choice).comparison()
            if plan is not None:
                checked(plan, "plan_id", "handoff")
                choice = plan.get("migration_choice")
                exit_plan = plan.get("prior_exit")
                if exit_plan is not None:
                    checked(exit_plan, "plan_id", "handoff")
                    _require(action == "re-enroll" and choice == exit_plan.get("migration_choice")
                             and choice in ("keep-current", "restore-original"), "Unexpected migration evidence.")
                else:
                    _require(choice is None or (action == "leave" and choice in ("keep-current", "restore-original")),
                             "A migration needs an explicit choice.")
                txid = "handoff-" + plan["plan_id"][:48]
                saved = manager.repository.get("transaction", txid)
                if mode != "inspect":
                    _require(mode in {"apply", "resume"} and approval == plan["plan_id"], "Approve the exact handoff plan ID.")
                if saved and saved["data"]["state"] != "completed":
                    def validate():
                        boundary = _Boundary(service, name, action, node, manager, plan,
                                             "grant_transition" not in plan, choice, exit_plan)
                        boundary.bind(plan)
                        manager._preconditions(plan["child"], targets=False, source=False)

                    report = review(node, manager, name, plan, saved, validate)
                    if mode != "inspect":
                        _require(report["can_resume"], report["next_step"], recovery=report)
                else:
                    report = {"resolution": "historical_receipt" if saved else "not_started", "can_resume": False,
                              "next_step": "Verify current enrollment separately." if saved else "Review before applying."}
                if mode == "inspect":
                    return {"status": saved["data"]["state"] if saved else "not_started", "transaction_id": txid,
                            "steps": saved["data"]["steps"] if saved else [], "plan_id": plan["plan_id"],
                            "recovery": report, **({"valid": False} if report["resolution"] in
                                                 {"blocked", "inspection_required"} else {})}
                if saved and saved["data"]["state"] == "completed":
                    member = manager._get("workspace_membership", name)["data"]
                    inst = manager.get_installation(member["installation_id"])
                    _require(member["plan_id"] == approval and inst["last_transaction_id"] == txid,
                             "Historical receipt only. This enrollment was superseded.")
                    _require(node._workspace(name)["path_identity"] == plan["workspace_identity"]
                             and service.registry.identity() == plan["registry_digest"]
                             and _matches(_entry(inst["target"]), plan["child"]["steps"][0]["after"]),
                             "Only the historical receipt remains. The target or binding changed.")
                    if action == "leave":
                        _require(_entry(inst["target"]) == member["native_pointer"], "Native pointer changed.")
                        _require(member.get("migration_choice") == choice and member["native_package"] == plan["native_package"],
                                 "The recorded package changed.")
                        _verify_package(member["native_package"], choice)
                    else:
                        _require(inst["authorization"]["state"] == "valid", "The grant changed.")
                        verify_snapshot(plan["child"]["version"]["snapshot"])
                        if exit_plan:
                            from .migration_review import check_return
                            check_return(manager, member, inst, plan)
                    receipt = manager._get("receipt", member["receipt_id"])["data"]
                    _require(saved["data"]["plan"] == plan["child"] and receipt["transaction_id"] == txid
                             and receipt["receipt_id"] == saved["data"]["receipt_id"], "Receipt identity changed.")
                    return _result(plan, receipt)
                _require(mode != "resume" or saved, "No durable handoff to resume.")
            # An in-flight pre-fence journal retains its reviewed ordering.
            # An unstarted old preview requires fresh approval before early denial.
            legacy = bool(plan and saved and "grant_transition" not in plan and saved["data"]["plan"] == plan["child"])
            boundary = _Boundary(service, name, action, node, manager, plan, legacy, choice, exit_plan)
            if plan is None:
                plan = boundary.preview()
                boundary.bind(plan)
                return plan
            boundary.bind(plan)
            core = plan["child"]
            if mode == "resume":
                receipt = manager.recover(txid, mode="resume", approve_plan_id=core["plan_id"], checkpoint=checkpoint)
            else:
                receipt = manager.apply(core, approve_plan_id=core["plan_id"], transaction_id=txid, checkpoint=checkpoint)
            return _result(plan, receipt)
        finally:
            manager.repository.close()


def _result(plan, receipt):
    migration = {}
    if plan.get("migration_choice"):
        migration = {"migration_choice": plan["migration_choice"], "native_entry": plan["native_entry"],
                     "native_source_sha256": plan["native_package"]["source_tree_sha256"],
                     "migration_receipt_id": plan.get("prior_exit", plan)["migration"]["migration_receipt_id"]}
        if plan.get("prior_exit"):
            migration.update(managed_entry=plan["managed_entry"], version_id=plan["version_id"],
                             exit_plan_id=plan["prior_exit"]["plan_id"])
    return {"status": "completed", "action": plan["action"], "plan_id": plan["plan_id"], **migration,
            "workspace": plan["workspace"], "receipt": receipt}

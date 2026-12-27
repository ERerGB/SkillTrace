import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from skills_auditor.features import CROSS_ENVIRONMENT_INVENTORY
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace.common import PREFIX
from skills_auditor.workspace.inventory import inventory, collect, records, unmanaged
from skills_auditor.workspace.service import WorkspaceService


class ReadOnlyInventoryTests(unittest.TestCase):
    def test_two_nodes_distinct_versions_unknown_local_and_scope(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            home = root / "home"; home.mkdir()
            with patch("pathlib.Path.home", return_value=home), patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex")):
                service = WorkspaceService(root / "control")
                key = "00000000-0000-0000-0000-000000000001"
                targets = {}
                for i, name in enumerate(("a", "b"), 1):
                    project = root / ("project-" + name); project.mkdir()
                    folder = root / ("source-" + name) / "review"; folder.mkdir(parents=True)
                    (folder / "SKILL.md").write_text("---\nname: review\ndescription: synthetic\n---\nRead [template](template.md)\n")
                    (folder / "template.md").write_text("policy " + str(i))
                    service.registry.put("environments", name, dict(provider="local", generation="one", state_dir=str(root / ("node-" + name))))
                    service.registry.put("sources", name, dict(kind="local", root=str(folder.parent), include=["review"], entries={"review": "review"}, platforms=["codex"]))
                    decl = project / "declaration.json"
                    decl.write_text(json.dumps(dict(schema_version=PREFIX+"declaration/v1", baseline=[name], skill_ids={"review": key}, platforms=["codex"])))
                    service.register(name, name, project, decl)
                    plan = service.plan([name])
                    self.assertEqual(service.apply(plan, approve_plan_id=plan["plan_id"])["status"], "completed")
                    targets[name] = project / ".agents/skills"
                extra = targets["a"] / "unregistered"; extra.mkdir()
                (extra / "SKILL.md").write_text("---\nname: review\ndescription: independently owned\n---\n")
                secret = root / "outside"; secret.mkdir()
                (secret / "SKILL.md").write_text("---\nname: should-not-be-read\n---\n")
                (targets["a"] / "outside").symlink_to(secret)
                scope = {"projects": {"a": {}, "b": {}}}
                def snapshot():
                    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file() and not p.is_symlink()}
                before = snapshot()
                with patch.dict(os.environ, {CROSS_ENVIRONMENT_INVENTORY.environment: "0"}):
                    with self.assertRaises(LifecycleError) as denied:
                        inventory(service, scope)
                    self.assertEqual(denied.exception.code, "feature_disabled")
                    from skills_auditor.workspace.node import Node
                    with self.assertRaises(LifecycleError) as target_denied:
                        Node(root/"node-a").dispatch({"method":"inventory","environment":"a","generation":"one","workspace":"a","path":str(root/"project-a"),"ignore":[]})
                    self.assertEqual(target_denied.exception.code,"feature_disabled")
                with patch.dict(os.environ, {CROSS_ENVIRONMENT_INVENTORY.environment: "1"}):
                    result = inventory(service, scope)
                    self.assertEqual(result["status"], "observed", result)
                    self.assertEqual(list(result["skills"]), [key])
                    self.assertEqual(len(result["skills"][key]), 2)
                    self.assertEqual(len({r["source_tree_sha256"] for r in result["skills"][key]}), 2)
                    self.assertEqual(result["summary"]["unconfirmed_entries"], 2)
                    self.assertNotIn("should-not-be-read", json.dumps(result))
                    excluded = inventory(service, {"projects": {"a": {"ignore": [".agents/skills/unregistered"]}, "b": {}}})
                    self.assertEqual(excluded["summary"]["unconfirmed_entries"], 1)
                    counts = inventory(service, scope, counts=True)
                    self.assertNotIn("projects", counts)
                    self.assertNotIn("skills", counts)
                    self.assertNotIn(str(root), json.dumps(counts))
                    with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock) as native:
                        native.side_effect = [[{"path": str(targets[n] / "review/SKILL.md"), "enabled": True}] for n in ("a", "b")]
                        observed = inventory(service, scope, native=True)
                    self.assertEqual(observed["status"], "observed", observed)
                    self.assertEqual(native.await_count, 2)
                    with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock) as native:
                        blocked_native = inventory(service, {"projects": {"a": {"ignore": [".agents/skills/unregistered"]}}}, native=True)
                        native.assert_not_awaited()
                    self.assertEqual(blocked_native["status"], "partial")
                    self.assertEqual(blocked_native["projects"]["a"]["native_status"], "scope_not_supported")
                    self.assertTrue(all(any(r["native"] == "enabled" for r in v["entries"]) for v in observed["projects"].values()))
                    with self.assertRaises(LifecycleError):
                        inventory(service, {"projects": {"a": {"ignore": ["../outside"]}}})
                    from skills_auditor.workspace.providers import provider as real_provider
                    def selective_provider(name, config):
                        if name == "b":
                            raise LifecycleError("workspace_unreachable", "synthetic failure")
                        return real_provider(name, config)
                    with patch("skills_auditor.workspace.inventory.provider", side_effect=selective_provider):
                        partial = inventory(service, scope)
                    self.assertEqual(partial["status"], "partial")
                    self.assertEqual(partial["projects"]["b"]["status"], "unknown")
                    self.assertEqual(partial["projects"]["b"]["observed_at"], None)
                    self.assertEqual(len(partial["skills"][key]), 1)
                    for bad in ({"projects": {}}, {"projects": {"unknown": {}}},
                                {"projects": {"a": {"ignore": "not a list"}}}):
                        with self.assertRaises(LifecycleError):
                            inventory(service, bad)
                    # An invalid or contradictory native list cannot become positive evidence.
                    native_path = str(targets["a"] / "review/SKILL.md")
                    for native_rows in ([{"path": "relative/SKILL.md", "enabled": True}],
                                        [{"path": native_path, "enabled": True}, {"path": native_path, "enabled": False}]):
                        with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock, return_value=native_rows):
                            invalid_native = inventory(service, {"projects": {"a": {}}}, native=True)
                        self.assertEqual(invalid_native["status"], "partial")
                        self.assertEqual(invalid_native["projects"]["a"]["native_status"], "unknown")
                    with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock,
                               return_value=[{"path": native_path, "enabled": False}]):
                        disabled = inventory(service, {"projects": {"a": {}}}, native=True)
                    self.assertIn("disabled", [r["native"] for r in disabled["projects"]["a"]["entries"]])
                    # Real Codex can expose the immutable source path rather than
                    # the logical entry. Keep the evidence weaker and distinct.
                    physical = str((targets["a"] / "review").resolve() / "SKILL.md")
                    for enabled in (True, False):
                        with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock,
                                   return_value=[{"path": physical, "enabled": enabled}]):
                            resolved = inventory(service, {"projects": {"a": {}}}, native=True)
                        self.assertEqual(resolved["skills"][key][0]["native"],
                            ("enabled" if enabled else "disabled") + "_recorded_source_path")
                        self.assertEqual(next(r for r in resolved["projects"]["a"]["entries"] if r["skill_id"] is None)["native"],
                                         "not_listed_exact_path")
                    ignored_managed = inventory(service, {"projects": {"a": {"ignore": [".agents/skills/review"]}}})
                    self.assertEqual(ignored_managed["summary"]["confirmed_identities"], 0)
                    with patch("skills_auditor.workspace.inventory.MAX_TOTAL_ENTRIES", 1):
                        with self.assertRaisesRegex(LifecycleError, "Aggregate inventory"):
                            inventory(service, scope)
                    with patch("skills_auditor.workspace.inventory.MAX_ENTRIES", 0):
                        too_many = inventory(service, scope)
                    self.assertEqual(too_many["summary"]["unknown_projects"], 2)
                    bad_provider = MagicMock()
                    bad_provider.call.return_value = {"environment": "wrong", "workspace": "a", "entries": []}
                    with patch("skills_auditor.workspace.inventory.provider", return_value=bad_provider):
                        self.assertEqual(inventory(service, {"projects": {"a": {}}})["status"], "partial")
                    captured = service.registry.read()
                    with patch.object(service.registry, "read", side_effect=[captured, {**captured, "revision": -1}]):
                        with self.assertRaisesRegex(LifecycleError, "Controller selection changed"):
                            inventory(service, {"projects": {"a": {}}})
                    node = Node(root/"node-a")
                    request = {"environment":"a","generation":"one","workspace":"a","path":str(root/"project-a"),"ignore":[]}
                    for invalid in ({**request, "path": str(root/"project-b")}, {**request, "native": "yes"}):
                        with self.assertRaises(LifecycleError):
                            collect(node, invalid)
                    with patch("skills_auditor.workspace.inventory.records", side_effect=[[], [{"pointer":"diverged"}]]):
                        with self.assertRaisesRegex(LifecycleError, "Managed records changed"):
                            collect(node, request)
                    target = targets["b"] / "review"
                    link = os.readlink(target)
                    try:
                        target.unlink()
                        missing = inventory(service, scope)
                        row = next(r for r in missing["skills"][key] if r["workspace"] == "b")
                        self.assertEqual(row["pointer"], "missing")
                        self.assertEqual(len(missing["skills"][key]), 2)
                        target.symlink_to(secret)
                        divergent = inventory(service, scope)
                        row = next(r for r in divergent["skills"][key] if r["workspace"] == "b")
                        self.assertEqual(row["pointer"], "diverged")
                        self.assertEqual(len(divergent["skills"][key]), 2)
                        with patch("skills_auditor.workspace.directory._codex_entries", new_callable=AsyncMock,
                                   return_value=[{"path": str(Path(link) / "SKILL.md"), "enabled": True}]):
                            divergent_native = inventory(service, {"projects": {"b": {}}}, native=True)
                        self.assertEqual(divergent_native["skills"][key][0]["native"], "not_listed_exact_path")
                        self.assertNotIn("should-not-be-read", json.dumps(divergent))
                    finally:
                        if target.is_symlink():
                            target.unlink()
                        target.symlink_to(link)
                self.assertEqual(before, snapshot())
                # Existing installations retain their original receipt UUID when
                # a later workspace UUID is recorded (as in native 0.14/0.15
                # user state). Do not rewrite either ID to compare versions.
                from skills_auditor.lifecycle.engine import Manager
                from skills_auditor.workspace.common import digest
                portable = "00000000-0000-0000-0000-000000000099"
                for n in ("a", "b"):
                    manager = Manager(root/("node-"+n)/"managed",create=False)
                    try:
                        slot = digest([n,"review"])
                        previous = manager.repository.get("workspace_skill_uuid",slot)
                        manager.repository.put("workspace_skill_uuid",slot,{"skill_id":portable},
                                               expected_revision=previous["revision"])
                    finally:
                        manager.repository.close()
                legacy_before = snapshot()
                with patch.dict(os.environ, {CROSS_ENVIRONMENT_INVENTORY.environment: "1"}):
                    legacy = inventory(service,scope)
                    self.assertEqual(list(legacy["skills"]),[portable])
                    self.assertEqual(len(legacy["skills"][portable]),2)
                    for row in legacy["skills"][portable]:
                        self.assertEqual(row["recorded_installation_skill_id"],key)
                        self.assertEqual(row["identity_basis"],"workspace_uuid_mapping_with_completed_receipt")
                        self.assertEqual(row["pointer"],"recorded_target")
                    self.assertEqual(legacy_before,snapshot())
                # A malformed portable binding is not a confirmed cross-project
                # identity, but must not turn normal receipt/pointer evidence into
                # a false divergence.
                manager=Manager(root/"node-a"/"managed",create=False)
                try:
                    slot=digest(["a","review"])
                    previous=manager.repository.get("workspace_skill_uuid",slot)
                    manager.repository.put("workspace_skill_uuid",slot,{"skill_id":"invalid"},
                                           expected_revision=previous["revision"])
                finally:
                    manager.repository.close()
                with patch.dict(os.environ, {CROSS_ENVIRONMENT_INVENTORY.environment: "1"}):
                    local_receipt=inventory(service,{"projects":{"a":{}}})
                    row=next(row for row in local_receipt["projects"]["a"]["entries"] if row.get("recorded_installation_skill_id"))
                    self.assertIsNone(row["skill_id"])
                    self.assertEqual(row["identity_basis"],"receipt_without_portable_mapping")
                    self.assertEqual(row["pointer"],"recorded_target")
                    self.assertIsNotNone(row["recorded_version_id"])

    def test_scan_boundaries_and_records_do_not_infer_identity(self):
        from skills_auditor.workspace.inventory import ignore_paths
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            folder = root / "skills"; folder.mkdir()
            self.assertEqual(unmanaged(folder, "codex", [folder], set()), [])
            self.assertEqual(unmanaged(root/"missing", "codex", [], set()), [])
            with patch("skills_auditor.workspace.inventory.MAX_DIRS", 0):
                with self.assertRaisesRegex(LifecycleError, "directory/entry limit"):
                    unmanaged(folder, "codex", [], set())
            for name in ("one", "two", "three"):
                sub=folder/name;sub.mkdir()
                (sub/"SKILL.md").write_text("unregistered")
            with patch("skills_auditor.workspace.inventory.MAX_ENTRIES", 2):
                with self.assertRaisesRegex(LifecycleError, "Too many directory entries"):
                    unmanaged(folder, "codex", [], set())
            rows = unmanaged(folder, "codex", [], set())
            self.assertEqual({row["name"] for row in rows}, {"one","two","three"})
            self.assertTrue(all(row["skill_id"] is None for row in rows))
            node, manager = MagicMock(), MagicMock()
            target = folder/"one"
            node._records.return_value = [{"installation_id":"fixture","platform":"codex","name":"one"}]
            install={"installation_id":"fixture","state":"inactive","target":str(target),"version_id":"v1","skill_id":"unconfirmed"}
            manager.get_installation.return_value = install
            workspace={"roots":{"codex":str(folder)}}
            self.assertEqual(records(node,"demo",workspace,manager,[]),[])
            install["state"]="active"
            manager.repository.get.return_value=None
            self.assertEqual(records(node,"demo",workspace,manager,[target]),[])
            row,=records(node,"demo",workspace,manager,[])
            self.assertIsNone(row["skill_id"])
            self.assertEqual(row["identity_basis"],"unconfirmed")
            self.assertEqual(row["pointer"],"unknown")
            with patch("pathlib.Path.exists", side_effect=OSError("unreadable")):
                row,=records(node,"demo",workspace,manager,[])
            self.assertEqual(row["pointer"],"unknown")

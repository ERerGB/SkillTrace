import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from skills_auditor.features import CROSS_ENVIRONMENT_INVENTORY
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace.common import PREFIX
from skills_auditor.workspace.inventory import inventory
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
                        self.assertNotIn("should-not-be-read", json.dumps(divergent))
                    finally:
                        if target.is_symlink():
                            target.unlink()
                        target.symlink_to(link)
                self.assertEqual(before, snapshot())

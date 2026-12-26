"""Exercise the existing workspace controller across a return to identical bytes."""

import os
from pathlib import Path

from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from tests.test_workspace_service import WorkspaceFixture


class WorkspaceEvolutionBasis(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.write_declaration(self.one, platforms=["codex"])
        self.write_declaration(self.two, platforms=["codex"])
        self.assertEqual(self.apply(self.service.plan())["status"], "completed")
        self.entry = self.one / ".agents/skills/alpha"
        self.sibling = self.two / ".agents/skills/alpha"
        self.initial = self.entry.resolve()
        self.assertEqual(self.initial, self.sibling.resolve())
        self.notes = self.one / "notes"
        self.notes.write_text("personal edits")
        self.node = Path(self.environment["state_dir"])

    def records(self):
        manager = Manager(self.node / "managed", create=False)
        try:
            return {kind: manager.repository.list(kind) for kind in (
                "installation", "workspace_installation", "workspace_skill_uuid",
                "version", "grant", "authorization", "receipt", "transaction")}
        finally:
            manager.repository.close()

    def test_preview_does_not_grant_authority_or_activate_staged_bytes(self):
        before = self.records()
        registry = self.registry.read()
        (self.source / "helper").write_text("S2")
        preview = self.service.plan(["one"], preview=True)
        self.assertEqual(preview["targets"][0]["status"], "planned")
        self.assertNotIn("plan_id", preview)
        self.assertNotIn("plan_id", preview["targets"][0]["plan"])
        self.assertEqual(self.records(), before)
        self.assertEqual(self.registry.read(), registry)
        self.assertEqual(self.initial, self.entry.resolve())
        self.assertEqual(self.initial, self.sibling.resolve())
        self.assertEqual(self.notes.read_text(), "personal edits")

    def test_workspace_disable_and_enable_fence_prior_update(self):
        original = self.one.stat().st_ino
        (self.source / "helper").write_text("S2")
        previous = self.service.plan(["one"])
        (self.source / "helper").write_text("H1")
        self.write_declaration(self.one, platforms=["codex"], overrides={"alpha": None})
        self.assertEqual(self.apply(self.service.plan(["one"]))["status"], "completed")
        self.assertFalse(os.path.lexists(self.entry))
        disabled = self.records()
        with self.assertRaises(LifecycleError) as error:
            self.apply(previous)
        self.assertEqual(error.exception.code, "workspace_stale")
        with self.assertRaises(LifecycleError) as error:
            self.service.recover(previous, mode="resume", approve_plan_id=previous["plan_id"])
        self.assertEqual(error.exception.code, "workspace_stale")
        self.assertEqual(self.records(), disabled)
        self.assertFalse(os.path.lexists(self.entry))
        self.assertEqual(self.initial, self.sibling.resolve())
        # Restoring the original registration's full platform set is explicit.
        # A narrower selection belongs to the deployment declaration.
        self.write_declaration(self.one)
        self.service.register("one", "local", self.one, self.one / "skills-auditor.workspace.json")
        self.write_declaration(self.one, platforms=["codex"])
        self.assertEqual(self.apply(self.service.plan(["one"]))["status"], "completed")
        self.assertEqual(self.initial, self.entry.resolve())
        self.assertEqual(original, self.one.stat().st_ino)
        (self.source / "helper").write_text("S2")
        before = self.records()
        registry = self.registry.read()
        self.assertEqual(self.service.registry.identity(), previous["registry_digest"])
        result = self.apply(previous)
        self.assertEqual(result["targets"][0]["code"], "workspace_stale")
        self.assertEqual(result["targets"][0]["status"], "failed")
        recovery = self.service.recover(previous, mode="resume", approve_plan_id=previous["plan_id"])
        self.assertEqual(recovery["status"], "partial")
        self.assertEqual(recovery["observations"][0]["status"], "unknown")
        self.assertEqual(recovery["observations"][0]["code"], "workspace_stale")
        self.assertEqual(self.records(), before)
        self.assertEqual(self.registry.read(), registry)
        self.assertEqual(self.initial, self.entry.resolve())
        self.assertEqual(self.apply(self.service.plan(["one"]))["status"], "completed")
        self.assertEqual((self.entry.resolve().parents[1] / "helper").read_text(), "S2")
        self.assertEqual(self.initial, self.sibling.resolve())
        self.assertEqual((self.initial.parents[1] / "helper").read_text(), "H1")
        self.assertEqual(self.notes.read_text(), "personal edits")

    def test_registration_rejects_rebinding_a_registered_name(self):
        registry = self.registry.read()
        with self.assertRaises(LifecycleError) as error:
            self.service.register("one", "local", self.two, self.two / "skills-auditor.workspace.json")
        self.assertEqual(error.exception.code, "workspace_registration")
        self.assertEqual(self.registry.read(), registry)
        self.assertEqual(self.initial, self.entry.resolve())
        self.assertEqual(self.initial, self.sibling.resolve())

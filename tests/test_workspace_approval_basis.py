"""Exercise the single-registration exception through the real controller."""
from unittest.mock import patch

from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.locking import locked_paths
from tests.test_workspace_service import WorkspaceFixture


class DeploymentBasis(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.plan = self.service.plan(["one"])
        self.extra = dict(self.environment, state_dir=str(self.root / "independent"))
        self.entry = self.one / ".agents/skills/alpha"

    def register_extra(self, **changes):
        self.registry.put("environments", "other", dict(self.extra, **changes))

    def reject(self, code="workspace_stale"):
        with self.assertRaises(LifecycleError) as caught:
            self.apply(self.plan)
        self.assertEqual(caught.exception.code, code)
        self.assertFalse(self.entry.is_symlink())
        self.assertFalse((self.registry.root / "transactions" / (self.plan["plan_id"] + ".json")).exists())

    def test_single_registration_preserves_approval_and_resume(self):
        self.register_extra()
        with self.assertRaises(LifecycleError) as caught:
            self.service.apply(self.plan, approve_plan_id="wrong")
        self.assertEqual(caught.exception.code, "workspace_approval")
        self.assertEqual(self.apply(self.plan)["status"], "completed")
        self.assertEqual(self.service.recover(self.plan, mode="resume",
                         approve_plan_id=self.plan["plan_id"])["status"], "completed")
        self.assertTrue(self.entry.is_symlink())
        self.assertFalse((self.root / "independent").exists())

    def test_aba_and_multiple_changes_require_replanning(self):
        self.registry.put("environments", "local", dict(self.environment, generation="changed"))
        self.registry.put("environments", "local", self.environment)
        self.register_extra()
        self.reject()

    def test_source_owner_is_a_dependency_even_when_not_a_target(self):
        self.register_extra()
        project = self.root / "author"
        project.mkdir()
        self.write_declaration(project)
        self.service.register("author", "other", project, project / "skills-auditor.workspace.json")
        self.registry.put("sources", "shared", dict(self.binding, environment="other"))
        self.plan = self.service.plan(["one"])
        self.register_extra(generation="changed")
        self.reject()

    def test_alias_of_existing_state_is_not_independent(self):
        alias = self.root / "alias"
        alias.symlink_to(self.environment["state_dir"])
        self.register_extra(state_dir=str(alias))
        self.reject()

    def test_unknown_transport_does_not_expand_scope(self):
        self.register_extra(provider="ssh", connection="unused")
        self.reject()

    def test_capture_cannot_replace_the_reviewed_binding_before_dispatch(self):
        capture = self.service._capture

        def change(binding, state):
            packet = capture(binding, state)
            self.registry.put("environments", "local", dict(self.environment, generation="changed"))
            return packet

        with patch.object(self.service, "_capture", side_effect=change):
            self.reject()

    def test_registry_lock_is_required_before_journaling(self):
        with locked_paths([self.registry.root / "registry"]):
            self.reject("lock_contended")

    def test_stale_source_still_rejected_after_addition(self):
        self.register_extra()
        (self.source / "helper").write_text("different")
        self.reject()

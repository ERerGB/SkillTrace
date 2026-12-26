"""Exercise the single-registration exception through the real controller."""
from unittest.mock import patch

from skills_auditor.lifecycle.common import LifecycleError, atomic_json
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

    def test_uninitialized_leaf_under_workspace_alias_is_not_independent(self):
        alias = self.root / "link"
        alias.symlink_to(self.one)
        self.register_extra(state_dir=str(alias / "new-state"))
        self.reject()

    def test_preexisting_state_requires_review(self):
        (self.root / "independent").mkdir()
        self.register_extra()
        self.reject()

    def test_unknown_parent_requires_review(self):
        self.register_extra(state_dir=str(self.root / "missing" / "state"))
        self.reject()

    def test_new_environment_cannot_resolve_a_dangling_source_binding(self):
        # Registry.put already rejects a missing owner. Model a damaged
        # persisted registry instead of relying on that earlier guard.
        state = self.registry.read()
        state["sources"]["unused"] = dict(self.binding, environment="other")
        atomic_json(self.registry.path, state)
        self.plan = self.service.plan(["one"])
        self.register_extra()
        self.reject()

    def test_only_one_registration_allowed(self):
        self.register_extra()
        self.registry.put("environments", "third", dict(self.extra, state_dir=str(self.root / "third")))
        self.reject()

    def test_unknown_plan_fields_and_other_operations_require_exact_digest(self):
        self.register_extra()
        state = self.registry.read()
        for change in ({"operation": "restore"}, {"future_dependency": "other"}):
            self.assertFalse(self.registry.matches_deployment(state, dict(self.plan, **change)))

    def test_resume_rechecks_related_bindings_before_dispatch(self):
        self.assertEqual(self.apply(self.plan)["status"], "completed")
        self.register_extra()
        self.registry.put("environments", "local", dict(self.environment, generation="changed"))
        with self.assertRaises(LifecycleError) as caught:
            self.service.recover(self.plan, mode="resume", approve_plan_id=self.plan["plan_id"])
        self.assertEqual(caught.exception.code, "workspace_stale")
        self.assertTrue(self.entry.is_symlink())

    def test_previously_idle_environment_is_still_bound(self):
        self.register_extra()
        self.plan = self.service.plan(["one"])
        self.register_extra(generation="changed")
        self.reject()

    def test_new_state_appearing_during_capture_fences_the_exception(self):
        self.register_extra()
        capture = self.service._capture

        def initialize(binding, state):
            packet = capture(binding, state)
            (self.root / "independent").mkdir()
            return packet

        with patch.object(self.service, "_capture", side_effect=initialize):
            self.reject()

    def test_changed_declaration_during_capture_blocks_before_journaling(self):
        capture = self.service._capture

        def change(binding, state):
            packet = capture(binding, state)
            self.write_declaration(self.one, overrides={"alpha": None})
            return packet

        with patch.object(self.service, "_capture", side_effect=change):
            self.reject()

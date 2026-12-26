"""Native occupancy is an approval dependency even with an unchanged registry."""
from unittest.mock import patch

from skills_auditor.lifecycle.engine import Manager
from tests.test_workspace_service import WorkspaceFixture


class OccupancyAtPublication(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.write_declaration(self.one, platforms=["codex"])
        self.plan = self.service.plan(["one"])
        self.registry.put("environments", "unused", dict(self.environment, state_dir=str(self.root / "unused")))
        self.target = self.one / ".agents/skills/alpha"
        self.sibling = self.two / ".agents/skills/alpha"
        self.sibling.mkdir()
        (self.sibling / "SKILL.md").write_text("user owned")

    def test_same_name_outside_scope_does_not_claim_the_selected_path(self):
        self.assertEqual(self.apply(self.plan)["status"], "completed")
        self.assertTrue(self.target.is_symlink())
        self.assertEqual((self.sibling / "SKILL.md").read_text(), "user owned")

    def test_late_occupant_blocks_effect_and_resume_despite_unchanged_selected_rows(self):
        registry = self.registry.read()
        execute = Manager._execute

        def inject(manager, tx, checkpoint, **options):
            def at_stage(label, value):
                if label == "step:0:staged":
                    self.target.mkdir()
                    (self.target / "SKILL.md").write_text("new native owner")
            return execute(manager, tx, at_stage, **options)

        with patch.object(Manager, "_execute", inject):
            result = self.apply(self.plan)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["targets"][0]["code"], "transaction_failed")
        self.assertEqual(result["targets"][0]["details"]["primary"]["code"], "recovery_conflict")
        # A predicate checking only the previously selected rows would still
        # pass here. The writer must also validate the reviewed empty slot.
        self.assertEqual(self.registry.read(), registry)
        self.assertTrue(self.registry.matches_deployment(registry, self.plan))
        self.assertEqual(self.service.recover(self.plan, mode="resume",
                         approve_plan_id=self.plan["plan_id"])["status"], "partial")
        manager = Manager(self.root / "node/managed", create=False)
        self.addCleanup(manager.repository.close)
        for kind in ("installation", "receipt", "grant", "workspace_installation"):
            self.assertEqual(manager.repository.list(kind), [])
        self.assertEqual(self.registry.read(), registry)
        self.assertFalse(self.target.is_symlink())
        self.assertEqual((self.target / "SKILL.md").read_text(), "new native owner")
        self.assertEqual((self.sibling / "SKILL.md").read_text(), "user owned")

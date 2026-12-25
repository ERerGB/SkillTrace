"""Exercise real integration, migration and updates before comparing exit options."""
from pathlib import Path
import shutil

from skills_auditor.integration import IntegrationSpec, IntegrationTarget, apply_integration_plan, build_integration_plan
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from tests.test_workspace_service import WorkspaceFixture


class MigratedExit(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.project = self.root / "native"
        self.project.mkdir()
        self.write_declaration(self.project, platforms=["codex"])
        self.service.register("native", "local", self.project, self.project / "skills-auditor.workspace.json")
        self.target = self.project / ".agents/skills/alpha"
        (self.source / "helper").chmod(0o750)
        spec = IntegrationSpec(project_root=self.project, sources=(self.source / "skills",),
                               targets=(IntegrationTarget("codex", root=self.target.parent),))
        self.proof, _ = apply_integration_plan(build_integration_plan(spec))
        self.original = self.target.resolve()
        migration = self.service.plan(["native"], legacy_receipts={"local": [self.proof]})
        self.assertEqual(migration["targets"][0]["plan"]["actions"][0]["action"], "migrate")
        self.assertEqual(self.apply(migration)["status"], "completed")
        self.owner = self.root / "node/managed"
        self.personal = self.target.parent / "personal"
        self.personal.mkdir()
        (self.personal / "SKILL.md").write_text("---\nname: personal\ndescription: Mine\n---\nEdited")

    def update(self):
        updated = self.root / "updated"
        shutil.copytree(self.source, updated)
        (updated / "helper").write_text("H2")
        self.registry.put("sources", "shared", dict(self.binding, root=str(updated)))
        self.assertEqual(self.apply(self.service.plan(["native"]))["status"], "completed")
        (updated / "helper").write_text("H3")

    def review(self):
        return self.service.handoff("native", "leave", choice="compare")

    def state(self):
        manager = Manager(self.owner, create=False)
        try:
            rows = {key: manager.repository.list(key) for key in
                    ("installation", "grant", "authorization", "version", "receipt", "workspace_view",
                     "workspace_membership", "native_publication", "workspace_installation", "transaction",
                     "verification", "verification-run")}
        finally:
            manager.repository.close()
        return (rows, self.registry.read(), self.target.lstat().st_ino, self.target.resolve(),
                (self.personal / "SKILL.md").read_bytes())

    def test_complete_comparison_cannot_be_approved(self):
        initial = self.review()
        self.assertEqual(initial["changed_paths"], [])
        self.update()
        before = self.state()
        review = self.review()
        self.assertEqual(review["status"], "review")
        self.assertIsNone(review["selected"])
        self.assertNotIn("plan_id", review)
        self.assertEqual(review["original"]["status"], "verified")
        self.assertEqual(review["original"]["observed"]["files"]["helper"]["mode"], "0750")
        self.assertEqual(review["active"]["files"]["helper"]["mode"], "0550")
        self.assertEqual(review["changed_paths"], ["helper"])
        self.assertEqual(review["options"]["restore-original"]["link"], str(self.original))
        self.assertEqual(review["integration_receipt_id"], self.proof["receipt_id"])
        self.assertEqual(Path(review["active"]["path"], "helper").read_text(), "H2")
        self.assertEqual(Path(review["original"]["path"], "helper").read_text(), "H1")
        with self.assertRaises(LifecycleError):
            self.service.apply(review, approve_plan_id="not-a-plan")
        with self.assertRaises(LifecycleError):
            self.service.handoff("native", "leave")
        self.assertEqual(self.state(), before)

    def test_original_edits_mode_change_or_missing_block_without_repair(self):
        self.update()
        original = self.source / "helper"
        for change in ("mode", "edit", "missing", "redirected"):
            with self.subTest(change=change):
                if change == "mode":
                    original.chmod(0o740)
                elif change == "edit":
                    original.chmod(0o750)
                    original.write_text("user edit")
                elif change == "missing":
                    self.source.rename(self.root / "backup")
                else:
                    self.source.symlink_to(self.root / "backup")
                before = self.state()
                review = self.review()
                self.assertEqual(review["status"], "blocked")
                self.assertEqual(review["original"]["status"], "changed" if change in {"mode", "edit"} else change)
                self.assertEqual(self.state(), before)
        self.assertEqual(original.read_text(), "user edit")

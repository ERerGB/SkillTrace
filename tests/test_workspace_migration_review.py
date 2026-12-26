"""Exercise real integration, migration and updates before comparing exit options."""
from pathlib import Path
import shutil

from skills_auditor.integration import IntegrationSpec, IntegrationTarget, apply_integration_plan, build_integration_plan
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.lifecycle.pending import list_pending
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
                     "workspace_membership", "native_publication", "workspace_return_pointer", "workspace_installation", "transaction",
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

    def choose(self, choice):
        return self.service.handoff("native", "leave", choice=choice)

    def exercise_choice(self, choice, expected, mode):
        self.update()
        before = self.state()
        review = self.review()
        plan = self.choose(choice)
        other = self.choose("keep-current" if choice == "restore-original" else "restore-original")
        self.assertEqual(plan["native_entry"], review["options"][choice]["link"])
        self.assertNotEqual(plan["plan_id"], other["plan_id"])
        with self.assertRaises(LifecycleError):
            self.service.apply(plan, approve_plan_id=other["plan_id"])
        self.assertEqual(before, self.state())
        result = self.apply(plan)
        self.assertEqual(result["migration_choice"], choice)
        self.assertEqual(result, self.apply(plan))
        self.assertEqual(result, self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"]))
        self.assertEqual(self.target.resolve(), Path(plan["native_entry"]))
        self.assertEqual(self.target.resolve() == self.original, expected == "H1")
        helper = self.target / "../../helper"
        self.assertEqual(helper.read_text(), expected)
        self.assertEqual(helper.stat().st_mode & 0o777, mode)
        self.assertEqual((self.source / "helper").read_text(), "H1")
        self.assertEqual((self.source / "helper").stat().st_mode & 0o777, 0o750)
        with self.assertRaises(LifecycleError):
            self.apply(other)
        with self.assertRaises(LifecycleError):
            self.service.handoff("native", "re-enroll")
        after = self.state()
        self.assertEqual(before[0]["version"], after[0]["version"])
        self.assertEqual(before[0]["grant"], after[0]["grant"])
        self.assertEqual(before[-1], after[-1])
        self.assertEqual(before[1], after[1])

    def test_restore_only_relinks_the_verified_original(self):
        self.exercise_choice("restore-original", "H1", 0o750)
        self.assertFalse(list((self.project / ".agents").glob("native-*")))

    def test_keep_only_copies_active_version(self):
        self.exercise_choice("keep-current", "H2", 0o550)

    def test_approval_invalidated_by_original_edits_or_replacement(self):
        self.update()
        plans = [self.choose(option) for option in ("restore-original", "keep-current")]
        backup = self.root / "backup"
        self.source.rename(backup)
        shutil.copytree(backup, self.source)
        for change in ("replacement", "mode", "bytes"):
            if change == "mode":
                self.source.rename(self.root / "replacement")
                backup.rename(self.source)
                (self.source / "helper").chmod(0o700)
            if change == "bytes":
                (self.source / "helper").chmod(0o750)
                (self.source / "helper").write_text("user edit")
            before = self.state()
            for plan in plans:
                with self.assertRaises(LifecycleError):
                    self.apply(plan)
                if change != "replacement":
                    with self.assertRaises(LifecycleError):
                        self.choose(plan["migration_choice"])
            self.assertEqual(before, self.state())

    def test_edit_after_original_switch_blocks_recovery_and_preserves_edit(self):
        from skills_auditor.workspace import handoff
        self.update()
        plan = self.choose("restore-original")

        def interrupt(label, transaction):
            if label == "step:0:effect":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "native", "leave", plan=plan, approval=plan["plan_id"], checkpoint=interrupt)
        self.assertEqual(self.target.resolve(), self.original)
        (self.source / "helper").write_text("my edit")
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(before, self.state())
        self.assertEqual((self.target / "../../helper").read_text(), "my edit")

    def test_late_conflict_blocks_both_choices(self):
        choices = [self.choose(option) for option in ("restore-original", "keep-current")]
        shadow = self.project / ".codex/skills/another"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("---\nname: alpha\ndescription: mine\n---\n")
        before = self.state()
        for plan in choices:
            with self.assertRaises(LifecycleError):
                self.apply(plan)
        self.assertEqual(before, self.state())

    def return_plan(self, leave):
        return self.service.handoff("native", "re-enroll", exit_plan=leave)

    def exercise_return(self, choice, expected):
        self.update()
        leave = self.choose(choice)
        exit_receipt = self.apply(leave)["receipt"]
        before = self.state()
        plan = self.return_plan(leave)
        self.assertEqual(plan["migration_choice"], choice)
        selected = leave["migration"]["original"]["retained"] if expected == "H1" else leave["migration"]["active"]
        self.assertEqual(plan["version_id"], selected["version_id"])
        self.assertEqual(plan["managed_entry"], selected["entry"])
        self.assertEqual(plan["native_entry"], str(self.target.resolve()))
        self.assertNotEqual(plan["child"]["installation_id"], leave["installation_id"])
        with self.assertRaises(LifecycleError):
            self.service.apply(plan, approve_plan_id=leave["plan_id"])
        self.assertEqual(before, self.state())
        result = self.apply(plan)
        self.assertEqual(self.target.resolve(), Path(selected["entry"]))
        self.assertEqual((self.target / "../../helper").read_text(), expected)
        self.assertEqual(result["receipt"]["version_id"], selected["version_id"])
        self.assertNotEqual(result["receipt"]["grant_id"], exit_receipt["grant_id"])
        self.assertNotEqual(result["receipt"]["installation_id"], leave["installation_id"])
        self.assertEqual(result, self.apply(plan))
        self.assertEqual(result, self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"]))
        self.assertEqual(before[0]["version"], self.state()[0]["version"])
        self.assertEqual((self.source / "helper").read_text(), "H1")
        self.assertEqual((self.root / "updated/helper").read_text(), "H3")
        with self.assertRaises(LifecycleError):
            self.apply(leave)
        with self.assertRaises(LifecycleError):
            self.service.recover(leave, mode="resume", approve_plan_id=leave["plan_id"])
        self.assertEqual(self.review()["migration_transaction_id"], leave["migration"]["migration_transaction_id"])
        second = self.choose(choice)
        self.apply(second)
        with self.assertRaises(LifecycleError):
            self.return_plan(leave)
        fresh = self.return_plan(second)
        self.assertNotEqual(plan["plan_id"], fresh["plan_id"])
        self.assertNotEqual(result["receipt"]["grant_id"], self.apply(fresh)["receipt"]["grant_id"])
        with self.assertRaises(LifecycleError):
            self.apply(plan)

        self.source.rename(self.root / "offline-original")
        manager = Manager(self.owner, create=False)
        with manager.repository:
            self.assertEqual(list_pending(manager)["pending"], [])

    def test_return_original_uses_retained_first_version(self):
        self.exercise_return("restore-original", "H1")

    def test_return_current_uses_retained_active_version(self):
        self.exercise_return("keep-current", "H2")

    def test_replaced_original_or_kept_copy_blocks_return(self):
        self.update()
        leave = self.choose("keep-current")
        self.apply(leave)
        plan = self.return_plan(leave)
        native = Path(leave["native_package"]["path"])
        for root in (native.parents[1], self.source):
            backup = root.with_name(root.name + "-backup")
            root.rename(backup)
            shutil.copytree(backup, root)
            before = self.state()
            with self.assertRaises(LifecycleError):
                self.apply(plan)
            self.assertEqual(before, self.state())
            root.rename(root.with_name(root.name + "-clone"))
            backup.rename(root)
        self.source.rename(self.root / "missing")
        with self.assertRaises(LifecycleError):
            self.return_plan(leave)

    def test_pointer_replacement_even_with_the_same_link_text_is_not_authority(self):
        leave = self.choose("restore-original")
        self.apply(leave)
        plan = self.return_plan(leave)
        self.target.rename(self.project / "moved")
        self.target.symlink_to(self.original)
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        with self.assertRaises(LifecycleError):
            self.return_plan(leave)
        self.assertEqual(before, self.state())

    def test_same_target_link_cannot_impersonate_a_published_return(self):
        from skills_auditor.workspace import handoff
        self.update()
        leave = self.choose("restore-original")
        self.apply(leave)
        plan = self.return_plan(leave)

        def interrupt(label, transaction):
            if label == "step:0:effect":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "native", "re-enroll", plan=plan, approval=plan["plan_id"], checkpoint=interrupt)
        self.target.rename(self.project / "published")
        self.target.symlink_to(plan["managed_entry"])
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(before, self.state())

    def test_wrong_exit_changed_mode_and_shadow_fail_before_return(self):
        self.update()
        leave = self.choose("keep-current")
        wrong = self.choose("restore-original")
        self.apply(leave)
        with self.assertRaises(LifecycleError):
            self.return_plan(wrong)
        plan = self.return_plan(leave)
        shadow = self.project / ".codex/skills/shadow"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("---\nname: alpha\ndescription: different\n---\n")
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        shadow.rename(self.project / "away")
        (self.source / "helper").chmod(0o700)
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        with self.assertRaises(LifecycleError):
            self.return_plan(leave)
        self.assertEqual(before, self.state())

    def test_original_changed_after_switch_never_creates_a_grant(self):
        from skills_auditor.workspace import handoff
        self.update()
        leave = self.choose("keep-current")
        self.apply(leave)
        plan = self.return_plan(leave)
        grants = self.state()[0]["grant"]

        def interrupt(label, transaction):
            if label == "step:0:effect":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "native", "re-enroll", plan=plan, approval=plan["plan_id"], checkpoint=interrupt)
        (self.source / "helper").write_text("user edit")
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(grants, self.state()[0]["grant"])
        self.assertEqual((self.source / "helper").read_text(), "user edit")

    def test_in_flight_return_requires_exact_recovery(self):
        from skills_auditor.workspace import handoff
        self.update()
        leave = self.choose("keep-current")
        self.apply(leave)
        plan = self.return_plan(leave)
        other = self.return_plan(leave)

        def interrupt(label, transaction):
            if label == "step:0:staged":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "native", "re-enroll", plan=plan, approval=plan["plan_id"], checkpoint=interrupt)
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.return_plan(leave)
        with self.assertRaises(LifecycleError):
            self.apply(other)
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=leave["plan_id"])
        self.assertEqual(before, self.state())
        self.assertEqual(self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])["status"], "completed")
        self.assertEqual((self.target / "../../helper").read_text(), "H2")
        with self.assertRaises(LifecycleError):
            self.apply(other)

    def test_native_child_replaced_with_identical_bytes_invalidates_approval(self):
        self.update()
        leave = self.choose("restore-original")
        self.apply(leave)
        plan = self.return_plan(leave)
        helper = self.source / "helper"
        helper.rename(self.root / "old-helper")
        shutil.copy2(self.root / "old-helper", helper)
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(before, self.state())

    def test_completed_return_receipt_cannot_bless_a_replacement(self):
        leave = self.choose("keep-current")
        self.apply(leave)
        plan = self.return_plan(leave)
        self.apply(plan)
        self.target.rename(self.project / "old")
        self.target.symlink_to(plan["managed_entry"])
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(self.service.recover(plan)["status"], "completed")

    def test_process_death_before_and_after_return_publication(self):
        import json
        import os
        import signal
        import subprocess
        import sys
        self.update()
        program = """
import json, os, signal, sys
from skills_auditor.workspace import handoff
from skills_auditor.workspace.service import WorkspaceService
plan = json.load(sys.stdin)
def stop(label, transaction):
    if label == sys.argv[2]:
        os.kill(os.getpid(), signal.SIGKILL)
handoff.run(WorkspaceService(sys.argv[1]), "native", "re-enroll", plan=plan,
            approval=plan["plan_id"], checkpoint=stop)
"""
        for choice, label, expected in (("keep-current", "step:0:staged", "H2"),
                                        ("restore-original", "step:0:effect", "H1")):
            with self.subTest(choice=choice, label=label):
                leave = self.choose(choice)
                self.apply(leave)
                plan = self.return_plan(leave)
                before = self.state()[0]
                proc = subprocess.run([sys.executable, "-B", "-c", program, str(self.registry.root), label],
                                      env=dict(os.environ, HOME=str(self.home)), input=json.dumps(plan),
                                      text=True, capture_output=True, timeout=30)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr)
                self.assertEqual(self.service.recover(plan)["status"], "applying")
                for key in ("grant", "installation", "authorization", "receipt", "workspace_membership"):
                    self.assertEqual(before[key], self.state()[0][key])
                result = self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
                self.assertEqual(result, self.apply(plan))
                self.assertEqual(len(self.state()[0]["grant"]), len(before["grant"]) + 1)
                self.assertEqual((self.target / "../../helper").read_text(), expected)
                self.assertTrue(self.service.verify(["native"])["valid"])

    def test_retry_cannot_reconfirm_a_missing_original(self):
        self.update()
        leave = self.choose("keep-current")
        self.apply(leave)
        plan = self.return_plan(leave)
        self.apply(plan)
        self.source.rename(self.root / "removed")
        before = self.state()
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(self.service.recover(plan)["status"], "completed")
        self.assertEqual(before, self.state())

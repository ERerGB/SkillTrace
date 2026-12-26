"""Keep native packages and re-enroll using real workspace and lifecycle owners."""
import os
from copy import deepcopy
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from skills_auditor.domains import delivery
from skills_auditor.lifecycle.common import LifecycleError, digest
from skills_auditor.lifecycle.pending import list_pending
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.workspace import handoff
from tests.test_domain_retained_protocol import evidence
from tests.test_workspace_service import WorkspaceFixture


def link_evidence(path):
    # Reading a symlink can advance atime. Check its exact text and retain
    # nanosecond change times so even same-second replacement remains visible.
    info = path.lstat()
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_uid, info.st_gid,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns, os.readlink(path))


class NativeHandoff(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        # A single enrolled platform is required. Use new, explicit project bindings.
        self.a = self.root / "A"
        self.b = self.root / "B"
        for name, project in (("a", self.a), ("b", self.b)):
            project.mkdir()
            self.write_declaration(project, platforms=["codex"])
            self.service.register(name, "local", project, project / "skills-auditor.workspace.json")
        (self.source / "helper").chmod(0o755)
        tool = self.source / "skills/alpha/demo"
        tool.write_text("#!/bin/sh\ncat ../../helper\n")
        tool.chmod(0o755)
        self.initial = self.service.plan(["a", "b"])
        self.assertEqual(self.apply(self.initial)["status"], "completed")
        self.entry = self.a / ".agents/skills/alpha"
        self.sibling = self.b / ".agents/skills/alpha"
        self.original = self.entry.resolve(strict=True)
        self.assertEqual(self.original, self.sibling.resolve(strict=True))
        self.personal = self.a / ".agents/skills/personal"
        self.personal.mkdir()
        (self.personal / "SKILL.md").write_text("---\nname: personal\ndescription: Mine\n---\nMy edits")
        self.owner = self.root / "node/managed"

    def records(self):
        manager = Manager(self.owner, create=False)
        try:
            return {key: manager.repository.list(key) for key in ("installation", "grant", "version", "receipt",
                    "workspace_view", "workspace_membership", "workspace_installation", "transaction",
                    "authorization", "workspace_return_pointer", "native_publication")}
        finally:
            manager.repository.close()

    def test_native_exit(self):
        before = self.records()
        review = self.service.handoff("a", "leave")
        self.assertEqual(before, self.records())
        self.assertEqual(self.original, self.entry.resolve(strict=True))
        self.assertFalse(Path(review["native_entry"]).exists())
        with self.assertRaises(LifecycleError):
            self.service.apply(review, approve_plan_id="other")
        self.assertEqual(before, self.records())
        result = self.apply(review)
        self.assertEqual(result, self.apply(review))
        self.assertEqual(result, self.service.recover(review, mode="resume", approve_plan_id=review["plan_id"]))
        self.assertEqual(self.entry.resolve(strict=True), Path(review["native_entry"]))
        self.assertEqual(self.sibling.resolve(), self.original)
        self.assertTrue(self.entry.resolve().is_relative_to(self.a))
        self.assertEqual((self.entry / "../../helper").read_text(), "H1")
        self.assertEqual((self.entry / "../../helper").stat().st_mode, (self.sibling / "../../helper").stat().st_mode)
        self.assertTrue((self.personal / "SKILL.md").read_text().endswith("My edits"))
        self.assertEqual(self.service.status()["environments"]["local"]["membership"]["a"]["state"], "left")
        with self.assertRaises(LifecycleError):
            self.service.register("a", "local", self.a, self.a / "skills-auditor.workspace.json")
        self.assertEqual(self.service.plan(["a"])["status"], "blocked")
        enroll = self.service.handoff("a", "re-enroll")
        new = self.apply(enroll)
        self.assertNotEqual(new["receipt"]["installation_id"], review["installation_id"])
        self.assertEqual(new["receipt"]["skill_id"], review["skill_id"])
        self.assertEqual(new["receipt"]["version_id"], review["version_id"])
        self.assertEqual(self.entry.resolve(), self.original)
        with self.assertRaises(LifecycleError):
            self.apply(review)
        (self.source / "helper").write_text("S2")
        self.assertEqual(self.apply(self.service.plan(["a"]))["status"], "completed")
        self.assertEqual((self.entry / "../../helper").read_text(), "S2")
        self.assertEqual((self.sibling / "../../helper").read_text(), "H1")

    def test_superseded_approval_and_historical_receipt_cannot_reattach(self):
        (self.source / "helper").write_text("S2")
        update = self.service.plan(["a"])
        review = self.service.handoff("a", "leave")
        self.apply(review)
        for state in ("left", "reenrolled"):
            if state == "reenrolled":
                enroll = self.service.handoff("a", "re-enroll")
                self.apply(enroll)
            before = self.records()
            pointer = self.entry.lstat().st_ino
            for stale in (update, self.initial):
                for op in ("apply", "resume"):
                    with self.assertRaises(LifecycleError):
                        if op == "apply":
                            self.apply(stale)
                        else:
                            self.service.recover(stale, mode="resume", approve_plan_id=stale["plan_id"])
            self.assertEqual(self.records(), before)
            self.assertEqual(self.entry.lstat().st_ino, pointer)
            self.assertFalse((self.service.registry.root / "transactions" / (update["plan_id"] + ".json")).exists())
            self.assertEqual(self.sibling.resolve(), self.original)
        self.assertEqual(self.apply(self.service.plan(["a"]))["status"], "completed")

    def test_native_edits_and_foreign_destination_are_preserved(self):
        plan = self.service.handoff("a", "leave")
        destination = Path(plan["native_package"]["path"]).parents[1]
        destination.mkdir()
        (destination / "personal").write_text("mine")
        before = self.records()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(before, self.records())
        self.assertEqual((destination / "personal").read_text(), "mine")
        destination.rename(self.a / "my-own-backup")
        self.apply(plan)
        enroll = self.service.handoff("a", "re-enroll")
        document = self.entry / "SKILL.md"
        document.chmod(0o644)
        document.write_text("personal edit")
        with self.assertRaises(LifecycleError):
            self.apply(enroll)
        self.assertEqual(document.read_text(), "personal edit")
        self.assertEqual(self.sibling.resolve(), self.original)

    def test_late_shadow_and_changed_target_fail_before_receipt(self):
        plan = self.service.handoff("a", "leave")
        shadow = self.a / ".codex/skills/other"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("---\nname: alpha\ndescription: foreign\n---\n")
        before = self.records()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        shadow.rename(self.a / "away")
        self.entry.rename(self.a / "old-pointer")
        self.entry.symlink_to(self.original)
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(before, self.records())

    def test_unsupported_scope_never_contacts_remote_or_changes_state(self):
        before = self.records()
        with self.assertRaises(LifecycleError):
            self.service.handoff("one", "leave")
        self.registry.put("environments", "local", dict(self.environment, provider="ssh", connection="unused"))
        with patch("subprocess.run", side_effect=AssertionError("remote contact")):
            with self.assertRaises(LifecycleError):
                self.service.handoff("a", "leave")
        self.assertEqual(before, self.records())

    def test_changed_user_bytes_after_interruption_block_resume(self):
        plan = self.service.handoff("a", "leave")
        def stop(label, tx):
            if label == "step:0:effect":
                raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "a", "leave", plan=plan, approval=plan["plan_id"], checkpoint=stop)
        (self.entry / "SKILL.md").chmod(0o644)
        (self.entry / "SKILL.md").write_text("user change")
        before = self.records()
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(before, self.records())
        self.assertEqual((self.entry / "SKILL.md").read_text(), "user change")
        self.assertEqual(self.sibling.resolve(), self.original)

    def test_store_independent_native_files_and_executable_helper(self):
        self.apply(self.service.handoff("a", "leave"))
        for path in (self.root / "node", self.registry.root, self.source):
            path.rename(path.with_name("unavailable-" + path.name))
        probe = """from pathlib import Path
import subprocess
root = Path('.agents/skills')
assert sorted(p.name for p in root.iterdir() if (p/'SKILL.md').is_file()) == ['alpha', 'personal']
assert (root/'alpha/SKILL.md').resolve(strict=True).is_relative_to(Path.cwd())
assert 'My edits' in (root/'personal/SKILL.md').read_text()
print(subprocess.check_output(['./demo'], cwd=root/'alpha', text=True))
"""
        value = subprocess.check_output([sys.executable, "-I", "-S", "-c", probe],
                                        cwd=self.a, env={"PATH": "/usr/bin:/bin"}, text=True)
        self.assertEqual(value.strip(), "H1")

    def test_real_process_death_during_exit_and_reenrollment(self):
        program = """
import json, os, signal, sys
from skills_auditor.workspace import handoff
from skills_auditor.workspace.service import WorkspaceService
plan = json.load(sys.stdin)
def interrupt(label, transaction):
    if label == sys.argv[2]:
        os.kill(os.getpid(), signal.SIGKILL)
handoff.run(WorkspaceService(sys.argv[1]), 'a', plan['action'], plan=plan,
            approval=plan['plan_id'], checkpoint=interrupt)
"""
        import json
        for action, label in (("leave", "transaction:prepared"), ("re-enroll", "step:0:effect"),
                              ("leave", "step:0:effect"), ("re-enroll", "transaction:committed")):
            with self.subTest(action=action, label=label):
                plan = self.service.handoff("a", action)
                count = len(self.records()["receipt"])
                run = subprocess.run([sys.executable, "-B", "-c", program, str(self.registry.root), label],
                                     env=dict(os.environ, HOME=str(self.home)), text=True, capture_output=True,
                                     input=json.dumps(plan), timeout=30)
                self.assertEqual(run.returncode, -signal.SIGKILL, run.stderr)
                observed = self.service.recover(plan)
                self.assertEqual(observed["status"], {"transaction:prepared": "prepared",
                                 "step:0:effect": "applying", "transaction:committed": "completed"}[label])
                if action == "leave" and label == "step:0:effect":
                    before = self.records()
                    check = self.service.verify(["a"])["targets"][0]
                    self.assertEqual((check["valid"], check["code"]), (False, "pending_transaction"))
                    blocked = self.service.plan(["a"])["targets"][0]
                    self.assertEqual(blocked["error"]["code"], "pending_transaction")
                    self.assertEqual(blocked["error"]["details"]["transaction_id"], observed["transaction_id"])
                    self.assertTrue(self.service.verify(["b"])["valid"])
                    self.assertEqual(self.records(), before)
                with self.assertRaises(LifecycleError):
                    self.service.recover(plan, mode="resume", approve_plan_id="wrong")
                result = self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
                self.assertEqual(result["receipt"]["transaction_id"], observed["transaction_id"])
                self.assertEqual(result, self.apply(plan))
                self.assertEqual(len(self.records()["receipt"]), count + 1)
                self.assertEqual(self.sibling.resolve(), self.original)

    def test_reader_lease_and_a_superseded_version_block_leave(self):
        review = self.service.handoff("a", "leave")
        busy = {"active_readers": 1, "pending_plan_id": None}
        with patch("skills_auditor.workspace.routing_guard.status", return_value=busy):
            with self.assertRaises(LifecycleError):
                self.apply(review)
        (self.source / "helper").write_text("H2")
        self.assertEqual(self.apply(self.service.plan(["a"]))["status"], "completed")
        with self.assertRaises(LifecycleError):
            self.apply(review)
        self.assertEqual((self.entry / "../../helper").read_text(), "H2")
        self.assertEqual((self.sibling / "../../helper").read_text(), "H1")

    def test_completed_receipt_does_not_prove_an_edited_native_copy(self):
        plan = self.service.handoff("a", "leave")
        receipt = self.apply(plan)["receipt"]
        document = self.entry / "SKILL.md"
        document.chmod(0o644)
        document.write_text("mine")
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(self.service.recover(plan)["status"], "completed")
        self.assertIn(receipt, [r["data"] for r in self.records()["receipt"]])
        self.assertEqual(document.read_text(), "mine")

    def test_reenrollment_cannot_overwrite_a_replaced_native_link(self):
        self.apply(self.service.handoff("a", "leave"))
        plan = self.service.handoff("a", "re-enroll")
        original = self.entry.resolve()
        self.entry.rename(self.a / "backup")
        self.entry.symlink_to(original)
        before = self.records()
        with self.assertRaises(LifecycleError):
            self.apply(plan)
        self.assertEqual(self.records(), before)

    def test_bare_child_cannot_cross_the_workspace_boundary(self):
        plan = self.service.handoff("a", "leave")
        manager = Manager(self.owner, create=False)
        self.addCleanup(manager.repository.close)
        for action in ("leave", "re-enroll"):
            with self.assertRaises(LifecycleError) as error:
                manager.apply(plan["child"], approve_plan_id=plan["child"]["plan_id"])
            self.assertEqual(error.exception.code, "invalid_plan")
            self.apply(plan)
            if action == "leave":
                plan = self.service.handoff("a", "re-enroll")

    def test_keep_the_active_update_across_exit_return_and_new_approval(self):
        initial = self.service.handoff("a", "leave")
        (self.source / "helper").write_text("H2")
        update = self.service.plan(["a"])
        self.apply(update)
        second = self.entry.resolve()
        (self.source / "helper").write_text("H3")
        planned = self.service.plan(["a"])
        before = self.records()
        leave = self.service.handoff("a", "leave")
        self.assertEqual(before, self.records())
        self.assertEqual(leave["generation"], 2)
        self.assertNotEqual(leave["version_id"], initial["version_id"])
        self.assertEqual(leave["managed_entry"], str(second))
        self.apply(leave)
        self.assertEqual((self.entry / "../../helper").read_text(), "H2")
        self.assertEqual((self.entry / "../../helper").stat().st_mode, (second / "../../helper").stat().st_mode)
        self.assertEqual(self.records()["version"], before["version"])
        for state in ("left", "returned"):
            if state == "returned":
                receipt = self.apply(self.service.handoff("a", "re-enroll"))["receipt"]
                self.assertEqual(self.entry.resolve(), second)
                self.assertEqual(receipt["version_id"], leave["version_id"])
                self.assertNotEqual(receipt["installation_id"], leave["installation_id"])
                self.assertNotEqual(receipt["grant_id"], leave["child"]["before"]["authorization"]["grant_id"])
                self.assertEqual(self.service.handoff("a", "leave")["version_id"], leave["version_id"])
            snapshot = self.records()
            for stale in (initial, update, planned):
                with self.assertRaises(LifecycleError):
                    self.apply(stale)
                with self.assertRaises(LifecycleError):
                    self.service.recover(stale, mode="resume", approve_plan_id=stale["plan_id"])
            self.assertEqual(snapshot, self.records())
        self.apply(self.service.plan(["a"]))
        self.assertEqual((self.entry / "../../helper").read_text(), "H3")
        self.assertEqual((Path(leave["native_entry"]) / "../../helper").read_text(), "H2")
        self.assertEqual((self.sibling / "../../helper").read_text(), "H1")
        self.assertEqual(self.sibling.resolve(), self.original)
        self.assertTrue(all(r in self.records()["receipt"] for r in before["receipt"]))

    def test_migrated_entry_stays_blocked_after_a_real_update(self):
        from skills_auditor.integration import (IntegrationSpec, IntegrationTarget,
                                                  apply_integration_plan, build_integration_plan)
        project = self.root / "legacy"
        project.mkdir()
        self.write_declaration(project, platforms=["codex"])
        self.service.register("legacy", "local", project, project / "skills-auditor.workspace.json")
        native = project / ".agents/skills"
        spec = IntegrationSpec(project_root=self.root, sources=(self.source / "skills",),
                               targets=(IntegrationTarget("fixture", root=native),))
        receipt, _ = apply_integration_plan(build_integration_plan(spec))
        migrate = self.service.plan(["legacy"], legacy_receipts={"local": [receipt]})
        self.assertEqual(migrate["targets"][0]["plan"]["actions"][0]["action"], "migrate")
        self.assertEqual(self.apply(migrate)["status"], "completed")
        for stage in ("migrated", "updated"):
            if stage == "updated":
                (self.source / "helper").write_text("H2")
                self.assertEqual(self.apply(self.service.plan(["legacy"]))["status"], "completed")
            before = self.records()
            pointer = (native / "alpha").lstat()
            with self.assertRaises(LifecycleError) as blocked:
                self.service.handoff("legacy", "leave")
            self.assertEqual(blocked.exception.details["path"], str(native / "alpha"))
            self.assertEqual(before, self.records())
            self.assertEqual(pointer.st_ino, (native / "alpha").lstat().st_ino)

    def test_multiple_managed_entries_are_reported_without_partial_exit(self):
        beta = self.source / "skills/beta"
        beta.mkdir()
        (beta / "SKILL.md").write_text("---\nname: beta\ndescription: personal\n---\n")
        self.registry.put("sources", "shared", dict(self.binding,
                          entries={"alpha": "skills/alpha", "beta": "skills/beta"}))
        self.assertEqual(self.apply(self.service.plan(["a"]))["status"], "completed")
        before = self.records()
        pointers = {p: p.lstat().st_ino for p in (self.entry, self.entry.parent / "beta")}
        with self.assertRaises(LifecycleError) as blocked:
            self.service.handoff("a", "leave")
        self.assertEqual({r["name"] for r in blocked.exception.details["entries"]}, {"alpha", "beta"})
        self.assertEqual(before, self.records())
        self.assertEqual(pointers, {p: p.lstat().st_ino for p in pointers})

    def test_exit_revokes_before_switch_and_only_the_original_transaction_can_finish(self):
        plan = self.service.handoff("a", "leave")
        self.assertEqual(plan["grant_transition"], "revoke-before-switch")
        self.assertEqual(plan["child"]["before"]["authorization"]["state"], "valid")
        count = len(self.records()["receipt"])

        def stop(label, tx):
            if label == "step:0:intent":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "a", "leave", plan=plan, approval=plan["plan_id"], checkpoint=stop)
        self.assertEqual(self.entry.resolve(), self.original)
        manager = Manager(self.owner, create=False)
        self.addCleanup(manager.repository.close)
        old = manager.get_installation(plan["installation_id"])
        grant = old["authorization"]
        self.assertEqual(grant["state"], "revoked")
        self.assertEqual(manager.repository.get("authorization", grant["grant_id"])["data"], grant)
        self.assertEqual(len(self.records()["receipt"]), count)
        with self.assertRaises(LifecycleError):
            self.service.handoff("a", "leave")
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id="wrong")
        result = self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(len(self.records()["receipt"]), count + 1)
        self.assertEqual(result, self.apply(plan))
        self.assertEqual(manager.get_installation(plan["installation_id"])["authorization"], grant)
        self.assertEqual(self.sibling.resolve(), self.original)

    def test_changed_revocation_revision_blocks_recovery_even_with_identical_data(self):
        plan = self.service.handoff("a", "leave")

        def stop(label, tx):
            if label == "step:0:effect":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "a", "leave", plan=plan, approval=plan["plan_id"], checkpoint=stop)
        manager = Manager(self.owner, create=False)
        self.addCleanup(manager.repository.close)
        grant = manager.get_installation(plan["installation_id"])["authorization"]
        old = manager.repository.get("authorization", grant["grant_id"])
        manager.repository.put("authorization", grant["grant_id"], grant, expected_revision=old["revision"])
        before = self.records()
        pointer = self.entry.lstat().st_ino
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(before, self.records())
        self.assertEqual(pointer, self.entry.lstat().st_ino)
        self.assertEqual(grant["state"], "revoked")

    def _interrupted(self, label, action="leave"):
        if action == "re-enroll":
            self.apply(self.service.handoff("a", "leave"))
        plan = self.service.handoff("a", action)

        def stop(point, tx):
            if label == point:
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "a", action, plan=plan, approval=plan["plan_id"], checkpoint=stop)
        return plan, self.entry.parent / (".skills-auditor-tx-handoff-" + plan["plan_id"][:48] + "-0")

    def check_pending(self, plan=None):
        before = evidence(self.root)
        manager = Manager(self.owner, create=False)
        with manager.repository as repo, patch.object(repo, "list", side_effect=AssertionError("Use paged discovery")):
            result = list_pending(manager)
            if plan is None:
                self.assertEqual(result["pending"], [])
            else:
                item, = result["pending"]
                self.assertEqual(item["id"], "handoff-" + plan["plan_id"][:48])
                self.assertEqual(item["plan_id"], plan["child"]["plan_id"])
                self.assertEqual(manager.recover(item["id"])["plan"], plan["child"])
                with self.assertRaises(LifecycleError):
                    manager._validate_plan(plan["child"], physical_paths=False, metadata_only=True)
                with self.assertRaises(LifecycleError):
                    manager.recover(item["id"], mode="resume", approve_plan_id=item["plan_id"])
            self.assertIsNone(manager._handoff)
        self.assertEqual(evidence(self.root), before)

    def test_pending_discovery_follows_return_and_second_exit(self):
        plan, _ = self._interrupted("transaction:prepared", "re-enroll")
        self.check_pending(plan)
        self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.check_pending()
        plan, _ = self._interrupted("transaction:staged")
        self.check_pending(plan)
        self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.check_pending()

    def test_pending_rejects_even_resealed_conflicts(self):
        plan, _ = self._interrupted("step:0:staged")
        txid = "handoff-" + plan["plan_id"][:48]
        manager = Manager(self.owner, create=False)
        with manager.repository as repo:
            def reject(kind, key, mutate):
                row = repo.get(kind, key)
                changed = deepcopy(row["data"])
                mutate(changed)
                saved = repo.put(kind, key, changed, expected_revision=row["revision"])
                with self.assertRaises(LifecycleError) as error:
                    list_pending(manager)
                self.assertEqual(error.exception.code, "pending_corrupt")
                repo.put(kind, key, row["data"], expected_revision=saved["revision"])

            for mutate in (lambda t: t.pop("actor"), lambda t: t.update(state="unknown"),
                           lambda t: t.update(approved_plan_id="0" * 64),
                           lambda t: t["steps"][0].update(path=str(self.sibling)),
                           lambda t: t["steps"][0].update(state="unknown")):
                reject("transaction", txid, mutate)
            reject("workspace_return_pointer", txid, lambda t: t["pointer"].update(link=str(self.personal)))
            reject("native_publication", plan["installation_id"], lambda t: t.update(transaction_id="other"))
            reject("native_publication", plan["installation_id"], lambda t: t["fence"].update(plan_id="0" * 64))
            reject("workspace_installation", digest(["a", "codex", "alpha"]), lambda t: t.update(workspace="b"))
        self.check_pending(plan)

    def test_pending_rejects_return_with_unrelated_exit_approval(self):
        plan, _ = self._interrupted("step:0:effect", "re-enroll")
        self.check_pending(plan)
        manager = Manager(self.owner, create=False)
        with manager.repository as repo:
            member = repo.get("workspace_membership", "a")
            repo.put("workspace_membership", "a", dict(member["data"], plan_id="0" * 64),
                     expected_revision=member["revision"])
            with self.assertRaises(LifecycleError) as error:
                list_pending(manager)
            self.assertEqual(error.exception.code, "pending_corrupt")

    def test_pending_rejects_rehashed_destination_before_any_stage(self):
        plan, _ = self._interrupted("transaction:prepared")
        txid = "handoff-" + plan["plan_id"][:48]
        manager = Manager(self.owner, create=False)
        with manager.repository as repo:
            row = repo.get("transaction", txid)
            tx = row["data"]
            child = tx["plan"]
            for step in (tx["steps"][0], child["steps"][0]):
                step["after"]["link"] = str(self.personal)
            child.pop("plan_id")
            tx["approved_plan_id"] = child["plan_id"] = digest(child)
            repo.put("transaction", txid, tx, expected_revision=row["revision"])
            with self.assertRaises(LifecycleError) as error:
                list_pending(manager)
            self.assertEqual(error.exception.code, "pending_corrupt")

    def _inspect(self, plan, resolution, reason):
        self.check_pending(plan)
        before = self.records()
        pointer = link_evidence(self.entry)
        status = self.service.status()
        self.assertEqual((status["status"], status["valid"]), ("incomplete", False))
        item, = status["environments"]["local"]["handoffs"]
        self.assertFalse(item["can_resume"])
        self.assertEqual(item["action"], plan["action"])
        result = self.service.verify(["a"])
        self.assertFalse(result["valid"])
        target, = result["targets"]
        self.assertEqual(target["handoffs"], [item])
        self.assertEqual(target["results"], [item["current"]])
        self.assertFalse(item["current"]["valid"])
        with patch.object(self.service, "_capture", side_effect=AssertionError("Unexpected source capture")):
            blocked = self.service.plan(["b", "a"])
        self.assertEqual(blocked["targets"][0]["error"]["details"]["handoffs"], [item])
        self.assertNotIn("plan_id", blocked)
        report = self.service.recover(plan)["recovery"]
        self.assertEqual((report["resolution"], report["reason"]), (resolution, reason))
        self.assertEqual(report["can_resume"], resolution == "resumable")
        if not report["can_resume"]:
            with self.assertRaises(LifecycleError) as error:
                self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
            self.assertEqual(error.exception.details["recovery"], report)
        self.assertEqual(self.records(), before)
        self.assertEqual(link_evidence(self.entry), pointer)
        self.assertEqual(self.sibling.resolve(), self.original)
        return report

    def test_exit_before_witness_preserves_the_unproven_link(self):
        with patch.object(handoff._Boundary, "record_stage", side_effect=KeyboardInterrupt):
            plan, stage = self._interrupted("unreachable")
        prior = link_evidence(stage)
        self._inspect(plan, "inspection_required", "stage_unproven")
        self.assertEqual(link_evidence(stage), prior)

    def test_foreign_entry_before_staging_is_never_moved(self):
        plan, stage = self._interrupted("step:0:intent", "re-enroll")
        stage.write_bytes(b"owned by someone else")
        self._inspect(plan, "inspection_required", "stage_occupied")
        self.assertEqual(stage.read_bytes(), b"owned by someone else")

    def test_deleted_witnessed_link_is_not_recreated(self):
        plan, stage = self._interrupted("step:0:staged")
        stage.unlink()
        self._inspect(plan, "blocked", "recorded_stage_missing")
        self.assertFalse(os.path.lexists(stage))

    def test_replaced_same_text_link_is_not_accepted(self):
        plan, stage = self._interrupted("step:0:staged", "re-enroll")
        link = os.readlink(stage)
        stage.rename(self.root / "saved")
        stage.symlink_to(link)
        prior = link_evidence(stage)
        self._inspect(plan, "inspection_required", "stage_replaced")
        self.assertEqual(link_evidence(stage), prior)

    def test_unproven_publication_cannot_use_legacy_recovery(self):
        with patch.object(handoff._Boundary, "record_stage", side_effect=KeyboardInterrupt):
            plan, stage = self._interrupted("unreachable")
        stage.replace(self.entry)
        self._inspect(plan, "blocked", "publication_unproven")

    def test_post_rename_resume_still_requires_the_exact_plan(self):
        with patch.object(handoff._Boundary, "record_publication", side_effect=KeyboardInterrupt):
            plan, stage = self._interrupted("unreachable")
        report = self._inspect(plan, "resumable", "reviewed_evidence_matches")
        self.assertEqual(report["phase"], "renamed_before_readback")
        self.assertFalse(os.path.lexists(stage))
        with self.assertRaises(LifecycleError):
            self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"][:48])
        result = self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.service.recover(plan)["recovery"]["resolution"], "historical_receipt")

        self.check_pending()
        self.apply(self.service.handoff("a", "re-enroll"))
        self.check_pending()

    def test_published_pointer_substitution_blocks_resume(self):
        plan, _ = self._interrupted("step:0:effect", "re-enroll")
        link = os.readlink(self.entry)
        self.entry.rename(self.root / "saved")
        self.entry.symlink_to(link)
        self._inspect(plan, "blocked", "published_pointer_changed")

    def test_new_shadow_blocks_the_exact_recovery_without_touching_it(self):
        plan, _ = self._interrupted("step:0:staged")
        shadow = self.a / ".codex/skills/conflict"
        shadow.mkdir(parents=True)
        document = shadow / "SKILL.md"
        document.write_text("---\nname: alpha\ndescription: personal\n---\n")
        report = self._inspect(plan, "blocked", "workspace_handoff")
        self.assertTrue(report["details"]["findings"])
        self.assertIn("personal", document.read_text())

    def test_rename_readback_cannot_trust_a_recycled_inode(self):
        from types import SimpleNamespace

        with patch.object(handoff._Boundary, "record_publication", side_effect=KeyboardInterrupt):
            plan, _ = self._interrupted("unreachable")
        prior = self.entry.lstat()
        link = os.readlink(self.entry)
        self.entry.rename(self.root / "prior")
        self.entry.symlink_to(link)
        actual = Path.lstat

        # Simulate deterministic inode reuse with a later link timestamp,
        # independent of the host allocator and filesystem clock granularity.
        def reused(path):
            info = actual(path)
            if path == self.entry:
                return SimpleNamespace(st_dev=info.st_dev, st_ino=prior.st_ino, st_mode=info.st_mode,
                                       st_ctime_ns=info.st_ctime_ns, st_mtime_ns=prior.st_mtime_ns + 1)
            return info

        with patch.object(Path, "lstat", reused):
            report = self.service.recover(plan)["recovery"]
            self.assertEqual(report["reason"], "published_pointer_changed")
            self.assertFalse(report["can_resume"])

    def guidance(self, name, iid, plan=None, *, expected="review"):
        before = evidence(self.root)
        with patch.object(Manager, "verify", side_effect=AssertionError("Unexpected verification")), \
                patch.object(Manager, "recover", side_effect=AssertionError("Unexpected recovery")), \
                patch.object(Manager, "apply", side_effect=AssertionError("Unexpected application")):
            result = delivery.read_workspace_status(self.service, name, iid, saved_plan=plan)
        self.assertEqual(evidence(self.root), before)
        self.assertEqual(result["resolution"], expected, result)
        if expected != "cached":
            self.assertNotIn("recommended_next_action", str(result))
            self.assertNotIn("argv", str(result))
        return result

    def test_prepared_leave_supersedes_only_the_matching_installation_advice(self):
        other = self.service.handoff("b", "leave")
        sibling = other["installation_id"]
        previous = self.guidance("b", sibling, expected="cached")
        plan, _ = self._interrupted("transaction:prepared")
        iid = plan["installation_id"]
        cached = delivery.read_cached_status(self.owner, iid)
        self.assertEqual(cached["recommended_next_action"]["argv"][4], "verify")
        missing = self.guidance("a", iid)
        self.assertEqual(missing["reason"], "original_plan_required")
        self.assertEqual(missing["cached"]["observed_at"], cached["observed_at"])
        for wrong in (other, dict(plan, workspace="b"), {}, plan["child"]):
            self.assertEqual(self.guidance("a", iid, wrong)["reason"], "plan_mismatch")
        self.assertIsNone(self.guidance("b", iid, plan)["cached"])
        selected = self.guidance("a", iid, plan, expected="review_recovery")
        self.assertEqual(selected["transaction_id"], self.service.recover(plan)["transaction_id"])
        self.assertEqual(selected["cached"]["authorization_state"], "valid")
        unaffected = self.guidance("b", sibling, expected="cached")
        self.assertEqual(previous["recommended_next_action"], unaffected["recommended_next_action"])
        self.assertEqual(previous["cached"]["verification_id"], unaffected["cached"]["verification_id"])

    def test_staged_exit_retains_history_without_recommending_renewal(self):
        plan, stage = self._interrupted("step:0:staged")
        iid = plan["installation_id"]
        cached = delivery.read_cached_status(self.owner, iid)
        self.assertEqual(cached["recommended_next_action"]["argv"][4:6], ["plan", "renew"])
        selected = self.guidance("a", iid, plan, expected="review_recovery")
        self.assertEqual(selected["phase"], "staged")
        self.assertEqual(selected["cached"]["authorization_state"], "revoked")
        self.assertIsNone(selected["cached"]["observed_at"])
        self.assertEqual(selected["historical_observation"]["grant_id"], cached["grant_id"])
        stage.unlink()
        self.assertEqual(self.guidance("a", iid, plan)["reason"], "recorded_stage_missing")

    def test_return_to_the_same_skill_cannot_reuse_a_historical_exit(self):
        plan, _ = self._interrupted("step:0:effect")
        iid = plan["installation_id"]
        self.guidance("a", iid, plan, expected="review_recovery")
        self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])
        old = self.guidance("a", iid, expected="historical")["cached"]
        self.guidance("a", iid, plan)
        receipt = self.apply(self.service.handoff("a", "re-enroll"))["receipt"]
        new = receipt["installation_id"]
        self.assertNotEqual(iid, new)
        self.assertNotEqual(old["grant_id"], receipt["grant_id"])
        self.assertEqual(old["skill_id"], receipt["skill_id"])
        self.assertIsNone(self.guidance("a", iid, plan)["cached"])
        self.guidance("a", new, plan)
        next_plan, _ = self._interrupted("transaction:prepared")
        self.guidance("a", new, plan)
        self.guidance("a", new, next_plan, expected="review_recovery")

    def test_unknown_or_changed_workspace_never_gets_recovery_guidance(self):
        plan, _ = self._interrupted("transaction:prepared")
        iid = plan["installation_id"]
        self.guidance("missing", iid)
        self.guidance("a", None, plan)
        self.guidance("a", "unknown", plan)
        moved = self.root / "stored"
        self.owner.rename(moved)
        self.guidance("a", iid, plan)
        self.assertFalse(self.owner.exists())
        moved.rename(self.owner)
        self.registry.put("environments", "local", dict(self.environment, generation="two"))
        self.guidance("a", iid, plan)

    def test_conflicting_publication_owner_never_offers_recovery(self):
        plan, _ = self._interrupted("step:0:staged")
        iid = plan["installation_id"]
        manager = Manager(self.owner, create=False)
        with manager.repository as repo:
            owner = repo.get("native_publication", iid)
            repo.put("native_publication", iid, dict(owner["data"], transaction_id="another-owner"),
                     expected_revision=owner["revision"])
        for saved in (None, plan):
            result = self.guidance("a", iid, saved)
            self.assertNotIn("transaction_id", result)
            self.assertEqual(result["cached"]["authorization_state"], "revoked")

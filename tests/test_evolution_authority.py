"""Characterize existing lifecycle authority across identical retained installations."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor import skill_trace
from skills_auditor.cli import SyncAction, apply_actions
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.lifecycle.guards import ManagedBoundaryError
from skills_auditor.lifecycle.snapshots import inspect_source, verify_snapshot
from skills_auditor.lifecycle.status import read_status


class RetainedInstallationAuthority(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manager = Manager(self.root)
        self.addCleanup(self.manager.repository.close)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("---\nname: review\ndescription: Synthetic review\n---\n")
        (self.source / "payload").write_text("S1")
        self.a = self.root / "A" / "review"
        self.b = self.root / "B" / "review"
        for target in (self.a, self.b):
            target.parent.mkdir()
            (target.parent / "notes").write_text("personal edits")
        self.preference = self.root / "trace.json"
        scoped = patch.dict(os.environ, {skill_trace.SETTINGS_ENV: str(self.preference)})
        scoped.start()
        self.addCleanup(scoped.stop)
        skill_trace.set_enabled(False)
        self.consent = self.preference.read_bytes()
        self.a1 = self.execute("install", source=self.source, target=self.a)
        self.version = self.a1["version_id"]
        self.b1 = self.execute("install-retained", version_id=self.version, target=self.b)
        self.b_before = self.manager.get_installation(self.b1["installation_id"])
        self.parent_inode = self.a.parent.stat().st_ino
        self.link = os.readlink(self.a)
        (self.source / "payload").write_text("S2")

    def execute(self, operation, **options):
        plan = self.manager.plan(operation, **options)
        return self.manager.apply(plan, approve_plan_id=plan["plan_id"])

    def update(self, receipt):
        return self.manager.plan("update", installation_id=receipt["installation_id"], source=self.source)

    def state(self):
        kinds = ("installation", "version", "skill", "grant", "authorization", "receipt", "transaction")
        records = {kind: self.manager.repository.list(kind) for kind in kinds}
        entries = [(p.lstat().st_ino, os.readlink(p), (p / "payload").read_bytes())
                   if p.is_symlink() else p.exists() for p in (self.a, self.b)]
        return records, entries

    def assert_retained(self):
        self.assertEqual(self.manager.get_installation(self.b1["installation_id"]), self.b_before)
        self.assertEqual(os.readlink(self.b), self.link)
        self.assertEqual((self.b / "payload").read_text(), "S1")
        self.assertEqual(self.a.parent.stat().st_ino, self.parent_inode)
        for target in (self.a, self.b):
            self.assertEqual((target.parent / "notes").read_text(), "personal edits")
        self.assertEqual(self.preference.read_bytes(), self.consent)
        self.assertEqual((self.source / "payload").read_text(), "S2")

    def assert_stale(self, plan):
        before = self.state()
        with self.assertRaises(LifecycleError) as error:
            self.manager.apply(plan, approve_plan_id=plan["plan_id"], transaction_id="old-plan")
        self.assertEqual(error.exception.code, "stale_plan")
        with self.assertRaises(LifecycleError) as error:
            self.manager.recover("old-plan", mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(error.exception.code, "record_missing")
        self.assertEqual(self.state(), before)
        self.assert_retained()

    def reinstall(self):
        a2 = self.execute("install-retained", version_id=self.version, target=self.a)
        self.assertNotEqual(a2["installation_id"], self.a1["installation_id"])
        self.assertEqual(a2["version_id"], self.version)
        self.assertEqual(a2["skill_id"], self.a1["skill_id"])
        self.assertEqual(os.readlink(self.a), self.link)
        self.assertEqual((self.a / "payload").read_text(), "S1")
        return a2

    def test_reinstall_same_skill_version_target_and_bytes_requires_new_approval(self):
        plan = self.update(self.a1)
        self.execute("uninstall", installation_id=self.a1["installation_id"])
        self.assertFalse(self.a.is_symlink())
        self.assert_stale(plan)
        a2 = self.reinstall()
        self.assert_stale(plan)
        before = self.state()
        with self.assertRaises(ManagedBoundaryError):
            apply_actions(self.a.parent, [SyncAction("review", str(self.source), "replace_link", "fixture")])
        fresh = self.update(a2)
        with self.assertRaises(LifecycleError) as error:
            self.manager.apply(fresh, approve_plan_id=plan["plan_id"])
        self.assertEqual(error.exception.code, "approval_required")
        self.assertEqual(self.state(), before)
        self.manager.apply(fresh, approve_plan_id=fresh["plan_id"])
        self.assertEqual((self.a / "payload").read_text(), "S2")
        self.assert_retained()

    def test_same_identity_returning_to_s1_invalidates_an_earlier_plan(self):
        saved = self.update(self.a1)
        self.execute("update", installation_id=self.a1["installation_id"], source=self.source)
        self.execute("rollback", installation_id=self.a1["installation_id"], version_id=self.version)
        self.assertEqual(os.readlink(self.a), self.link)
        current = self.manager.get_installation(self.a1["installation_id"])
        self.assertGreater(current["generation"], saved["before"]["generation"])
        self.assertEqual(current["version_id"], saved["before"]["version_id"])
        self.assert_stale(saved)

    def test_other_installation_change_does_not_invalidate_a_reviewed_update(self):
        plan = self.update(self.a1)
        self.execute("uninstall", installation_id=self.b1["installation_id"])
        self.assertFalse(os.path.lexists(self.b))
        self.manager.apply(plan, approve_plan_id=plan["plan_id"])
        self.assertEqual((self.a / "payload").read_text(), "S2")
        self.assertFalse(os.path.lexists(self.b))
        self.assertEqual(self.preference.read_bytes(), self.consent)

    def test_lost_response_replays_only_before_supersession(self):
        plan = self.update(self.a1)
        approval = dict(approve_plan_id=plan["plan_id"], transaction_id="committed")
        receipt = self.manager.apply(plan, **approval)
        before = self.state()
        self.assertEqual(self.manager.apply(plan, **approval), receipt)
        self.assertEqual(self.manager.recover("committed", mode="resume", approve_plan_id=plan["plan_id"]), receipt)
        self.assertEqual(self.state(), before)
        self.execute("uninstall", installation_id=self.a1["installation_id"])
        self.reinstall()
        before = self.state()
        with self.assertRaises(LifecycleError) as error:
            self.manager.recover("committed", mode="resume", approve_plan_id=plan["plan_id"])
        self.assertEqual(error.exception.code, "stale_transaction")
        with self.assertRaises(LifecycleError) as error:
            self.manager.apply(plan, **approval)
        self.assertEqual(error.exception.code, "stale_transaction")
        self.assertEqual(self.manager.repository.get("receipt", receipt["receipt_id"])["data"], receipt)
        self.assertEqual(self.state(), before)
        self.assert_retained()

    def test_evolution_inputs_only_observe_identity_and_exact_bytes(self):
        before = self.state()
        reader = Manager(self.root, create=False)
        self.addCleanup(reader.repository.close)
        current = reader.get_installation(self.a1["installation_id"])
        retained = reader.repository.get("version", current["version_id"])["data"]
        checked = verify_snapshot(retained["snapshot"])
        candidate = inspect_source(self.source)
        self.assertNotEqual(checked["source_tree_sha256"], candidate["source_tree_sha256"])
        self.assertEqual(current["skill_id"], retained["skill_id"])
        read_status(reader, current["installation_id"])
        with self.assertRaises(LifecycleError) as error:
            reader.get_installation("unknown-owner")
        self.assertEqual(error.exception.code, "record_missing")
        self.assertEqual(self.state(), before)
        self.assert_retained()

    def test_simulated_native_handoff_requires_explicit_target_clearance(self):
        # Only the fixture copies and hands back user files. Neither action is
        # an Exit feature. All plan, rejection and replay checks use the owner.
        import shutil

        previous = self.update(self.a1)
        native = self.a.parent / "user-backup"
        shutil.copytree(self.a, native)
        self.execute("uninstall", installation_id=self.a1["installation_id"])
        native.rename(self.a)
        self.assertFalse(self.a.is_symlink())
        self.assertEqual((self.a / "payload").read_text(), "S1")
        original = {p.name: p.read_bytes() for p in self.a.iterdir()}
        self.assert_stale(previous)
        with self.assertRaises(LifecycleError) as caught:
            self.manager.plan("install-retained", version_id=self.version, target=self.a)
        self.assertEqual(caught.exception.code, "target_conflict")
        self.assertEqual({p.name: p.read_bytes() for p in self.a.iterdir()}, original)

        # Explicit fixture action modelling a user keeping their own copy.
        self.a.rename(native)
        current = self.reinstall()
        self.assertEqual({p.name: p.read_bytes() for p in self.a.iterdir()}, original)
        self.assert_stale(previous)
        fresh = self.update(current)
        with self.assertRaises(LifecycleError) as caught:
            self.manager.apply(fresh, approve_plan_id=previous["plan_id"])
        self.assertEqual(caught.exception.code, "approval_required")
        self.manager.apply(fresh, approve_plan_id=fresh["plan_id"])
        self.assertEqual((self.a / "payload").read_text(), "S2")
        self.assertEqual({p.name: p.read_bytes() for p in native.iterdir()}, original)
        self.assert_retained()

"""Supported exit intents preserve the lifecycle owner's distinct transitions."""
from pathlib import Path
import tempfile
import unittest

from skills_auditor.domains import delivery, exit as managed_exit
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager, OPERATIONS


class ManagedExit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manager = Manager(self.root)
        self.addCleanup(self.manager.repository.close)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("S1")
        self.entry = self.root / "entry"
        create = delivery.plan(self.manager, "install", source=self.source, target=self.entry)
        self.installation = self.apply(create)["installation_id"]

    def apply(self, plan):
        return delivery.apply_reviewed(self.manager, plan, approve_plan_id=plan["plan_id"])

    def test_unavailable_exit_never_falls_back_to_pointer_removal(self):
        self.assertFalse(managed_exit.OPERATIONS & delivery.OPERATIONS)
        self.assertEqual(OPERATIONS - managed_exit.OPERATIONS - delivery.OPERATIONS, {"renew", "revoke"})
        for operation in ("detach", "keep-native", "retire", "revoke", "update"):
            with self.assertRaises(LifecycleError) as error:
                managed_exit.plan(self.manager, operation, installation_id=self.installation)
            self.assertEqual(error.exception.code, "invalid_operation")
        self.assertTrue(self.entry.is_symlink())
        self.assertEqual(len(self.manager.repository.list("receipt")), 1)

    def test_disable_archive_and_uninstall_preserve_distinct_states(self):
        for operation, expected in (("disable", "disabled"), ("archive", "archived"), ("uninstall", "uninstalled")):
            plan = managed_exit.plan(self.manager, operation, installation_id=self.installation)
            self.assertTrue(self.entry.is_symlink())
            with self.assertRaises(LifecycleError) as caught:
                delivery.apply_reviewed(self.manager, plan, approve_plan_id="wrong")
            self.assertEqual(caught.exception.code, "approval_required")
            self.assertTrue(self.entry.is_symlink())
            receipt = self.apply(plan)
            self.assertFalse(self.entry.is_symlink())
            self.assertEqual(self.manager.get_installation(self.installation)["state"], expected)
            self.assertEqual(self.manager.recover(receipt["transaction_id"], mode="resume",
                                                  approve_plan_id=plan["plan_id"]), receipt)
            if operation != "uninstall":
                self.apply(delivery.plan(self.manager, "enable", installation_id=self.installation))
                self.assertEqual((self.entry / "SKILL.md").read_text(), "S1")
        with self.assertRaises(LifecycleError) as caught:
            delivery.plan(self.manager, "enable", installation_id=self.installation)
        self.assertEqual(caught.exception.code, "invalid_transition")

"""Direct callers and legacy callers share plans, grants and transaction identity."""
from pathlib import Path
import tempfile
import unittest

from skills_auditor.domains import delivery
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager


class ManagedDelivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("S1")
        self.target = self.root / "entry"
        self.manager = Manager(self.root)
        self.addCleanup(self.manager.repository.close)

    def test_replay_through_either_api_returns_one_receipt(self):
        manager = self.manager
        plan = delivery.plan(manager, "install", source=self.source, target=self.target)
        with self.assertRaises(LifecycleError) as caught:
            delivery.apply_reviewed(manager, plan, approve_plan_id="wrong", transaction_id="one")
        self.assertEqual(caught.exception.code, "approval_required")
        self.assertFalse(self.target.is_symlink())
        self.assertIsNone(manager.repository.get("transaction", "one"))
        approval = dict(approve_plan_id=plan["plan_id"], transaction_id="one")
        receipt = delivery.apply_reviewed(manager, plan, **approval)
        self.assertEqual(manager.apply(plan, **approval), receipt)
        self.assertEqual(delivery.recover(manager, "one", mode="resume", approve_plan_id=plan["plan_id"]), receipt)
        self.assertEqual(len(manager.repository.list("receipt")), 1)
        self.assertEqual((self.target / "SKILL.md").read_text(), "S1")
        self.assertTrue(delivery.verify(manager, receipt["installation_id"])["valid"])

    def test_unknown_identity_and_non_delivery_requests_do_not_acquire_authority(self):
        for operation, code in (("update", "record_missing"), ("disable", "invalid_operation"),
                                ("revoke", "invalid_operation"), ("detach", "invalid_operation")):
            with self.assertRaises(LifecycleError) as caught:
                delivery.plan(self.manager, operation, installation_id="unknown")
            self.assertEqual(caught.exception.code, code)
        self.assertFalse(self.manager.repository.list("transaction"))
        self.assertFalse(self.manager.repository.list("installation"))

"""Direct callers and legacy callers share plans, grants and transaction identity."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.domains import delivery
from skills_auditor.lifecycle import cli
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager

from tests.test_domain_retained_protocol import evidence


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

    def cached(self, installation_id, code, *, root=None, age=300):
        root = root or self.root
        before = evidence(self.root)
        stream = io.StringIO()
        with patch.object(Manager, "verify", side_effect=AssertionError("Unexpected active verification")), \
                patch.dict(os.environ, SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(self.root / "consent")), \
                redirect_stdout(stream):
            result = cli.main(["--project-root", str(root), "--format", "json", "status",
                               installation_id, "--max-age-seconds", str(age)])
            status = json.loads(stream.getvalue())
            self.assertEqual(result, code, status)
            assessed = datetime.fromisoformat(status["assessed_at"].replace("Z", "+00:00"))
            self.assertEqual(delivery.read_cached_status(root, installation_id, now=assessed,
                                                        max_age_seconds=age), status)
        self.assertEqual(evidence(self.root), before)
        return status

    def test_cached_status_distinguishes_missing_owner_from_unknown_installation(self):
        empty = self.root / "other"
        empty.mkdir()
        missing = self.cached("missing", 3, root=empty)
        self.assertFalse(missing["context_verified"])
        self.assertIn("repository_missing", missing["reason_codes"])
        self.assertEqual(list(empty.iterdir()), [])
        unknown = self.cached("missing", 3)
        self.assertTrue(unknown["context_verified"])
        self.assertIn("installation_unknown", unknown["reason_codes"])
        for root, identifier, age, code in (
                (None, "missing", 300, "invalid_context"), (empty, None, 300, "invalid_status_input"),
                (self.root, "", 300, "invalid_status_input"), (self.root, "missing", True, "invalid_status_policy")):
            with self.subTest(code=code), self.assertRaises(LifecycleError) as caught:
                delivery.read_cached_status(root, identifier, max_age_seconds=age)
            self.assertEqual(caught.exception.code, code)

    def test_cached_status_never_refreshes_or_reauthorizes_a_moved_target(self):
        plan = delivery.plan(self.manager, "install", source=self.source, target=self.target)
        receipt = delivery.apply_reviewed(self.manager, plan, approve_plan_id=plan["plan_id"])
        identifier = receipt["installation_id"]
        self.assertIn("never_verified", self.cached(identifier, 3)["reason_codes"])
        check = delivery.verify(self.manager, identifier)
        self.assertTrue(check["valid"])
        self.target.rename(self.root / "moved")
        cached = self.cached(identifier, 0)
        self.assertEqual(cached["verification_id"], check["verification_id"])
        self.assertEqual(cached["authorization_state"], "valid")
        observed = datetime.fromisoformat(cached["observed_at"].replace("Z", "+00:00"))
        stale = delivery.read_cached_status(self.root, identifier, now=observed + timedelta(seconds=301))
        self.assertEqual(stale["severity"], "warning")
        self.assertIn("observation_stale", stale["reason_codes"])
        self.assertFalse(delivery.verify(self.manager, identifier)["valid"])
        invalid = self.cached(identifier, 3)
        self.assertEqual(invalid["authorization_state"], "invalidated")
        self.assertEqual(invalid["grant_id"], cached["grant_id"])
        self.assertNotEqual(invalid["verification_id"], cached["verification_id"])

    def test_revocation_takes_precedence_over_a_previous_success(self):
        plan = delivery.plan(self.manager, "install", source=self.source, target=self.target)
        receipt = delivery.apply_reviewed(self.manager, plan, approve_plan_id=plan["plan_id"])
        identifier = receipt["installation_id"]
        self.assertTrue(delivery.verify(self.manager, identifier)["valid"])
        revoke = self.manager.plan("revoke", installation_id=identifier)
        self.manager.apply(revoke, approve_plan_id=revoke["plan_id"])
        status = self.cached(identifier, 3)
        self.assertEqual(status["authorization_state"], "revoked")
        self.assertIn("approval_revoked", status["reason_codes"])

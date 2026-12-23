from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace import routing
from tests import test_workspace_cli
from tests.test_workspace_service import WorkspaceFixture


class TestWorkspaceRouting(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.write_declaration(self.one, platforms=["codex"])
        self.write_declaration(self.two, platforms=["codex"])
        self.target = self.one / ".agents/skills/alpha"
        self.other = self.two / ".agents/skills/alpha"
        self.apply(self.service.plan())
        self.default = self.target.resolve()
        (self.source / "helper").write_text("H2")
        self.update = self.service.plan(["one"])
        self.apply(self.update)
        self.routed = self.target.resolve()

    def bind(self):
        return routing.bind(self.service, "one", self.update, self.update["plan_id"])

    def marker(self, target):
        return (target.resolve().parent.parent / "helper").read_text()

    def test_round_trip_approved_fixed_snapshots_no_recapture(self):
        self.assertEqual(self.bind()["mode"], "on")
        (self.source / "helper").write_text("UNREVIEWED H3")
        self.assertEqual(self.marker(self.target), "H2")
        for mode, marker in (("off", "H1"), ("on", "H2"), ("off", "H1"), ("on", "H2")):
            old_marker = self.marker(self.target)
            plan = routing.plan(self.service, "one", mode)
            self.assertEqual(plan["summary"]["changes"], 1)
            self.assertEqual(self.marker(self.target), old_marker)
            with self.assertRaises(LifecycleError):
                self.service.apply(plan, approve_plan_id="wrong")
            self.assertEqual(self.apply(plan)["status"], "completed")
            self.assertEqual(self.marker(self.target), marker)
            self.assertEqual(routing.status(self.service, "one")["mode"], mode)
            self.assertEqual(self.marker(self.other), "H1")
            self.assertEqual(self.apply(plan)["status"], "completed")
        noop = routing.plan(self.service, "one", "on")
        self.assertEqual(noop["summary"]["changes"], 0)
        self.assertEqual(self.apply(noop)["status"], "completed")
        self.assertTrue(self.service.verify()["valid"])

    def test_wrong_binding_and_install_plan_rejected(self):
        with self.assertRaises(LifecycleError):
            routing.bind(self.service, "one", self.update, "incorrect")
        with self.assertRaises(LifecycleError):
            routing.bind(self.service, "two", self.update, self.update["plan_id"])
        self.bind()
        self.write_declaration(self.one, platforms=["codex"], overrides={"alpha": None})
        with self.assertRaises(LifecycleError):
            routing.plan(self.service, "one", "off")

    def test_same_name_decoy_and_unrelated_update_block(self):
        self.bind()
        native = self.one / ".agents/skills/decoy"
        native.mkdir()
        (native/"SKILL.md").write_text("---\nname: alpha\ndescription: decoy\n---\n")
        self.assertEqual(routing.status(self.service, "one")["mode"], "unknown")
        with self.assertRaises(LifecycleError):
            routing.plan(self.service, "one", "off")
        self.assertTrue(native.is_dir())
        (native/"SKILL.md").unlink()
        native.rmdir()
        off = routing.plan(self.service, "one", "off")
        (self.source/"helper").write_text("H3")
        self.apply(self.service.plan(["one"]))
        self.assertNotEqual(self.apply(off)["status"], "completed")
        self.assertEqual(self.marker(self.target), "H3")
        self.assertEqual(routing.status(self.service, "one")["mode"], "unknown")

    def test_corrupt_retained_default_never_reconstructed(self):
        # This intentionally corrupts the retained immutable object in a disposable fixture.
        self.bind()
        helper = self.default.parent.parent / "helper"
        helper.chmod(0o644)
        helper.write_text("TAMPERED")
        with self.assertRaises(LifecycleError):
            routing.plan(self.service, "one", "off")
        self.assertEqual(self.marker(self.target), "H2")


class TestRoutingCli(WorkspaceFixture):
    def call(self, *args, **kwargs):
        return test_workspace_cli.TestWorkspaceCli.call(self, *args, **kwargs)

    def test_cli_bind_plan_apply_status(self):
        self.write_declaration(self.one, platforms=["codex"])
        initial = self.service.plan(["one"])
        self.apply(initial)
        (self.source / "helper").write_text("H2")
        path = self.root / "update.json"
        update = self.call("plan", "one", "--plan-out", path)
        self.call("apply", path, "--approve-plan-id", update["plan_id"])
        self.call("routing", "status", "one", expected=3)
        self.call("routing", "bind", "one", path, "--approve-plan-id", update["plan_id"])
        out = self.root/"off.json"
        off = self.call("routing", "plan", "one", "off", "--plan-out", out)
        self.call("apply", out, "--approve-plan-id", off["plan_id"])
        self.assertEqual(self.call("routing", "status", "one")["mode"], "off")


class TestMultipleRoutingInstallations(WorkspaceFixture):
    def test_partial_transition_resumes_without_replaying_completed_child(self):
        from unittest.mock import patch
        from skills_auditor.lifecycle.engine import Manager
        self.apply(self.service.plan(["one"]))
        (self.source/"helper").write_text("H2")
        update = self.service.plan(["one"])
        self.apply(update)
        routing.bind(self.service, "one", update, update["plan_id"])
        off = routing.plan(self.service, "one", "off")
        self.assertEqual(off["summary"]["changes"], 3)
        apply = Manager.apply
        counter = [0]
        def interrupt(instance, core, **kwargs):
            if core["operation"] == "rollback":
                counter[0] += 1
                if counter[0] == 2:
                    raise LifecycleError("fixture_failure", "synthetic interruption")
            return apply(instance, core, **kwargs)
        with patch.object(Manager, "apply", interrupt):
            self.assertEqual(self.apply(off)["status"], "partial")
        self.assertEqual(routing.status(self.service, "one")["mode"], "unknown")
        result = self.service.recover(off, mode="resume", approve_plan_id=off["plan_id"])
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(routing.status(self.service, "one")["mode"], "off")
        self.assertTrue(self.service.verify(["one"])["valid"])

    def test_active_set_drift_guard(self):
        from unittest.mock import Mock
        from skills_auditor.workspace.routing_node import check_active_set
        node, manager = Mock(), Mock()
        node._records.return_value = [{"installation_id": "fixture"}]
        manager.get_installation.return_value = {"state": "active"}
        with self.assertRaises(LifecycleError):
            check_active_set(node, {"workspace": "one", "routing_active_ids": []}, manager)

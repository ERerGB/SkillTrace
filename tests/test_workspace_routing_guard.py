"""Cooperating reader-turn leases and exact queued switch recovery."""
from pathlib import Path

from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace import routing
from skills_auditor.workspace.service import WorkspaceService
from tests.test_workspace_service import WorkspaceFixture


class TestRoutingGuard(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.write_declaration(self.one, platforms=["codex"])
        self.write_declaration(self.two, platforms=["codex"])
        self.apply(self.service.plan())
        self.target=self.one/".agents/skills/alpha"
        self.default=self.target.resolve()
        (self.source/"helper").write_text("H2")
        update=self.service.plan(["one"])
        self.apply(update)
        routing.bind(self.service,"one",update,update["plan_id"])
        self.routed=self.target.resolve()

    def begin(self,turn):
        return routing.turn_begin(self.service,"one","codex",turn)

    def confirm(self,reader,path=None):
        selected={r["installation_id"]:str(path or r["resolved_path"]) for r in reader["expected"]}
        return routing.turn_confirm(self.service,"one",reader["lease_id"],selected)

    def end(self,reader):
        return routing.turn_end(self.service,"one",reader["lease_id"])

    def status(self):
        return routing.status(self.service,"one")

    def resume(self,plan):
        return self.service.recover(plan,mode="resume",approve_plan_id=plan["plan_id"])

    def test_two_readers_queue_switch_fence_new_reader_and_refresh(self):
        a=self.begin("turn-a");b=self.begin("turn-b")
        self.assertEqual(self.begin("turn-a")["lease_id"],a["lease_id"])
        self.assertEqual(self.confirm(a)["status"],"confirmed")
        self.confirm(b)
        off=routing.plan(self.service,"one","off")
        self.assertEqual(self.apply(off)["status"],"pending")
        self.assertEqual(self.target.resolve(),self.routed)
        self.assertEqual(self.status()["guard"]["active_readers"],2)
        self.assertEqual(self.begin("turn-c")["status"],"pending")
        # Ordinary workspace writers also respect the active lease/queued route.
        (self.source/"helper").write_text("H3")
        self.assertNotEqual(self.apply(self.service.plan(["one"]))["status"],"completed")
        self.assertEqual(self.target.resolve(),self.routed)
        self.end(a);self.assertEqual(self.resume(off)["status"],"pending")
        self.assertEqual(self.target.resolve(),self.routed)
        self.end(b);self.assertEqual(self.resume(off)["status"],"completed")
        self.assertEqual(self.target.resolve(),self.default)
        self.assertIsNone(self.status()["guard"]["pending_plan_id"])
        c=self.begin("turn-c")
        with self.assertRaises(LifecycleError) as caught:
            self.confirm(c,self.routed/"SKILL.md")
        self.assertEqual(caught.exception.code,"routing_guard_selection")
        self.assertEqual(self.confirm(c)["status"],"confirmed")
        self.end(c)
        self.assertEqual(self.status()["guard"]["active_readers"],0)
        self.assertEqual((self.two/".agents/skills/alpha").resolve(),self.default)

    def test_cancel_queued_switch_never_replays_cancelled_approval(self):
        a=self.begin("turn-a");self.confirm(a)
        off=routing.plan(self.service,"one","off")
        self.assertEqual(self.apply(off)["status"],"pending")
        pending=self.status()["guard"]["pending_plan_id"]
        with self.assertRaises(LifecycleError):routing.cancel(self.service,"one","wrong-plan")
        self.assertEqual(routing.cancel(self.service,"one",pending)["status"],"cancelled")
        self.assertIsNone(self.status()["guard"]["pending_plan_id"])
        b=self.begin("turn-b");self.assertEqual(b["status"],"acquired")
        self.end(a);self.end(b)
        self.assertNotEqual(self.resume(off)["status"],"completed")
        self.assertEqual(self.target.resolve(),self.routed)

    def test_durable_lease_survives_controller_restart_and_bad_release(self):
        a=self.begin("turn-a");self.confirm(a)
        self.service=WorkspaceService(self.registry.root)
        self.assertEqual(self.status()["guard"]["active_readers"],1)
        with self.assertRaises(LifecycleError):
            routing.turn_end(self.service,"one","unknown-lease")
        with self.assertRaises(LifecycleError):
            routing.turn_end(self.service,"two",a["lease_id"])
        off=routing.plan(self.service,"one","off")
        self.assertEqual(self.apply(off)["status"],"pending")
        # A separate confirmed terminal signal, not elapsed time, releases.
        self.end(a)
        self.assertEqual(self.resume(off)["status"],"completed")

    def test_reader_cannot_be_confirmed_without_exact_set(self):
        a=self.begin("turn-a")
        with self.assertRaises(LifecycleError):
            routing.turn_confirm(self.service,"one",a["lease_id"],{})
        with self.assertRaises(LifecycleError):
            self.confirm(a,Path("relative/SKILL.md"))
        foreign=self.root/"foreign-same-snapshot"
        foreign.symlink_to(self.routed, target_is_directory=True)
        with self.assertRaises(LifecycleError):
            self.confirm(a,foreign/"SKILL.md")
        self.end(a)

    def test_same_physical_workspace_alias_cannot_escape_reader_guard(self):
        # Another registered alias for the same directory must not create a
        # different guard solely because its controller-facing name differs.
        a=self.begin("turn-a");self.confirm(a)
        self.service.register("alias","local",self.one,self.one/"skills-auditor.workspace.json")
        plan=self.service.plan(["alias"])
        # A foreign managed pointer might block earlier; either way alias
        # registration cannot replace bytes while the original is leased.
        if plan["status"]=="planned":
            self.assertNotEqual(self.apply(plan)["status"],"completed")
        self.assertEqual(self.target.resolve(),self.routed)
        self.end(a)

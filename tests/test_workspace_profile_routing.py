"""Exact, explicitly approved model/effort profiles reuse workspace transactions."""
import os
from unittest.mock import patch
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace import routing
from skills_auditor.workspace.service import WorkspaceService
from tests import test_workspace_cli
from tests.test_workspace_service import WorkspaceFixture


class TestProfileRouting(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.write_declaration(self.one, platforms=["codex"])
        self.write_declaration(self.two, platforms=["codex"])
        self.target = self.one/".agents/skills/alpha"
        self.sibling = self.two/".agents/skills/alpha"
        self.apply(self.service.plan())
        self.original = self.target.resolve()
        self.a = self.update("A-low")
        self.a_path = self.target.resolve()
        self.bind(self.a,"model-A","low")
        self.high = self.update("A-high")
        self.high_path = self.target.resolve()
        self.bind(self.high,"model-A","high")
        self.b = self.update("B-low")
        self.b_path = self.target.resolve()
        self.bind(self.b,"model-B","low")

    def update(self, marker):
        (self.source/"helper").write_text(marker)
        plan = self.service.plan(["one"])
        self.assertEqual(self.apply(plan)["status"],"completed")
        return plan

    def bind(self, plan, model, effort, use_default=False):
        return routing.bind_profile(self.service,"one",plan,plan["plan_id"],"codex",model,effort,use_default)

    def plan(self,model,effort,revision=None,allow_default=False):
        return routing.profile_plan(self.service,"one","codex",model,effort,revision,allow_default)

    def switch(self,model,effort,revision=None,allow_default=False):
        plan=self.plan(model,effort,revision,allow_default)
        self.assertEqual(self.apply(plan)["status"],"completed")
        return routing.status(self.service,"one")

    def begin(self,turn,model,effort,revision=None,allow_default=False):
        return routing.turn_begin(self.service,"one","codex",turn,model,effort,revision,allow_default)

    def confirm(self, reader, model, effort):
        selected={r["installation_id"]:r["resolved_path"] for r in reader["expected"]}
        return routing.turn_confirm(self.service,"one",reader["lease_id"],selected,model,effort)

    def end(self,reader):
        return routing.turn_end(self.service,"one",reader["lease_id"])

    def test_switch_two_axes_and_original_without_recapture(self):
        (self.source/"helper").write_text("unreviewed")
        for model,effort,path in (("model-A","low",self.a_path),("model-A","high",self.high_path),
                                  ("model-B","low",self.b_path),("model-A","low",self.a_path)):
            before=self.target.resolve()
            plan=self.plan(model,effort)
            self.assertEqual(self.target.resolve(),before)
            with self.assertRaises(LifecycleError):
                self.service.apply(plan,approve_plan_id="wrong")
            self.switch(model,effort)
            self.assertEqual(self.target.resolve(),path)
            self.assertEqual(self.sibling.resolve(),self.original)
        status=routing.status(self.service,"one")
        self.assertEqual(len(status["profiles"]),3)
        self.assertEqual(status["matching_profiles"][0]["model"],"model-A")
        with self.assertRaises(LifecycleError):
            self.plan("model-B","high")
        with self.assertRaises(LifecycleError):
            self.plan("model-A",None)
        with self.assertRaises(LifecycleError):
            routing.plan(self.service,"one","on")
        self.switch("model-B","high",allow_default=True)
        self.assertEqual(self.target.resolve(),self.original)
        self.assertEqual(routing.status(self.service,"one")["mode"],"off")
        lease=self.begin("fallback","model-B","high",allow_default=True)
        self.assertTrue(lease["profile_selection"]["fallback"])
        self.assertEqual(self.confirm(lease,"model-B","high")["status"],"confirmed")
        self.end(lease)
        # User can explicitly turn routing off for a known model too.
        with self.assertRaises(LifecycleError):
            self.begin("known", "model-A", "low")
        known = routing.turn_begin(self.service,"one","codex","known","model-A","low",use_default=True)
        self.assertTrue(known["profile_selection"]["fallback"])
        self.assertEqual(self.confirm(known,"model-A","low")["status"],"confirmed")
        self.end(known)

    def test_reader_fences_different_profile_switch_and_wrong_report(self):
        self.switch("model-A","low")
        reader=self.begin("turn-a","model-A","low")
        self.assertEqual(self.confirm(reader,"model-A","low")["status"],"confirmed")
        with self.assertRaises(LifecycleError) as mismatch:
            self.begin("turn-b","model-A","high")
        self.assertEqual(mismatch.exception.code,"routing_profile_switch_required")
        with self.assertRaises(LifecycleError):
            self.begin("turn-a","model-A","high")
        with self.assertRaises(LifecycleError) as changed:
            self.confirm(reader,"model-A","high")
        self.assertEqual(changed.exception.code,"routing_profile_changed")
        pending=self.plan("model-A","high")
        self.assertEqual(self.apply(pending)["status"],"pending")
        self.assertEqual(self.begin("turn-c","model-B","low")["status"],"pending")
        self.assertEqual(self.target.resolve(),self.a_path)
        # Across controller restart, the old reader stays until terminal release.
        self.service=WorkspaceService(self.registry.root)
        self.assertEqual(self.confirm(reader,"model-A","low")["status"],"confirmed")
        self.end(reader)
        self.assertEqual(self.service.recover(pending,mode="resume",approve_plan_id=pending["plan_id"])["status"],"completed")
        self.assertEqual(self.target.resolve(),self.high_path)
        high=self.begin("turn-high","model-A","high")
        with self.assertRaises(LifecycleError):
            routing.turn_confirm(self.service,"one",high["lease_id"],
                {r["installation_id"]:str(self.a_path/"SKILL.md") for r in high["expected"]},"model-A","high")
        self.assertEqual(self.confirm(high,"model-A","high")["status"],"confirmed")
        self.end(high)

    def test_rebind_preserves_history_and_rejects_stale_plan(self):
        self.switch("model-A","low")
        prev=self.plan("model-B","low")
        new=self.update("A-low-v2")
        self.bind(new,"model-A","low")
        new_path=self.target.resolve()
        self.assertNotEqual(new_path,self.a_path)
        with self.assertRaises(LifecycleError):
            self.service.apply(prev,approve_plan_id=prev["plan_id"])
        self.switch("model-A","low",self.a["plan_id"])
        self.assertEqual(self.target.resolve(),self.a_path)
        old=self.begin("old","model-A","low",self.a["plan_id"])
        self.end(old)
        self.switch("model-A","low")
        self.assertEqual(self.target.resolve(),new_path)
        self.switch("model-A","high")
        self.assertEqual(self.target.resolve(),self.high_path)
        self.switch("model-B","low")
        self.assertEqual(self.target.resolve(),self.b_path)
        self.assertEqual(len(routing.status(self.service,"one")["profile_history"]),4)

    def test_default_and_shared_profiles_are_explicit(self):
        self.switch("model-B","low")
        self.bind(self.b,"model-C","low")
        row=routing.status(self.service,"one")
        self.assertEqual({x["model"] for x in row["matching_profiles"]},{"model-B","model-C"})
        b=self.begin("b","model-B","low");c=self.begin("c","model-C","low")
        self.assertEqual(self.confirm(b,"model-B","low")["status"],"confirmed")
        self.assertEqual(self.confirm(c,"model-C","low")["status"],"confirmed")
        self.end(b);self.end(c)
        self.apply(routing.plan(self.service,"one","off"))
        self.bind(self.a,"original-model","low",True)
        self.switch("original-model","low")
        self.assertEqual(self.target.resolve(),self.original)
        self.assertEqual(routing.status(self.service,"one")["matching_profiles"][0]["model"],"original-model")

    def test_tampered_retained_bytes_or_unknown_active_set_fail_closed(self):
        self.switch("model-A","high")
        original_file=self.a_path.parent.parent/"helper"
        original_file.chmod(0o644)
        original_file.write_text("damaged")
        with self.assertRaises(LifecycleError):
            self.plan("model-A","low")
        self.assertEqual(self.target.resolve(),self.high_path)
        self.update("not-bound")
        with self.assertRaises(LifecycleError):
            self.plan("model-B","low")

    def test_profile_input_and_approval_rejected_without_writing(self):
        before=self.target.resolve()
        with self.assertRaises(LifecycleError):
            routing.bind_profile(self.service,"one",self.b,"bad-approval","codex","model-C","low")
        with self.assertRaises(LifecycleError):
            self.bind(self.b," model-C","low")
        with self.assertRaises(LifecycleError):
            routing.bind_profile(self.service,"one",self.b,self.b["plan_id"],"cursor","model-C","low")
        with self.assertRaises(LifecycleError):
            self.plan("model-A","low","missing-revision",allow_default=True)
        with self.assertRaises(LifecycleError):
            routing.profile_plan(self.service,"one","codex","model-A","low",self.a["plan_id"],use_default=True)
        with self.assertRaises(LifecycleError):
            self.bind(self.b,"model-C","low",True)
        self.assertEqual(before,self.target.resolve())

    def test_profile_admission_off_keeps_existing_profiles_and_safe_return(self):
        from skills_auditor.features import MODEL_PROFILE_ADMISSION
        path=self.registry.root/"routing"/"one.json"
        before=path.read_bytes()
        for value in ("0","invalid"):
            with patch.dict(os.environ,{MODEL_PROFILE_ADMISSION.environment:value}):
                with self.assertRaises(LifecycleError) as error:
                    self.bind(self.b,"model-C","low")
                self.assertEqual(error.exception.code,"feature_disabled")
                self.assertEqual(path.read_bytes(),before)
                self.assertEqual(self.target.resolve(),self.b_path)
        with patch.dict(os.environ,{MODEL_PROFILE_ADMISSION.environment:"0"}):
            self.switch("model-A","low")
            self.assertEqual(self.target.resolve(),self.a_path)
            self.assertEqual(self.apply(routing.plan(self.service,"one","off"))["status"],"completed")
            self.assertEqual(self.target.resolve(),self.original)
            self.assertEqual(path.read_bytes(),before)
        with patch.dict(os.environ,{MODEL_PROFILE_ADMISSION.environment:"1"}):
            self.switch("model-B","low")
            self.bind(self.b,"model-C","low")
            self.assertNotEqual(path.read_bytes(),before)

    def test_bad_profile_file_fails_instead_of_crashing(self):
        p=self.registry.root/"routing"/"one.json"
        p.write_text("[]")
        with self.assertRaises(LifecycleError) as err:
            routing.status(self.service,"one")
        self.assertEqual(err.exception.code,"workspace_contract")

    def test_no_unreviewed_intermediate_history_or_rebinding_with_live_reader(self):
        self.switch("model-A","low")
        active=self.begin("active","model-A","low")
        status=routing.status(self.service,"one")
        self.assertEqual(status["guard"]["readers"][0]["profile_selection"],active["profile_selection"])
        with self.assertRaises(LifecycleError):
            self.bind(self.a,"model-C","low")
        self.end(active)
        self.update("not-approved-as-profile")
        new=self.update("new-from-unreviewed-profile")
        with self.assertRaises(LifecycleError) as err:
            self.bind(new,"model-C","low")
        self.assertEqual(err.exception.code,"routing_profile_scope")

    def test_legacy_bind_cannot_discard_history(self):
        with self.assertRaises(LifecycleError):
            routing.bind(self.service,"one",self.b,self.b["plan_id"])
        self.assertEqual(len(routing.status(self.service,"one")["profiles"]),3)


class TestProfileRoutingCli(WorkspaceFixture):
    def call(self,*args,**kwargs):
        return test_workspace_cli.TestWorkspaceCli.call(self,*args,**kwargs)

    def test_named_profile_cli_and_legacy_migration(self):
        self.write_declaration(self.one,platforms=["codex"])
        self.apply(self.service.plan(["one"]))
        (self.source/"helper").write_text("H2")
        out=self.root/"update.json"
        p=self.call("plan","one","--plan-out",out)
        self.call("apply",out,"--approve-plan-id",p["plan_id"])
        self.call("routing","bind","one",out,"--approve-plan-id",p["plan_id"])
        self.call("routing","bind-profile","one",out,"--approve-plan-id",p["plan_id"],"--model","model-A","--effort","low")
        self.call("routing","turn-begin","one","--platform","codex","--turn-id","legacy",expected=3)
        reader=self.call("routing","turn-begin","one","--platform","codex","--turn-id","a","--model","model-A","--effort","low")
        args=[]
        for r in reader["expected"]:
            args.extend(["--selected",r["installation_id"]+"="+r["resolved_path"]])
        self.call("routing","turn-confirm","one","--lease-id",reader["lease_id"],"--model","model-A","--effort","high",*args,expected=3)
        self.call("routing","turn-confirm","one","--lease-id",reader["lease_id"],"--model","model-A","--effort","low",*args)
        self.call("routing","turn-end","one","--lease-id",reader["lease_id"])
        path=self.root/"default.json"
        plan=self.call("routing","profile-plan","one","--model","unknown","--effort","low","--allow-default","--plan-out",path)
        self.call("apply",path,"--approve-plan-id",plan["plan_id"])
        self.assertEqual(self.call("routing","status","one")["mode"],"off")

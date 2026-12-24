"""Historical resources/catalog audit helpers, run with the EXACT installed wheel.
Uses only owned synthetic project files, a fake catalog transport, and a local Git
fixture. No actual account, credentials, network, or host state.
"""
import json
import hashlib
import os
import shutil
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

def resource(phase, state):
    from skills_auditor.resource_scope import Scope, ScopeError
    a=state/"scope-a"; b=state/"scope-b"; env=state/"scope-env"
    def scope(root,key):
        return Scope(root,env,"scope-environment","v1",key,"migration-skill")
    one=scope(a,"one");two=scope(b,"two")
    if phase=="seed":
        for root,key,sc in [(a,"one",one),(b,"two",two)]:
            root.mkdir()
            (root/"DESIGN.md").write_text("context-"+key)
            sc.init("project-"+key,["DESIGN.md"])
            sc.write_private("draft.txt",("private-"+key).encode())
    outcome={
        "context-a":one.read_context()["contexts"][0]["text"]=="context-one",
        "context-b":two.read_context()["contexts"][0]["text"]=="context-two",
        "private-a":one.read_private("draft.txt")==b"private-one",
        "private-b":two.read_private("draft.txt")==b"private-two",
        "separate-scope-roots":one.resolve()["private_root"]!=two.resolve()["private_root"],
    }
    if phase=="verify":
        copied=state/"copied-scope-env"
        if copied.exists():shutil.rmtree(copied)
        shutil.copytree(env,copied)
        for name,fn in [
            ("foreign-private-read-denied",lambda:one.read_private("draft.txt",target=b)),
            ("foreign-private-write-denied",lambda:one.write_private("draft.txt",b"must-not-write",target=b)),
            ("wrong-generation-denied",lambda:Scope(a,env,"scope-environment","v2","one","migration-skill").resolve()),
            ("copied-state-denied-without-reenrollment",lambda:Scope(a,copied,"scope-environment","v1","one","migration-skill").resolve()),
        ]:
            try:fn()
            except ScopeError:outcome[name]=True
            else:outcome[name]=False
        shutil.rmtree(copied)
        outcome["denied-write-preserves-original"]=one.read_private("draft.txt")==b"private-one" and two.read_private("draft.txt")==b"private-two"
    return outcome

def catalog_fixture(phase,state):
    from skills_auditor.workspace import catalog
    from skills_auditor.workspace.common import PREFIX, seal
    from skills_auditor.workspace.sources import capture
    from skills_auditor.workspace.service import WorkspaceService
    from skills_auditor.lifecycle.common import LifecycleError
    path=state/"catalog-profile.json"
    bundle_path=state/"catalog-original.json";blob=state/"catalog-original.gz"
    names=("routing-alpha-fixture","routing-beta-fixture")
    if phase=="seed":
        catalog.enroll(path,"https://example.test","historical")
        source=state/"catalog-source";source.mkdir()
        for n in names:
            (source/n).mkdir()
            (source/n/"SKILL.md").write_text("---\nname: "+n+"\ndescription: historical fixture\n---\n")
        def git(*args):
            return subprocess.check_output(["git","-c","core.hooksPath=/dev/null","-c","commit.gpgsign=false","-C",str(source),*args],text=True).strip()
        git("init","-q");git("add",".");git("-c","user.name=fixture","-c","user.email=fixture@localhost","commit","-qm","fixture")
        packet=capture({"root":str(source),"kind":"git","commit":git("rev-parse","HEAD"),"repository":"https://github.com/example/historical-fixture","include":list(names),"entries":{n:n for n in names},"platforms":["codex"]})
        bundle={"schema":"skills-auditor-catalog/v1","workspace":"historical","items":{n:{"disposition":"available","source":"fixture"} for n in names},
                "attestation":{"names":len(names),"review_sha256":"a"*64,"entry_validator":"fixture"},
                "release":seal({"schema_version":PREFIX+"release/v1","sources":{"fixture":packet}},"release_id")}
        bundle_path.write_text(json.dumps(bundle));blob.write_bytes(catalog.encode(bundle))
        (state/"catalog-profile-sha").write_text(hashlib.sha256(path.read_bytes()).hexdigest())
    profile=catalog.profile_at(path);bundle=json.loads(bundle_path.read_text());wire=blob.read_bytes();pin=catalog.sha(wire)
    route="historical/releases/"+pin
    data={"me":b'{"workspace":"historical"}',"historical/current":json.dumps({"generation":1,"digest":pin}).encode(),
          route:json.dumps({"size":len(wire),"parts":1}).encode(),route+"/0":wire}
    def fetch(_profile,path,*args,**kwargs):
        if path not in data:
            from skills_auditor.workspace.common import fail
            fail("catalog_http","Historical Worker has no route.",http_status=404)
        return data[path]
    result={"profile-owner-only":path.stat().st_mode & 0o077==0,"catalog-wire-pin-stable":catalog.sha(catalog.encode(bundle))==pin}
    if phase=="verify" and hasattr(catalog,"FEATURE_ENV"):
        service=WorkspaceService(state/"registry")
        args=SimpleNamespace(catalog_command="plan",profile=path,pin=pin,workspaces=["catalog-history"],out=None)
        old_plan_path=state/"catalog-historical-plan.json"
        old_plan=json.loads(old_plan_path.read_text())
        def observed():
            v=service.verify(["catalog-history"])
            return {"valid":v["valid"],"identities":sorted([r["installation_id"],r["version_id"]] for r in v["targets"][0]["results"]),
                    "bytes":{n:hashlib.sha256((state/"catalog-history"/".agents/skills"/n/"SKILL.md").read_bytes()).hexdigest() for n in names}}
        result["previous-catalog-installed-ids-and-bytes-preserved"]=observed()==json.loads((state/"catalog-installed.json").read_text())
        before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (path,bundle_path,blob,old_plan_path)}
        result["historical-credential-byte-identical"]=before[path]==(state/"catalog-profile-sha").read_text()
        with patch.dict(os.environ,{}), patch.object(catalog,"fetch",side_effect=AssertionError("disabled path reached network")) as network:
            os.environ.pop(catalog.FEATURE_ENV,None)
            for op,call in [("plan",lambda:catalog.run(args,service)),("apply",lambda:service.apply(old_plan,approve_plan_id=old_plan["plan_id"])),("recover",lambda:service.recover(old_plan,mode="resume",approve_plan_id=old_plan["plan_id"])),("rollback",lambda:service.rollback(old_plan))]:
                try:call()
                except LifecycleError as err:result["default-off-"+op]=err.code=="catalog_disabled"
                else:result["default-off-"+op]=False
            # Existing locally retained, previously reviewed bytes can be re-planned
            # offline. This is explicit owner review, never a new subscription.
            exported=state/"catalog-local-retained.json"
            service.export_release(old_plan,exported)
            local=service.plan(["catalog-history"],release=json.loads(exported.read_text()))
            result["offline-retained-release-plan"]=local["status"]=="planned" and local["summary"]["changes"]==0
            result["offline-retained-release-apply"]=service.apply(local,approve_plan_id=local["plan_id"])["status"]=="completed"
            result["offline-retained-release-preserves-installation"]=observed()==json.loads((state/"catalog-installed.json").read_text())
            result["default-off-no-network"]=network.call_count==0
        result["existing-catalog-artifacts-unchanged"]=all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in before.items())
        with patch.dict(os.environ,{catalog.FEATURE_ENV:"1"}),patch.object(catalog,"fetch",side_effect=fetch):
            actual,receipt=catalog.resolve(profile,pin)
            result["explicit-opt-in-retained-pinned-read"]=actual==bundle and receipt["digest"]==pin
            try:catalog.run(args,service)
            except LifecycleError as err:result["legacy-catalog-plan-still-incompatible"]=err.code=="catalog_http" and err.details.get("http_status")==404
            else:result["legacy-catalog-plan-still-incompatible"]=False
        result["compatibility_legacy_catalog_deferred"]=True
        return result
    if phase=="verify":
        v=WorkspaceService(state/"registry").verify(["catalog-history"])
        outcome={"valid":v["valid"],"identities":sorted([r["installation_id"],r["version_id"]] for r in v["targets"][0]["results"]),
                 "bytes":{n:hashlib.sha256((state/"catalog-history"/".agents/skills"/n/"SKILL.md").read_bytes()).hexdigest() for n in names}}
        result["previous-catalog-installed-ids-and-bytes-preserved"]=outcome==json.loads((state/"catalog-installed.json").read_text())
    with patch.object(catalog,"fetch",side_effect=fetch):
        actual,receipt=catalog.resolve(profile,pin)
        result["historical-pinned-catalog-read"]=actual==bundle and receipt["digest"]==pin
        args=SimpleNamespace(catalog_command="plan",profile=path,pin=pin,workspaces=["catalog-history"],out=None)
        service=WorkspaceService(state/"registry")
        if phase=="seed":
            plan=catalog.run(args,service)
            result["legacy-catalog-plan-works"]=plan["status"]=="planned"
            (state/"catalog-historical-plan.json").write_text(json.dumps(plan))
            applied=service.apply(plan,approve_plan_id=plan["plan_id"])
            result["old-catalog-actual-install-completed"]=applied["status"]=="completed"
            verification=service.verify(["catalog-history"])
            outcome={"valid":verification["valid"],"identities":sorted([r["installation_id"],r["version_id"]] for r in verification["targets"][0]["results"]),
                     "bytes":{n:hashlib.sha256((state/"catalog-history"/".agents/skills"/n/"SKILL.md").read_bytes()).hexdigest() for n in names}}
            result["old-catalog-install-native-verify"]=outcome["valid"] and len(outcome["identities"])==len(names)
            (state/"catalog-installed.json").write_text(json.dumps(outcome))
        else:
            try:
                plan=catalog.run(args,service)
            except LifecycleError as err:
                expected=err.code=="catalog_http" and err.details.get("http_status")==404
                result["legacy-catalog-plan-blocks-safely"]=expected
                result["compatibility_legacy_catalog_blocked"]=expected
            else:
                result["legacy-catalog-plan-works"]=plan["status"]=="planned"
                result["compatibility_legacy_catalog_blocked"]=False
    return result


def handbook(phase,state):
    from skills_auditor import handbook_pilot as pilot
    from skills_auditor.observability import sensor_event_from_payload
    folder=state/"handbook";config_path=folder/"config.json"
    os.environ[pilot.CONFIG_ENV]=str(config_path)
    os.environ["SKILLS_AUDITOR_SKILL_TRACE"]="1"
    if phase=="seed":
        # From 0.14.4, a consenting historical pilot can only be seeded
        # through explicit product opt-in. The verify phase still tests the
        # default-off path independently, with no real state or credentials.
        try:
            from skills_auditor import features
        except ImportError:
            opt_in={}  # Older releases had no product flag.
        else:
            opt_in={features.HANDBOOK_PILOT.environment:"1"}
        with patch.dict(os.environ,opt_in):
            folder.mkdir();skill=folder/"SKILL.md"
            skill.write_text("---\nname: historical-handbook\ndescription: synthetic\n---\nFixture.\n")
            catalog=folder/"catalog.json"
            catalog.write_text(json.dumps([{"id":"repo/owned","maintenance_scope":"user_maintained","source_revision":"a"*40,
                 "sha256":hashlib.sha256(skill.read_bytes()).hexdigest(),"paths":[str(skill)]}]))
            config=pilot.initialize(catalog,folder/"db",path=config_path)
            artifact=folder/"artifact.json";artifact.write_text('{"synthetic":true}')
            for phase_name in ("PreToolUse","PostToolUse"):
                payload={"session_id":"historical-fixture","hook_event_name":phase_name,"tool_use_id":"read-1","cwd":str(folder),"tool_name":"Read","model":"fixture-model"}
                if phase_name=="PreToolUse":payload["tool_input"]={"file_path":str(skill)}
                else:payload["tool_response"]={"exit_code":0}
                pilot.observe_hook(sensor_event_from_payload(payload,provider="codex"),payload)
            pilot.record_outcome(config,"historical-fixture","repo/owned","completed","none","none",artifact,True)
            (folder/"report-before.json").write_text(json.dumps(pilot.report(config),sort_keys=True))
    config=pilot.read_config(config_path)
    actual=pilot.report(config)
    result={"historical-handbook-observation":actual["observed_sessions"]==1,
            "historical-handbook-outcome":len(actual["outcomes"])==1,
            "historical-handbook-report-identical":actual==json.loads((folder/"report-before.json").read_text())}
    if phase=="verify":
        try:from skills_auditor import features
        except ImportError:return result  # retained intermediate published release
        before=(config_path.read_bytes(),(folder/"db"/"pilot.sqlite3").read_bytes())
        payload={"session_id":"historical-new-session","hook_event_name":"PreToolUse","tool_use_id":"read-2","cwd":str(folder),"tool_name":"Read","tool_input":{"file_path":str(folder/"SKILL.md")}}
        with patch.dict(os.environ,{}):
            os.environ.pop(features.HANDBOOK_PILOT.environment,None)
            result["historical-handbook-default-off"]=not features.enabled(features.HANDBOOK_PILOT)
            result["historical-handbook-denies-new-observation"]=pilot.observe_hook(sensor_event_from_payload(payload,provider="codex"),payload) is None
            try:pilot.initialize(folder/"catalog.json",folder/"not-created",path=folder/"not-created.json")
            except features.FeatureDisabledError:result["historical-handbook-denies-new-init"]=True
            else:result["historical-handbook-denies-new-init"]=False
        result["historical-handbook-paused-data-byte-identical"]=before==(config_path.read_bytes(),(folder/"db"/"pilot.sqlite3").read_bytes())
        result["historical-handbook-no-new-state"]=not (folder/"not-created").exists() and not (folder/"not-created.json").exists()
    return result

def feature_flags(phase,state):
    from skills_auditor.skill_trace import set_enabled,read_settings
    path=state/"historical-plugin-consent.json"
    os.environ["SKILLS_AUDITOR_SKILL_TRACE_CONFIG"]=str(path)
    os.environ.pop("SKILLS_AUDITOR_SKILL_TRACE",None)
    fingerprint=state/"historical-plugin-consent.sha256"
    if phase=="seed":
        set_enabled(True)
        fingerprint.write_text(hashlib.sha256(path.read_bytes()).hexdigest())
    old=hashlib.sha256(path.read_bytes()).hexdigest()==fingerprint.read_text()
    result={"existing-plugin-consent-byte-identical":old,"existing-plugin-consent-effective":read_settings()["enabled"] is True}
    if phase=="verify":
        from skills_auditor import features
        with patch.dict(os.environ,{features.SKILL_TRACE_PLUGIN.environment:"0"}):
            prefs=read_settings()
            result["plugin-feature-off-preserves-user-consent"]=prefs["user_capture_enabled"] is True
            result["old-hook-effective-enabled-false"]=prefs["enabled"] is False
        with patch.dict(os.environ,{features.SKILL_TRACE_PLUGIN.environment:"1"}):
            result["explicit-feature-reenable-restores-consented-capture"]=read_settings()["enabled"] is True
        result["plugin-flag-never-writes-consent"]=hashlib.sha256(path.read_bytes()).hexdigest()==fingerprint.read_text()
        result["legacy-write-default-compatible"]=features.LEGACY_WRITES.default
        result["catalog-default-paused"]=not features.HOSTED_CATALOG.default
    return result

if __name__=="__main__":
    section,phase,root=sys.argv[1:]
    print(json.dumps({"scope":resource,"catalog":catalog_fixture,"handbook":handbook,"flags":feature_flags}[section](phase,Path(root)),sort_keys=True))

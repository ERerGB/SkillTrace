"""Installed candidate profiles: exact model × effort, reversible versions and safe host turns.

Only inert synthetic fixtures. A cooperating client verifies its requested host
settings, obtains/validates a lease and actual native read; no autonomous model
choice, provider-side model attestation or uncooperative host interception.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time

from runtime_routing_extended import Fixture, NAMES, Session, markers, revision
from runtime_routing_guard import verify_wheel

VARIANTS=("DEFAULT","A_LOW","A_OTHER","B_LOW")


def exercise(root,cli,model_a,model_b,effort_a,effort_b,runtime,save):
    f=Fixture(Path(root).resolve(),cli)
    source=root/"source";source.mkdir()
    revision(source,"DEFAULT");f.source("fixture",source,NAMES)
    primary=f.workspace("primary",["fixture"]);sibling=f.workspace("sibling",["fixture"])
    f.deploy("primary","sibling")
    checks=[];data={"group":"named-profile-routing","runtime_requested":runtime,
        "profiles":[[model_a,effort_a],[model_a,effort_b],[model_b,effort_a]],
        "requested_models":[model_a,model_b],"efforts":[effort_a,effort_b],"checks":checks,"turns":[],"status":"running"}
    def check(step,expected,observed):
        ok=type(expected)==type(observed) and expected==observed
        checks.append({"step":step,"expected":expected,"observed":observed,"status":"passed" if ok else "failed"})
        save(data)
        if not ok:raise AssertionError(step)
    def versions(key):
        rows=f.call("verify",key)["targets"][0]["results"]
        return {x["installation_id"]:x["version_id"] for x in rows}
    baseline=versions("primary");sibling_original=versions("sibling")
    configurations={"DEFAULT":baseline}; plans={}
    for label,model,effort in [("A_LOW",model_a,effort_a),("A_OTHER",model_a,effort_b),("B_LOW",model_b,effort_a)]:
        revision(source,label);p,fp=f.deploy("primary")
        bound=f.call("routing","bind-profile","primary",fp,"--approve-plan-id",p["plan_id"],"--model",model,"--effort",effort)
        configurations[label]=versions("primary");plans[label]=p["plan_id"]
        check(label+"-installation-identities-stable",sorted(baseline),sorted(configurations[label]))
        check(label+"-different-version-set",True,configurations[label]!=baseline)
        check(label+"-matching-profile",True,any(r["model"]==model and r["effort"]==effort for r in bound["matching_profiles"]))
    check("three-distinct-selected-version-sets",3,len({tuple(sorted(configurations[n].items())) for n in VARIANTS[1:]}))
    check("unmatched-not-silently-selected","routing_profile_missing",
          f.call("routing","profile-plan","primary","--model","not-approved","--effort",effort_a,
                 "--plan-out",root/"unknown.json",expected=3)["code"])

    def route(model,effort,*,allow_default=False,use_default=False):
        fp=root/"switch.json";args=["routing","profile-plan","primary","--model",model,"--effort",effort,"--plan-out",fp]
        if allow_default:args.append("--allow-default")
        if use_default:args.append("--use-default")
        return f.call(*args),fp
    def apply(p,fp,status="completed"):
        value=f.call("apply",fp,"--approve-plan-id",p["plan_id"])
        check("apply-"+str(len(checks)),status,value["status"])
    def select(model,effort,label,**opts):
        p,fp=route(model,effort,**opts)
        apply(p,fp)
        check(label+"-exact-version-set",configurations[label],versions("primary"))
        check(label+"-other-workspace-unchanged",sibling_original,versions("sibling"))
    def begin(model,effort,tid,expected=0,**opts):
        args=["routing","turn-begin","primary","--platform","codex","--turn-id",tid,"--model",model,"--effort",effort]
        if opts.get("allow_default"):args.append("--allow-default")
        if opts.get("use_default"):args.append("--use-default")
        return f.call(*args,expected=expected)
    def confirm(reader,model,effort,selections=None,expected=0):
        args=["routing","turn-confirm","primary","--lease-id",reader["lease_id"],"--model",model,"--effort",effort]
        for row in reader["expected"]:
            sel=selections[row["name"]] if selections else row["resolved_path"]
            args.extend(["--selected",row["installation_id"]+"="+sel])
        return f.call(*args,expected=expected)
    def end(reader):return f.call("routing","turn-end","primary","--lease-id",reader["lease_id"])
    def ref(name):return (f.native(primary,name)/"references/marker.txt").read_text()
    def turn(model,effort,label,stage,**opts):
        reader=begin(model,effort,stage,**opts)
        check(stage+"-lease-profile",[model,effort],[reader["profile_selection"]["model"],reader["profile_selection"]["effort"]])
        if not runtime:
            check(stage+"-verified-native-paths","confirmed",confirm(reader,model,effort)["status"])
            check(stage+"-exact-reference-bytes",True,all(ref(n)==markers(n,label)[1] for n in NAMES))
            end(reader);return
        app=Session(primary,model,effort)
        try:
            app.start()
            check(stage+"-host-settings",{"model":model,"effort":effort},app.effective)
            selections={n:app.selection(n,True) for n in NAMES}
            check(stage+"-verified-native-paths","confirmed",confirm(reader,model,effort,selections)["status"])
            observed=app.turn(NAMES[0],selections[NAMES[0]],label,stage,"named-profile",variants=VARIANTS)
            observed["lease_profile"]=reader["profile_selection"];data["turns"].append(observed);save(data)
            check(stage+"-terminal","completed",observed["status"])
            check(stage+"-exact-reference-and-rule",True,observed["ref_verified"] and observed["answer_matches"])
            check(stage+"-no-reported-reroute",False,observed["reported_reroute"])
        finally:
            app.close();end(reader)

    select(model_a,effort_a,"A_LOW");turn(model_a,effort_a,"A_LOW","model-a-low")
    readers=[begin(model_a,effort_a,"reader-"+str(i)) for i in range(2)]
    check("different-profile-refused-before-switch","routing_profile_switch_required",
          begin(model_a,effort_b,"wrong-profile",expected=3)["code"])
    apps=[]
    try:
        if runtime:
            for i in range(2):
                app=Session(primary,model_a,effort_a);apps.append(app);app.start()
                check("concurrent-reader-host-"+str(i),{"model":model_a,"effort":effort_a},app.effective)
                check("reader-confirm-"+str(i),"confirmed",confirm(readers[i],model_a,effort_a,
                      {n:app.selection(n,True) for n in NAMES})["status"])
        else:
            for r in readers:confirm(r,model_a,effort_a)
        check("changed-effort-before-dispatch-refused","routing_profile_changed",confirm(readers[0],model_a,effort_b,expected=3)["code"])
        p,fp=route(model_a,effort_b)
        if runtime:
            first=[threading.Event(),threading.Event()];finished=[threading.Event(),threading.Event()]
            barrier=primary/"profile-reader-barrier"
            def read_twice(i):
                app,n=apps[i],NAMES[i];rel=".agents/skills/"+n+"/references/marker.txt"
                old=markers(n,"A_LOW")[1];new=markers(n,"A_OTHER")[1]
                cmd=f"cat {rel}; for i in $(seq 1 100); do [ -f profile-reader-barrier ] && break; sleep 0.25; done; cat {rel}"
                app.id+=1;rid=app.id;pid="profile-read-"+str(i)
                app.send({"id":rid,"method":"command/exec","params":{"command":["/bin/sh","-c",cmd],"cwd":str(primary),"processId":pid,
                  "streamStdoutStderr":True,"sandboxPolicy":{"type":"readOnly","networkAccess":False},"timeoutMs":40000,"outputBytesCap":8192}})
                out=bytearray();code=None;deadline=time.monotonic()+55
                try:
                    while True:
                        ev=app.event(deadline)
                        if ev.get("id")==rid and "method" not in ev:
                            code=ev.get("result",{}).get("exitCode");break
                        if ev.get("method")=="command/exec/outputDelta" and ev["params"].get("processId")==pid and ev["params"].get("stream")=="stdout":
                            out.extend(base64.b64decode(ev["params"].get("deltaBase64","")))
                            if old.encode() in out:first[i].set()
                finally:finished[i].set()
                return {"exit":code,"prior_count":out.count(old.encode()),"new_count":out.count(new.encode())}
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs=[pool.submit(read_twice,i) for i in range(2)]
                try:
                    deadline=time.monotonic()+20
                    while time.monotonic()<deadline and not any(e.is_set() for e in finished):
                        if all(e.is_set() for e in first):break
                        time.sleep(.05)
                    check("two-real-app-server-reads-in-flight",True,all(e.is_set() for e in first) and not any(e.is_set() for e in finished))
                    apply(p,fp,"pending")
                    check("new-other-profile-turn-waits","pending",begin(model_b,effort_a,"waiting")["status"])
                finally:barrier.touch()
                for i,job in enumerate(jobs):check("reader-"+str(i)+"-never-mixes-profile",{"exit":0,"prior_count":2,"new_count":0},job.result())
        else:
            apply(p,fp,"pending")
            check("new-other-profile-turn-waits","pending",begin(model_b,effort_a,"waiting")["status"])
        end(readers[0]);check("one-reader-still-holds-old-profile","pending",f.call("recover",fp,"--mode","resume","--approve-plan-id",p["plan_id"])["status"])
        check("before-last-release-unchanged",configurations["A_LOW"],versions("primary"))
        end(readers[1]);check("all-readers-ended-apply","completed",f.call("recover",fp,"--mode","resume","--approve-plan-id",p["plan_id"])["status"])
        check("switch-applied-exact-new-profile",configurations["A_OTHER"],versions("primary"))
    finally:
        for app in apps:app.close()
    turn(model_a,effort_b,"A_OTHER","model-a-other-effort")
    select(model_b,effort_a,"B_LOW");turn(model_b,effort_a,"B_LOW","model-b-low")
    select(model_a,effort_a,"A_LOW");turn(model_a,effort_a,"A_LOW","return-model-a-low")
    select(model_b,effort_b,"DEFAULT",allow_default=True)
    turn(model_b,effort_b,"DEFAULT","unmatched-profile-approved-default",allow_default=True)
    # The user may also explicitly turn routing OFF for a known profile.
    turn(model_a,effort_a,"DEFAULT","known-profile-explicit-default",use_default=True)
    check("no-active-readers",0,f.call("routing","status","primary")["guard"]["active_readers"])
    check("other-workspace-version-set-preserved",sibling_original,versions("sibling"))
    data["status"]="passed" if runtime else "passed-offline";save(data)
    return data


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli",type=Path,required=True);p.add_argument("--wheel",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--model-a");p.add_argument("--model-b");p.add_argument("--effort-a",default="low");p.add_argument("--effort-b",default="medium")
    a=p.parse_args()
    if (bool(a.model_a)!=bool(a.model_b)) or (a.model_a and a.model_a==a.model_b) or a.effort_a==a.effort_b:
        p.error("select distinct models and distinct thinking levels, or omit both for offline")
    sha=verify_wheel(a.cli.resolve(),a.wheel.resolve())
    def save(data):
        data["wheel_sha256"]=sha
        a.out.write_text(json.dumps(data,indent=2)+"\n")
    with tempfile.TemporaryDirectory(prefix="skilltrace-profiles-") as d:
        result=exercise(Path(d),a.cli.resolve(),a.model_a or "fixture-model-a",a.model_b or "fixture-model-b",a.effort_a,a.effort_b,bool(a.model_a),save)
        print(result["status"],len(result["checks"]),"checks",flush=True)


if __name__=="__main__":main()

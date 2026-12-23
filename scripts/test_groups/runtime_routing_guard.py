"""Cooperating App Server adapter acceptance for safe routing transitions.

Two actual App Server read-only command streams hold durable turn leases.
Switch is queued after both old markers are observed; neither command should
see the new marker. After terminal signals, resume the reviewed switch, force
a native catalog refresh/reselect, reject the old selector and run a new turn.
No upstream Skill, user data, or noncooperating desktop client is involved.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import zipfile

from runtime_routing_extended import Fixture, NAMES, Session, markers, revision


def verify_wheel(cli,wheel):
    installed=Path(subprocess.check_output([str(cli.parent/"python"),"-c","import skills_auditor; print(skills_auditor.__file__)"],
                                           cwd="/tmp",text=True).strip()).parent.parent
    with zipfile.ZipFile(wheel) as archive:
        for n in archive.namelist():
            if n.startswith("skills_auditor/") and n.endswith(".py"):
                assert (installed/n).read_bytes()==archive.read(n), "installed wheel source differs"
    return hashlib.sha256(wheel.read_bytes()).hexdigest()


def exercise(root,cli,model,effort,save):
    root=Path(root).resolve()
    f=Fixture(root,cli);source=root/"source";source.mkdir()
    revision(source,"DEFAULT");f.source("fixture",source,NAMES)
    project=f.workspace("primary",["fixture"]);sibling=f.workspace("sibling",["fixture"])
    f.deploy("primary","sibling");revision(source,"ROUTED");p,path=f.deploy("primary")
    profile=f.bind("primary",p,path)
    ids=sorted(x["installation_id"] for x in profile["bindings"])
    apps=[Session(project,model,effort) for _ in NAMES]
    checks=[]; data={"kind":"cooperating App Server managed-turn lease", "requested_model":model,
        "requested_effort":effort,"checks":checks,"status":"running"}
    def check(label,expected,observed):
        ok=type(expected)==type(observed) and expected==observed
        checks.append({"step":label,"expected":expected,"observed":observed,"status":"passed" if ok else "failed"})
        save(data)
        if not ok: raise AssertionError(label)
    def begin(id):
        return f.call("routing","turn-begin","primary","--platform","codex","--turn-id",id)
    def confirm(reader, selections, expected=0):
        argv=[]
        for row in reader["expected"]:
            argv.extend(["--selected",row["installation_id"]+"="+selections[row["name"]]])
        return f.call("routing","turn-confirm","primary","--lease-id",reader["lease_id"],*argv,expected=expected)
    def end(reader):
        return f.call("routing","turn-end","primary","--lease-id",reader["lease_id"])
    def current():
        return f.call("routing","status","primary")
    def ref(workspace,name):
        return (workspace/".agents/skills"/name/"references/marker.txt").read_text()
    def selectors(app):
        return {name:app.selection(name,True) for name in NAMES}
    def resume(plan,file):
        return f.call("recover",file,"--mode","resume","--approve-plan-id",plan["plan_id"])
    first=[threading.Event(),threading.Event()]
    done=[threading.Event(),threading.Event()]
    barrier=project/"routing-guard-barrier"

    def probe(i):
        app,name=apps[i],NAMES[i]
        old=markers(name,"ROUTED")[1];new=markers(name,"DEFAULT")[1]
        reference=".agents/skills/"+name+"/references/marker.txt"
        cmd=f"cat {reference}; for i in $(seq 1 100); do [ -f routing-guard-barrier ] && break; sleep 0.25; done; cat {reference}"
        app.id+=1;rid=app.id;pid="guard-command-"+str(i)
        app.send({"id":rid,"method":"command/exec","params":{
            "command":["/bin/sh","-c",cmd],"cwd":str(project),"processId":pid,
            "streamStdoutStderr":True,"sandboxPolicy":{"type":"readOnly","networkAccess":False},
            "timeoutMs":40000,"outputBytesCap":8192}})
        raw=bytearray();deadline=time.monotonic()+55;status=None
        try:
            while True:
                event=app.event(deadline)
                if event.get("id")==rid and "method" not in event:
                    status="request-error" if "error" in event else event.get("result",{}).get("exitCode")
                    break
                if event.get("method")=="command/exec/outputDelta" and event.get("params",{}).get("processId")==pid:
                    item=event["params"]
                    if item.get("stream")=="stdout":
                        raw.extend(base64.b64decode(item.get("deltaBase64","")))
                        if old.encode() in raw:first[i].set()
        finally:done[i].set()
        text=raw.decode("utf-8","replace")
        return {"exit":status,"old_count":text.count(old),"default_count":text.count(new)}

    readers=[]
    try:
        for i,app in enumerate(apps):
            reader=begin("initial-"+str(i));check("reader-acquire-"+str(i),"acquired",reader["status"])
            readers.append(reader);app.start()
        cached=[selectors(app) for app in apps]
        for i,reader in enumerate(readers):
            check("native-confirm-"+str(i),"confirmed",confirm(reader,cached[i])["status"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(probe,i) for i in range(2)]
            try:
                deadline=time.monotonic()+20
                while time.monotonic()<deadline and not any(e.is_set() for e in done):
                    if all(e.is_set() for e in first):break
                    time.sleep(.05)
                check("both-real-command-streams-waiting",True,all(e.is_set() for e in first) and not any(e.is_set() for e in done))
                file=root/"off-plan.json"
                off=f.call("routing","plan","primary","off","--plan-out",file)
                queued=f.call("apply",file,"--approve-plan-id",off["plan_id"])
                check("active-readers-queue-writer","pending",queued["status"])
                check("no-pointer-change-while-reading",True,all(ref(project,n)==markers(n,"ROUTED")[1] for n in NAMES))
                check("new-turn-must-wait","pending",begin("new-while-pending")["status"])
            finally:
                barrier.touch()
            outcomes=[future.result() for future in futures]
        for i,outcome in enumerate(outcomes):
            check("read-only-command-"+str(i),{"exit":0,"old_count":2,"default_count":0},outcome)
        end(readers[0]);check("one-reader-still-blocks","pending",resume(off,file)["status"])
        end(readers[1]);check("all-readers-ended-apply","completed",resume(off,file)["status"])
        check("default-active",True,all(ref(project,n)==markers(n,"DEFAULT")[1] for n in NAMES))
        state=current();check("same-installation-ids",ids,sorted(b["installation_id"] for b in state["bindings"]))
        check("siblings-unchanged",True,all(ref(sibling,n)==markers(n,"DEFAULT")[1] for n in NAMES))
        check("no-pending-writer",None,state["guard"]["pending_plan_id"])
        reader=begin("default-next-turn");check("next-lease-acquired","acquired",reader["status"])
        check("cached-selector-refused","routing_guard_selection",confirm(reader,cached[0],3)["code"])
        active=selectors(apps[0]);check("refreshed-selector-confirmed","confirmed",confirm(reader,active)["status"])
        observation=apps[0].turn(NAMES[0],active[NAMES[0]],"DEFAULT","off","guard-refreshed")
        data["off_turn"]=observation;save(data)
        check("actual-off-reference",True,observation.get("ref_verified"))
        check("actual-off-rule-and-reference",True,observation.get("answer_matches"))
        end(reader)
        back=root/"on-plan.json";on=f.call("routing","plan","primary","on","--plan-out",back)
        check("idle-writer-completes","completed",f.call("apply",back,"--approve-plan-id",on["plan_id"])["status"])
        reader=begin("routed-next-turn");active=selectors(apps[1])
        check("routed-new-selection-confirmed","confirmed",confirm(reader,active)["status"])
        observation=apps[1].turn(NAMES[1],active[NAMES[1]],"ROUTED","on","guard-refreshed")
        data["on_turn"]=observation;save(data)
        check("actual-on-reference",True,observation.get("ref_verified"))
        check("actual-on-rule-and-reference",True,observation.get("answer_matches"))
        end(reader)
        check("all-leases-released",0,current()["guard"]["active_readers"])
        data["status"]="passed";save(data)
        return data
    finally:
        for app in apps:app.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli",type=Path,required=True);p.add_argument("--wheel",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--model",default="gpt-6.3-astra")
    p.add_argument("--effort",default="low")
    a=p.parse_args();sha=verify_wheel(a.cli.resolve(),a.wheel.resolve())
    def save(data):
        data["wheel_sha256"]=sha
        a.out.write_text(json.dumps(data,indent=2)+"\n")
    with tempfile.TemporaryDirectory(prefix="st-routing-guard-") as d:
        result=exercise(Path(d),a.cli.resolve(),a.model,a.effort,save)
        print(result["status"],len(result["checks"]),"checks",flush=True)


if __name__=="__main__":main()

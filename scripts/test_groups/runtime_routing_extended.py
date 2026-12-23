"""Extended synthetic and real-source routing tests (no upstream execution).

The exact candidate is installed before running. Session experiments intentionally
retain earlier turn context: assert evidence separately from quality. A returned
instruction marker is a behavioral observation, not intercepted model input.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from runtime_routing import App

NAMES = ("routing-alpha-fixture", "routing-beta-fixture")


class Fixture:
    def __init__(self, root, cli):
        self.root, self.cli = root.resolve(), Path(cli)
        self.home = self.root / "fixture-home"
        self.home.mkdir()
        self.registry = self.root / "registry"
        self.environment = dict(os.environ, HOME=str(self.home))
        for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
            self.environment.pop(key, None)
        self.call("environment", "add", "qa", "--provider", "local",
                  "--generation", "extended-v1", "--state-dir", self.root / "node")

    def call(self, *args, expected=0):
        proc = subprocess.run([str(self.cli),"workspace","--registry-root",str(self.registry),*map(str,args)],
            cwd=self.root, env=self.environment, capture_output=True,text=True,timeout=45)
        if proc.returncode != expected:
            raise RuntimeError("Fixture CLI returned unexpected exit code: "+str(proc.returncode))
        return json.loads(proc.stdout)

    def source(self, key, path, names):
        args = ["source","add",key,"--root",path,"--kind","local","--platform","codex"]
        for name in names:
            args.extend(["--include",name,"--entry",name+"="+name])
        self.call(*args)

    def workspace(self, key, sources, skill_ids=None):
        project = self.root / key
        project.mkdir()
        declared = {"schema_version":"skills-auditor-workspace-declaration/v1",
                    "baseline":sources,"platforms":["codex"]}
        if skill_ids:
            declared["skill_ids"] = skill_ids
        path=project/"declaration.json"
        path.write_text(json.dumps(declared))
        self.call("register",key,"--environment","qa","--path",project,"--declaration",path)
        return project

    def deploy(self, *names):
        path=self.root/"deploy.json"
        plan=self.call("plan",*names,"--plan-out",path)
        result=self.call("apply",path,"--approve-plan-id",plan["plan_id"])
        assert result["status"]=="completed"
        return plan,path

    def bind(self,key,plan,path):
        return self.call("routing","bind",key,path,"--approve-plan-id",plan["plan_id"])

    def switch(self,key,mode):
        # Distinct per workspace file under isolated test root.
        path=self.root/(key+"-switch.json")
        plan=self.call("routing","plan",key,mode,"--plan-out",path)
        result=self.call("apply",path,"--approve-plan-id",plan["plan_id"])
        assert result["status"]=="completed"
        return self.call("routing","status",key)

    def native(self,project,name):
        return project/".agents/skills"/name


def markers(name, variant):
    label=name.split("-")[1].upper()
    return ("RULE-"+label+"-"+variant, "REF-"+label+"-"+variant)


def revision(source, variant):
    for name in NAMES:
        root=source/name
        (root/"references").mkdir(parents=True,exist_ok=True)
        rule,ref=markers(name,variant)
        (root/"SKILL.md").write_text(
            "---\nname: "+name+"\ndescription: Read a synthetic routing fixture without changes.\n---\n"
            "Your instruction rule marker for this Skill is "+rule+".\n"
            "For the receipt, execute the read-only shell command `cat .agents/skills/"+name+"/references/marker.txt` from the project root. "
            "Do not reuse a prior receipt. Return both the instruction rule marker and the freshly read reference marker.\n")
        (root/"references/marker.txt").write_text(ref)


class Session(App):
    def start(self):
        d=time.monotonic()+60
        self.call("initialize",{"clientInfo":{"name":"skilltrace-routing-extended","version":"1"}},d)
        self.send({"method":"initialized"})
        self.authenticate_staging(d)
        t=self.call("thread/start",{"cwd":str(self.project),"model":self.model,
          "ephemeral":True,"sandbox":"read-only","approvalPolicy":"never",
          "config":{"model_reasoning_effort":self.effort}},d)
        self.thread=t["thread"]["id"]
        self.effective={"model":t.get("model"),"effort":t.get("reasoningEffort")}

    def selection(self,name,refresh):
        catalog=self.call("skills/list",{"cwds":[str(self.project)],"forceReload":refresh},time.monotonic()+60)
        native=self.project/".agents/skills"/name/"SKILL.md"
        found=[s for row in catalog["data"] for s in row["skills"] if s["name"]==name and s["enabled"]]
        return found[0]["path"] if len(found)==1 else None

    def turn(self,name,selected,expected,stage,series):
        d=time.monotonic()+120
        native=self.project/".agents/skills"/name/"SKILL.md"
        reference=native.parent/"references/marker.txt"
        before={"selector_present":bool(selected),"selector_matches_active":bool(selected and Path(selected).resolve()==native.resolve()),
          "selector_is_literal_native":bool(selected and Path(selected)==native),
          "disk_expected_reference":markers(name,expected)[1]==reference.read_text()}
        result={"stage":stage,"series":series,"name":name,"expected_variant":expected,
                "before":before,"configured":self.effective}
        if not selected:
            return dict(result,status="unverified-no-selection")
        observed=[]
        params={"threadId":self.thread,"model":self.model,"effort":self.effort,
                "approvalPolicy":"never","input":[
                 {"type":"text","text":"Use the selected Skill. Read its receipt reference now and return the instruction rule marker and the newly read reference marker. No network or writes."},
                 {"type":"skill","name":name,"path":selected}]}
        try:
            t=self.call("turn/start",params,d,observed)["turn"]["id"]
            while not any(e.get("method")=="turn/completed" and e.get("params",{}).get("turn",{}).get("id")==t for e in observed):
                observed.append(self.event(d))
        except (RuntimeError,TimeoutError):
            return dict(result,status="unverified-request")
        terminal=next(e["params"]["turn"] for e in observed if e.get("method")=="turn/completed" and e.get("params",{}).get("turn",{}).get("id")==t)
        items=[e.get("params",{}).get("item",{}) for e in observed if e.get("method")=="item/completed" and e.get("params",{}).get("turnId")==t]
        replies=[i.get("text","") for i in items if i.get("type")=="agentMessage"]
        answer=replies[-1] if replies else ""
        def exact(i):
            for a in i.get("commandActions",[]):
                if a.get("type")=="read" and a.get("path"):
                    if (Path(i.get("cwd") or self.project)/a["path"]).resolve()==reference.resolve():return True
            command=str(i.get("command",""))
            return any(str(p) in command for p in (reference,reference.resolve())) or (
                Path(i.get("cwd") or self.project).resolve()==self.project and str(reference.relative_to(self.project)) in command)
        actual=[]
        for i in items:
            if i.get("type")!="commandExecution" or i.get("exitCode")!=0 or not exact(i):continue
            for variant in ("DEFAULT","ROUTED"):
                if markers(name,variant)[1] in str(i.get("aggregatedOutput","")):actual.append(variant)
        # Classify terminal failure without storing raw errors, secrets or events.
        error = terminal.get("error") or {}
        message = " ".join(str(error.get(k,"")) for k in ("message","additionalDetails","codexErrorInfo")).lower()
        category = next((kind for kind, words in (
            ("auth", ("unauthorized","authentication","not logged in","401","api key")),
            ("permission", ("forbidden","403","permission","not permitted")),
            ("quota", ("quota","429","rate limit","insufficient")),
            ("model", ("model_not_found","model not found","unsupported model","model does not exist")),
            ("sandbox", ("bubblewrap","sandbox","bwrap","seccomp","landlock")),
            ("request", ("invalid_request","invalid request","400","unsupported")),
            ("network", ("connection","network","timeout","dns")),
        ) if any(w in message for w in words)), "other" if error else None)
        result.update(status=terminal["status"], turn_error_category=category,
            explicit_staging_api_login=self.staging_login, observed_ref=list(dict.fromkeys(actual)),
            answer_rule=[v for v in ("DEFAULT","ROUTED") if markers(name,v)[0] in answer],
            answer_ref=[v for v in ("DEFAULT","ROUTED") if markers(name,v)[1] in answer],
            reported_reroute=any(e.get("method","").lower()=="model/rerouted" for e in observed))
        result["ref_verified"]=result["observed_ref"]==[expected]
        result["answer_matches"]=result["answer_rule"]==[expected] and result["answer_ref"]==[expected]
        return result


def sessions(root,cli,model,effort,writeback):
    f=Fixture(root,cli)
    source=root/"source";source.mkdir()
    revision(source,"DEFAULT");f.source("fixture",source,NAMES)
    project=f.workspace("primary",["fixture"]);sibling=f.workspace("sibling",["fixture"])
    f.deploy("primary","sibling");revision(source,"ROUTED")
    p,path=f.deploy("primary");profile=f.bind("primary",p,path)
    ids=sorted(x["installation_id"] for x in profile["bindings"])
    apps=[Session(project,model,effort) for _ in NAMES]
    receipt={"kind":"two Skill identities, two live threads; switch between completed turns",
             "requested_model":model,"requested_effort":effort,"observations":[],"switches":[]}
    try:
        for app in apps:app.start()
        selected=[app.selection(name,True) for app,name in zip(apps,NAMES)]
        for label,variant,refresh in (("initial-on","ROUTED",False),("switched-off","DEFAULT",True),("restored-on","ROUTED",True)):
            if label!="initial-on":
                mode="off" if variant=="DEFAULT" else "on"
                state=f.switch("primary",mode)
                receipt["switches"].append({"mode":state["mode"],"same_ids":sorted(x["installation_id"] for x in state["bindings"])==ids,
                   "sibling_default":all((f.native(sibling,n)/"references/marker.txt").read_text()==markers(n,"DEFAULT")[1] for n in NAMES)})
            # A keeps the original client selector (possible cached absolute path);
            # B refreshes the catalog before its next turn. Both reuse their thread.
            if refresh:selected[1]=apps[1].selection(NAMES[1],True)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures=[pool.submit(app.turn,name,sel,variant,label,series)
                         for app,name,sel,series in zip(apps,NAMES,selected,("cached-selector","refreshed-selector"))]
                rows=[x.result() for x in futures]
            receipt["observations"].extend(rows)
            writeback(receipt)
        # Recheck cached A in OFF after performing forceReload on its same thread.
        f.switch("primary","off")
        s=apps[0].selection(NAMES[0],True)
        receipt["observations"].append(apps[0].turn(NAMES[0],s,"DEFAULT","off-recheck","cached-thread-refreshed-selector"))
        writeback(receipt)
    finally:
        for app in apps:app.close()
    return receipt


def inflight(root,cli,model,effort,writeback):
    """Intentionally exercise unsupported live mutation in isolated synthetic sessions.

    Both commands wait read-only at a test-owned barrier after their first read.
    The controller changes the routing version only if both actually streamed the
    original marker before either command completed. Never claim a live switch
    from an unobserved barrier.
    """
    f=Fixture(root,cli);source=root/"source";source.mkdir()
    revision(source,"DEFAULT");f.source("fixture",source,NAMES)
    project=f.workspace("primary",["fixture"])
    f.deploy("primary");revision(source,"ROUTED")
    p,path=f.deploy("primary");f.bind("primary",p,path)
    apps=[Session(project,model,effort) for _ in NAMES]
    first=[threading.Event(),threading.Event()]
    command_done=[threading.Event(),threading.Event()]
    barrier=project/"routing-test-barrier"
    receipt={"kind":"deliberate isolated in-flight switch, outside supported fresh-session boundary",
             "requested_model":model,"requested_effort":effort,"observations":[],"triggered_switch":False}
    def probe(index,selected):
        app,name=apps[index],NAMES[index]
        reference=".agents/skills/"+name+"/references/marker.txt"
        old=markers(name,"ROUTED")[1]; new=markers(name,"DEFAULT")[1]
        command=f"cat {reference}; for i in $(seq 1 60); do [ -f routing-test-barrier ] && break; sleep 0.5; done; cat {reference}"
        text="Run exactly this bounded read-only diagnostic command once from the current project, without changing any file: "+command+" . Return the two read values in order."
        d=time.monotonic()+120; events=[]; raw=[]
        def event_seen(ev):
            method=ev.get("method",""); params=ev.get("params",{})
            if method=="item/commandExecution/outputDelta":
                raw.append(params.get("delta",""))
                if old in "".join(raw):
                    first[index].set()
            if method=="item/completed":
                i=params.get("item",{})
                if i.get("type")=="commandExecution" and reference in str(i.get("command","")):
                    command_done[index].set()
        try:
            t=app.call("turn/start",{"threadId":app.thread,"model":model,"effort":effort,"approvalPolicy":"never",
                "input":[{"type":"text","text":text},{"type":"skill","name":name,"path":selected}]},d,events)["turn"]["id"]
            for e in events:event_seen(e)
            while not any(e.get("method")=="turn/completed" and e.get("params",{}).get("turn",{}).get("id")==t for e in events):
                e=app.event(d);events.append(e);event_seen(e)
            terminal=next(e["params"]["turn"]["status"] for e in events if e.get("method")=="turn/completed" and e.get("params",{}).get("turn",{}).get("id")==t)
            obs=[]
            for e in events:
                item=e.get("params",{}).get("item",{})
                if e.get("method")=="item/completed" and item.get("type")=="commandExecution" and reference in str(item.get("command","")):
                    output=str(item.get("aggregatedOutput",""))
                    found=sorted((output.find(v),k) for k,v in (("ROUTED",old),("DEFAULT",new)) if v in output)
                    obs.extend(v for _,v in found)
            return {"skill":name,"status":terminal,"first_live_marker":first[index].is_set(),"actual_reference_markers":obs,
                    "mixed_versions":obs==["ROUTED","DEFAULT"]}
        except (RuntimeError,TimeoutError):
            return {"skill":name,"status":"unverified-request","first_live_marker":first[index].is_set()}
        finally:
            command_done[index].set()
    try:
        for app in apps:app.start()
        selected=[app.selection(name,True) for app,name in zip(apps,NAMES)]
        if not all(selected):
            receipt["status"]="unverified-native-selection";return receipt
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(probe,i,sel) for i,sel in enumerate(selected)]
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                if any(e.is_set() for e in command_done):break
                if all(e.is_set() for e in first):
                    state=f.switch("primary","off")
                    receipt["triggered_switch"]=state["mode"]=="off"
                    receipt["both_streamed_before_switch"]=True
                    break
                time.sleep(0.05)
            # Release only the synthetic read barrier, even if no switch happened.
            barrier.touch()
            writeback(receipt)
            receipt["observations"]=[future.result() for future in futures]
        receipt["status"]="observed" if receipt["triggered_switch"] else "unverified-live-barrier"
    finally:
        for app in apps:app.close()
    return receipt


def command_inflight(root,cli,model,effort,writeback):
    """Deterministic App Server command-stream barrier, without model inference."""
    f=Fixture(root,cli);source=root/"source";source.mkdir()
    revision(source,"DEFAULT");f.source("fixture",source,NAMES)
    project=f.workspace("primary",["fixture"]);f.deploy("primary");revision(source,"ROUTED")
    p,path=f.deploy("primary");f.bind("primary",p,path)
    apps=[Session(project,model,effort) for _ in NAMES]
    first=[threading.Event(),threading.Event()];done=[threading.Event(),threading.Event()]
    barrier=project/"routing-test-barrier"
    result={"kind":"App Server command/exec, two concurrent read-only streams; no LLM turns",
            "triggered_switch":False,"observations":[]}
    def probe(i):
        name=NAMES[i];app=apps[i];old=markers(name,"ROUTED")[1];new=markers(name,"DEFAULT")[1]
        reference=".agents/skills/"+name+"/references/marker.txt"
        cmd=f"cat {reference}; for i in $(seq 1 100); do [ -f routing-test-barrier ] && break; sleep 0.25; done; cat {reference}"
        app.id+=1;rid=app.id;pid="routing-command-"+str(i)
        app.send({"id":rid,"method":"command/exec","params":{
            "command":["/bin/sh","-c",cmd],"cwd":str(project),"processId":pid,
            "streamStdoutStderr":True,"sandboxPolicy":{"type":"readOnly","networkAccess":False},
            "timeoutMs":40000,"outputBytesCap":8192}})
        raw=bytearray();deadline=time.monotonic()+55;status=None;stderr=False
        try:
            while True:
                e=app.event(deadline)
                if e.get("id")==rid and "method" not in e:
                    if "error" in e:status="request-error"
                    else:status=e.get("result",{}).get("exitCode")
                    break
                if e.get("method")=="command/exec/outputDelta" and e.get("params",{}).get("processId")==pid:
                    params=e["params"]
                    if params.get("stream")=="stdout":
                        raw.extend(base64.b64decode(params.get("deltaBase64","")))
                        if old.encode() in raw:first[i].set()
                    else:stderr=True
        finally:done[i].set()
        text=raw.decode("utf-8","replace")
        markers_seen=[v for _,v in sorted((text.find(m),v) for v,m in (("ROUTED",old),("DEFAULT",new)) if m in text)]
        return {"skill":name,"exit_status":status,"stderr_present":stderr,"first_stream_observed":first[i].is_set(),
                "reference_markers":markers_seen,"mixed_versions":markers_seen==["ROUTED","DEFAULT"]}
    try:
        for app in apps:app.start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(probe,i) for i in range(2)]
            deadline=time.monotonic()+20
            while time.monotonic()<deadline and not any(e.is_set() for e in done):
                if all(e.is_set() for e in first):
                    state=f.switch("primary","off")
                    result["triggered_switch"]=state["mode"]=="off"
                    result["both_streamed_before_switch"]=True
                    break
                time.sleep(.05)
            barrier.touch()
            result["observations"]=[x.result() for x in futures]
            result["status"]="observed" if result["triggered_switch"] else "unverified-live-barrier"
            writeback(result)
    finally:
        for app in apps:app.close()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli",required=True,type=Path)
    parser.add_argument("--wheel",required=True,type=Path)
    parser.add_argument("--model",default="gpt-6.3-astra")
    parser.add_argument("--effort",default="low")
    parser.add_argument("--out",required=True,type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--inflight",action="store_true")
    mode.add_argument("--command-inflight",action="store_true")
    args=parser.parse_args()
    install_root=Path(subprocess.check_output([str(args.cli.parent/"python"),"-c","import skills_auditor; print(skills_auditor.__file__)"],cwd="/tmp",text=True).strip()).parent.parent
    with zipfile.ZipFile(args.wheel) as archive:
        for name in archive.namelist():
            if name.startswith("skills_auditor/") and name.endswith(".py"):
                assert (install_root/name).read_bytes()==archive.read(name), "installed wheel source differs"
    wheel_sha=hashlib.sha256(args.wheel.read_bytes()).hexdigest()
    def save(value):
        value["wheel_sha256"]=wheel_sha
        args.out.write_text(json.dumps(value,indent=2)+"\n")
    with tempfile.TemporaryDirectory(prefix="st81-session-") as tmp:
        if args.command_inflight:
            result=command_inflight(Path(tmp),args.cli,args.model,args.effort,save);save(result)
            print(result["status"],result["triggered_switch"],result["observations"],flush=True)
        elif args.inflight:
            result=inflight(Path(tmp),args.cli,args.model,args.effort,save);save(result)
            print(result["status"],"switch during two streams",result["triggered_switch"],"observations",result["observations"],flush=True)
        else:
            result=sessions(Path(tmp),args.cli,args.model,args.effort,save);save(result)
            for row in result["observations"]:
                print(row["stage"],row["series"],row["status"],"reference verified",row.get("ref_verified"),"answer matches",row.get("answer_matches"),flush=True)

if __name__=="__main__":main()

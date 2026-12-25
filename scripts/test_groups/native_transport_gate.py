"""Real pinned Codex App Server, loopback-only canned Responses transport.

This gate checks the selected Skill bytes and tool-result delivery, not the
truth or quality of any model response. Only inert temporary fixtures are used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from runtime_routing import App
from runtime_routing_extended import Fixture, NAMES, revision
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from release_log_gate import LIMIT, scan

PIN = "codex-cli 0.170.0"
MODEL = "gpt-5.4-mini"
EFFORT = "low"
CALL_ID = "call_skilltrace_read"
EXPECTED_TERMINAL = "canned-transport-evaluation-not-a-model-answer"


def verify_candidate(cli,wheel):
    """Bind tested executable and all installed package members to the wheel."""
    clean={k:v for k,v in os.environ.items() if k in ("PATH","LANG","LC_ALL","TMPDIR")}
    with tempfile.TemporaryDirectory(prefix="skilltrace-native-version-") as home:
        clean["HOME"]=home
        interpreter=cli.parent/"python"
        module=subprocess.check_output([str(interpreter),"-c","import skills_auditor; print(skills_auditor.__file__)"],cwd=home,env=clean,text=True).strip()
        site=Path(module).parent.parent
        with zipfile.ZipFile(wheel) as archive:
            metadata=[n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            if len(metadata)!=1:raise AssertionError("wheel package metadata")
            version=BytesParser().parsebytes(archive.read(metadata[0]))["Version"]
            members=[n for n in archive.namelist() if n.startswith("skills_auditor/") and not n.endswith("/")]
            if not members or not all((site/n).read_bytes()==archive.read(n) for n in members):
                raise AssertionError("installed package bytes differ")
        actual=subprocess.check_output([str(cli),"--version"],cwd=home,env=clean,text=True).strip()
        if actual!="skills-audit "+version:raise AssertionError("installed candidate CLI version differs")
    return hashlib.sha256(wheel.read_bytes()).hexdigest(),version


def text_blocks(item):
    content = item.get("content", [])
    if not isinstance(content, list):
        return []
    return [x.get("text", "") for x in content if isinstance(x, dict)
            and x.get("type") in {"input_text", "text"}]


def verify_transport(requests, name, path, instruction, reference, ref_path, *, command=None):
    """Validate full fixture payloads in their precise input item and call ID."""
    if len(requests) != 2:
        return False
    first, second = requests
    expected_skill = (f"<skill>\n<name>{name}</name>\n<path>{path}</path>\n"
                      + instruction + "\n</skill>")
    for request in requests:
        if request.get("model") != MODEL or request.get("reasoning",{}).get("effort") != EFFORT:
            return False
        skills = [s for item in request.get("input", []) if item.get("type") == "message"
                  and item.get("role") == "user" for s in text_blocks(item)
                  if "<skill>" in s or "</skill>" in s]
        if skills != [expected_skill]:
            return False
    calls = [i for i in second.get("input", []) if
             i.get("type") == "function_call" and i.get("call_id") == CALL_ID]
    outputs = [i for i in second.get("input", []) if
               i.get("type") == "function_call_output" and i.get("call_id") == CALL_ID]
    if len(calls) != 1 or len(outputs) != 1:
        return False
    call=calls[0]
    try:
        command = command or "cat "+ref_path
        expected_args = ({"cmd": command} if call["name"]=="exec_command" else
                         {"command":command} if call["name"]=="shell_command" else None)
        if expected_args is None or json.loads(call["arguments"]) != expected_args:
            return False
    except (KeyError, ValueError, TypeError):
        return False
    raw=outputs[0].get("output")
    if not isinstance(raw, str):
        return False
    prefix, sep, output=raw.partition("\nOutput:\n")
    # The pinned CLI's exec_command tool wraps stdout/exit status. The
    # fixture bytes following the boundary must match exactly, not by substring.
    return bool(sep and "Process exited with code 0" in prefix.splitlines()
                and output == reference)


class Stub:
    def __init__(self, reference, *, command=None):
        self.requests = []
        self.command = command or "cat "+reference
        self.errors = []
        state = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                # No external service; handle possible model-list introspection locally.
                if self.path.rstrip("/").endswith("/models"):
                    raw = json.dumps({"object":"list","data":[{"id":MODEL,"object":"model","created":0,"owned_by":"fixture"}]}).encode()
                    self.send_response(200); self.send_header("Content-Type","application/json")
                    self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
                else:
                    self.send_error(404)
            def do_POST(self):
                if self.path.rstrip("/") != "/v1/responses":
                    state.errors.append("unexpected endpoint")
                    self.send_error(404); return
                try:
                    n=int(self.headers.get("Content-Length","0"))
                    if not 0<n<8*1024*1024:
                        raise ValueError("request size")
                    request=json.loads(self.rfile.read(n))
                    state.requests.append(request)
                    index=len(state.requests)
                    response_id="resp_skilltrace_"+str(index)
                    items=[]
                    if index==1:
                        tools={t.get("name"):t for t in request.get("tools", []) if isinstance(t,dict)}
                        if "shell_command" in tools:
                            name="shell_command"; args={"command":state.command}
                        elif "exec_command" in tools:
                            name="exec_command"; args={"cmd":state.command}
                        else:
                            raise ValueError("host did not expose a shell read tool")
                        item={"type":"function_call","id":"fc_skilltrace","call_id":CALL_ID,"name":name,
                              "arguments":json.dumps(args),"status":"completed"}
                    elif index==2:
                        item={"type":"message","id":"msg_skilltrace","role":"assistant","status":"completed",
                              "content":[{"type":"output_text","text":EXPECTED_TERMINAL,"annotations":[]}]}
                    else:
                        raise ValueError("unexpected additional Responses request")
                    response={"id":response_id,"object":"response","created_at":0,"status":"completed",
                              "model":MODEL,"output":[item],"usage":{"input_tokens":1,"output_tokens":1,"total_tokens":2},
                              "parallel_tool_calls":False,"error":None,"incomplete_details":None}
                    opened={**response,"status":"in_progress","output":[]}
                    events=[{"type":"response.created","response":opened},
                            {"type":"response.output_item.added","output_index":0,"item":item},
                            {"type":"response.output_item.done","output_index":0,"item":item},
                            {"type":"response.completed","response":response}]
                    raw="".join("event: "+e["type"]+"\ndata: "+json.dumps(e)+"\n\n" for e in events).encode()
                    self.send_response(200); self.send_header("Content-Type","text/event-stream")
                    self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw);self.wfile.flush()
                except Exception as exc:
                    state.errors.append(str(exc))
                    self.send_error(500)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url=f"http://127.0.0.1:{self.server.server_port}/v1"
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=5)


class LocalHost(App):
    def __init__(self, project, root, stub):
        self.project=project;self.model=MODEL;self.effort=EFFORT;self.auth_home=None
        home=root/"isolated-host";home.mkdir()
        config=home/".codex";config.mkdir()
        env={k:v for k,v in os.environ.items() if k in ("PATH","LANG","LC_ALL","TMPDIR","TZ")}
        env.update(HOME=str(home),CODEX_HOME=str(config),XDG_CONFIG_HOME=str(home),XDG_DATA_HOME=str(home),
                   XDG_CACHE_HOME=str(home),SKILLTRACE_LOOPBACK_KEY="fixture-not-a-real-key",
                   NO_PROXY="127.0.0.1,localhost",
                   HTTP_PROXY=stub.url.removesuffix("/v1"),HTTPS_PROXY=stub.url.removesuffix("/v1"),
                   ALL_PROXY=stub.url.removesuffix("/v1"))
        command=["codex","app-server","--disable","hooks","--disable","plugins","--disable","apps",
                 "-c",'approval_policy="never"',"-c",'sandbox_mode="read-only"',"-c",'analytics.enabled=false',
                 "-c",'model_provider="skilltrace_fixture"','-c','model_providers.skilltrace_fixture.name="SkillTrace fixture"',
                 "-c",'model_providers.skilltrace_fixture.base_url='+json.dumps(stub.url),
                 "-c",'model_providers.skilltrace_fixture.env_key="SKILLTRACE_LOOPBACK_KEY"',
                 "-c",'model_providers.skilltrace_fixture.wire_api="responses"',
                 "-c",'model_providers.skilltrace_fixture.supports_websockets=false']
        self.stderr=tempfile.TemporaryFile()
        try:
            self.proc=subprocess.Popen(command,cwd=project,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                       stderr=self.stderr,encoding="utf-8",bufsize=1)
        except BaseException:
            self.stderr.close();raise
        self.events,self.id=queue.Queue(),0
        def read():
            for line in self.proc.stdout:
                try:self.events.put(json.loads(line))
                except ValueError:pass
            self.events.put(None)
        self.reader=threading.Thread(target=read,daemon=True);self.reader.start()
    def close(self):
        # Reap the process before joining the stdout thread. Do not leave the
        # stream reader racing a close() or lose private native-host diagnostics.
        try:
            if self.proc.poll() is None:self.proc.terminate()
            try:self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill();self.proc.wait(timeout=5)
            self.reader.join(timeout=5)
            if self.reader.is_alive():raise RuntimeError("host stdout reader failed to terminate")
        finally:
            try:self.proc.stdin.close()
            finally:self.proc.stdout.close()
            self.stderr.seek(0)
            self.stderr_bytes=self.stderr.read(LIMIT+1)
            self.stderr.close()
        self.diagnostic_log={"bytes_scanned":len(self.stderr_bytes),"sha256":hashlib.sha256(self.stderr_bytes).hexdigest()}
        self.diagnostics=scan(self.stderr_bytes)
        # Rust host diagnostics use level and target prefixes. Treat all
        # error-level records and panic/abort as blocking. Warn-level records
        # require scoped classification; no blanket suppression.
        for i,line in enumerate(self.stderr_bytes.decode("utf-8","replace").splitlines(),1):
            if re.search(r"(?:^|\s)(?:ERROR|FATAL)\s+[^:]+:",line):
                self.diagnostics.append({"rule":"host-error","line":i})
            if re.search(r"(?:^|\s)WARN\s+[^:]+:",line):
                self.diagnostics.append({"rule":"host-warning","line":i})
        # No raw session stderr, request bodies, or paths enter the report.
        del self.stderr_bytes
        return self.diagnostics

    def start(self):
        d=time.monotonic()+35
        self.call("initialize",{"clientInfo":{"name":"skilltrace-native-transport","version":"1"}},d)
        self.send({"method":"initialized"})
        thread=self.call("thread/start",{"cwd":str(self.project),"model":MODEL,"ephemeral":True,
              "sandbox":"read-only","approvalPolicy":"never","config":{"model_reasoning_effort":EFFORT}},d)
        self.thread=thread["thread"]["id"]
        return thread.get("model"),thread.get("reasoningEffort")
    def select(self,name):
        result=self.call("skills/list",{"cwds":[str(self.project)],"forceReload":True},time.monotonic()+35)
        return [s["path"] for row in result["data"] for s in row["skills"]
                if s["name"]==name and s["enabled"]]
    def run_turn(self,name,path):
        d=time.monotonic()+50;observed=[]
        t=self.call("turn/start",{"threadId":self.thread,"model":MODEL,"effort":EFFORT,
            "approvalPolicy":"never","input":[{"type":"text","text":"Read the selected inert fixture reference via the available read-only tool."},
              {"type":"skill","name":name,"path":path}]},d,observed)["turn"]["id"]
        while not any(e.get("method")=="turn/completed" and e.get("params",{}).get("turn",{}).get("id")==t for e in observed):
            observed.append(self.event(d))
        return next(e["params"]["turn"]["status"] for e in observed if e.get("method")=="turn/completed"
                    and e.get("params",{}).get("turn",{}).get("id")==t)


def exercise(root,cli,check):
    # Fixture's constructor immediately calls the local CLI; sanitize before it
    # does so. No account credentials or operator HOME reach any child process.
    clean={k:v for k,v in os.environ.items() if k in ("PATH","LANG","LC_ALL","TMPDIR","TZ")}
    with patch.dict(os.environ,clean,clear=True):
        f=Fixture(root,cli)
    source=root/"source";source.mkdir();revision(source,"DEFAULT")
    f.source("fixture",source,NAMES);project=f.workspace("primary",["fixture"])
    def approved_bytes():
        return {n:((source/n/"SKILL.md").read_bytes(),(source/n/"references/marker.txt").read_bytes())
                for n in NAMES}
    original=approved_bytes();f.deploy("primary")
    def current(label):
        data=f.call("verify","primary")
        targets=data.get("targets",[])
        check(label+"-verified-managed-state",data.get("valid") is True and len(targets)==1
              and targets[0].get("valid") is True and not targets[0].get("findings"))
        results=targets[0]["results"]
        check(label+"-verified-installation-set",len(results)==len(NAMES) and {r["name"] for r in results}==set(NAMES)
              and all(r.get("valid") is True and r.get("state")=="active" and r.get("platform")=="codex"
                      and bool(r["installation_id"]) and bool(r["version_id"]) for r in results))
        return {x["installation_id"]:x["version_id"] for x in results}
    old=current("original")
    revision(source,"ROUTED");routed=approved_bytes();plan,path=f.deploy("primary")
    bind=f.bind("primary",plan,path)
    new=current("updated")
    check("exact-installation-identity-stable",set(old)==set(new) and len(old)==len(NAMES))
    check("exact-distinct-retained-versions",all(old[k]!=new[k] for k in old))
    check("exact-approved-binding-off-versions",{x["installation_id"]:x["off"] for x in bind["bindings"]}==old)
    check("exact-approved-binding-on-versions",{x["installation_id"]:x["on"] for x in bind["bindings"]}==new)
    for variant,mode,expected,approved in (("ROUTED","on",new,routed),("DEFAULT","off",old,original)):
        f.switch("primary",mode)
        check(variant+"-approved-identity-version",current(variant)==expected)
        name=NAMES[0]; instruction,reference=approved[name]
        check(variant+"-approved-snapshot-bytes",all((f.native(project,n)/"SKILL.md").read_bytes()==approved[n][0]
             and (f.native(project,n)/"references/marker.txt").read_bytes()==approved[n][1] for n in NAMES))
        ref_path=".agents/skills/"+name+"/references/marker.txt"
        stub=Stub(ref_path);hostroot=root/variant;hostroot.mkdir();host=LocalHost(project,hostroot,stub)
        reader=None
        try:
            reader=f.call("routing","turn-begin","primary","--platform","codex","--turn-id","native-"+variant)
            check(variant+"-managed-lease",reader["status"]=="acquired")
            check(variant+"-lease-exact-identity-version",{row["installation_id"]:row["version_id"] for row in reader["expected"]}==expected)
            check(variant+"-host-config",host.start()==(MODEL,EFFORT))
            selectors={n:host.select(n) for n in NAMES}
            check(variant+"-native-selected-path",all(len(selectors[n])==1 and
               Path(selectors[n][0]).resolve()==(f.native(project,n)/"SKILL.md").resolve() for n in NAMES))
            args=["routing","turn-confirm","primary","--lease-id",reader["lease_id"]]
            for row in reader["expected"]:
                args.extend(["--selected",row["installation_id"]+"="+selectors[row["name"]][0]])
            check(variant+"-confirmed-lease",f.call(*args)["status"]=="confirmed")
            terminal=host.run_turn(name,selectors[name][0])
            check(variant+"-stub-contract",not stub.errors and len(stub.requests)==2)
            check(variant+"-native-turn-terminal",terminal=="completed")
            selected=str(Path(selectors[name][0]).resolve())
            payload=(name,selected,instruction.decode("utf-8"),reference.decode("utf-8"),ref_path)
            check(variant+"-outbound-exact-skill-and-tool-result",verify_transport(stub.requests,*payload))
            different=original if variant=="ROUTED" else routed
            check(variant+"-outbound-wrong-or-stale-rejected",not verify_transport(stub.requests,name,selected,
                  different[name][0].decode("utf-8"),different[name][1].decode("utf-8"),ref_path))
            # Wrong, missing, or unassociated payload cannot be repaired by a
            # canned assistant answer claiming that the data was read.
            bogus=json.loads(json.dumps(stub.requests))
            for item in bogus[1].get("input",[]):
                if item.get("type")=="function_call_output":item["output"]=""
            bogus[1]["input"].append({"type":"message","role":"assistant","content":[{"type":"output_text","text":instruction.decode()+reference.decode()}]})
            check(variant+"-canned-correct-answer-rejected",not verify_transport(bogus,*payload))
            missing=json.loads(json.dumps(stub.requests))
            missing[0]["input"]=[i for i in missing[0]["input"] if not any("<skill>" in x for x in text_blocks(i))]
            check(variant+"-missing-skill-rejected",not verify_transport(missing,*payload))
            wrong_call=json.loads(json.dumps(stub.requests))
            for item in wrong_call[1]["input"]:
                if item.get("type")=="function_call_output":item["call_id"]="not-the-issued-call"
            check(variant+"-unassociated-tool-output-rejected",not verify_transport(wrong_call,*payload))
        finally:
            try:
                diagnostics=host.close()
            finally:
                stub.close()
                if reader and reader.get("status")=="acquired":f.call("routing","turn-end","primary","--lease-id",reader["lease_id"])
        check(variant+"-native-host-log-clean",not any(not d.get("advisory") for d in diagnostics),
              {**host.diagnostic_log,"findings":diagnostics})


def exercise_exit(root, cli, check, *, migrated=False):
    """An approved handoff must survive in a fresh host with no managed roots."""
    import shutil
    name = "handoff-alpha"
    root.mkdir()
    clean = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TMPDIR", "TZ")}
    with patch.dict(os.environ, clean, clear=True):
        fixture = Fixture(root, cli)
    source = root / "source"
    entry = source / "skills" / name
    entry.mkdir(parents=True)
    helper = entry / "demo"
    helper.write_text('#!/bin/sh\ncd -P "$(dirname "$0")" || exit 1\ncat ../../marker\n')
    helper.chmod(0o755)

    def content(label):
        return ("---\nname: " + name + "\ndescription: Read the synthetic local handoff.\n---\n"
                "Read the bundled relative helper for rule " + label + ".\n")

    def revision_files(label):
        (entry / "SKILL.md").write_text(content(label))
        (source / "marker").write_text("RESULT-" + label + "\n")

    revision_files("ORIGINAL")
    def register_source():
        fixture.call("source", "add", "bundle", "--root", source, "--kind", "local", "--platform", "codex",
                     "--include", "skills", "--include", "marker", "--entry", name + "=skills/" + name)

    register_source()
    project = fixture.workspace("kept", ["bundle"])
    unavailable = [fixture.registry, root / "node", source]
    if migrated:
        proof = root / "proof.json"
        integration = root / "integration.json"
        for args in (["integrate", "--source", source / "skills", "--target", "codex", "--plan-out", integration],
                     ["apply", integration, "--receipt-out", proof]):
            subprocess.run([cli, *args, "--format", "json"], cwd=project, env=fixture.environment,
                           timeout=30, capture_output=True, check=True)
        path = root / "migrate.json"
        migration = fixture.call("plan", "kept", "--legacy-receipt", "qa=" + str(proof), "--plan-out", path)
        check("initial-migration", migration["targets"][0]["plan"]["actions"][0]["action"] == "migrate"
              and fixture.call("apply", path, "--approve-plan-id", migration["plan_id"])["status"] == "completed")
        source = Path(shutil.copytree(source, root / "updated"))
        unavailable.append(source)
        entry = source / "skills" / name
        register_source()
    else:
        fixture.deploy("kept")
    revision_files("KEPT")
    fixture.deploy("kept")
    expected = (entry / "SKILL.md").read_text()
    result = (source / "marker").read_text()
    revision_files("UNAPPROVED")
    review = root / "leave.json"
    if migrated:
        comparison = fixture.call("leave", "kept", "--compare")
        check("verified-choices", comparison["status"] == "review" and comparison["selected"] is None
              and comparison["original"]["status"] == "verified" and "marker" in comparison["changed_paths"])
    option = "--keep-current" if migrated else "--keep-native"
    plan = fixture.call("leave", "kept", option, "--plan-out", review)
    receipt = fixture.call("apply", review, "--approve-plan-id", plan["plan_id"])["receipt"]
    target = fixture.native(project, name)
    wanted = Path(plan["native_entry"]) / "SKILL.md"
    check("exit-approved-native-entry", receipt["version_id"] == plan["version_id"]
          and receipt["skill_id"] == plan["skill_id"] and wanted.is_relative_to(project)
          and (target / "SKILL.md").resolve(strict=True) == wanted and wanted.read_text() == expected,
          {"skill_id": plan["skill_id"], "version_id": plan["version_id"], "receipt_id": receipt["receipt_id"],
           "entry": str(wanted.relative_to(project)), "logical_entry": str((target / "SKILL.md").relative_to(project))})
    for path in unavailable:
        path.rename(root / ("unavailable-" + path.name))
    # PATH may include the installed test environment when invoked outside CI.
    clean["PATH"] = os.pathsep.join(p for p in clean["PATH"].split(os.pathsep)
                                    if p and not (Path(p) / "skills-audit").exists())
    check("exit-no-managed-inputs", not shutil.which("skills-audit", path=clean["PATH"])
          and not any(p.exists() for p in [*unavailable, Path(plan["managed_entry"])])
          and wanted.read_text() == expected)

    def snapshot():
        return {str(p.relative_to(project)): (p.lstat().st_mode,
                os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
                for p in project.rglob("*")}

    def probe(label, selected, body, output, command):
        before = snapshot()
        hostroot = root / label
        hostroot.mkdir()
        stub = Stub("", command=command)
        try:
            with patch.dict(os.environ, clean, clear=True):
                host = LocalHost(project, hostroot, stub)
            try:
                check(label + "-host", host.start() == (MODEL, EFFORT))
                paths = host.select(name)
                exact = [p for p in paths if Path(p).resolve() == wanted]
                visible = [str(Path(p).resolve().relative_to(project)) for p in paths]
                if label == "exit-duplicates":
                    check(label + "-discovery", len(paths) == 2 and len(exact) == 1 and
                          {Path(p).resolve() for p in paths} == {wanted, decoy / "SKILL.md"},
                          {"paths": visible, "both_visible": len(paths) == 2})
                else:
                    check(label + "-exact-discovery", len(paths) == 1 and Path(paths[0]).resolve(strict=True) == selected
                          and bool(exact) == (label == "exit-kept"), {"paths": visible, "kept_present": bool(exact)})
                chosen = exact[0] if exact else paths[0]
                check(label + "-turn", host.run_turn(name, chosen) == "completed" and not stub.errors)
                args = (name, str(selected), body, output, "")
                check(label + "-transport", verify_transport(stub.requests, *args, command=command),
                      {"instruction_sha256": hashlib.sha256(body.encode()).hexdigest(),
                       "result_sha256": hashlib.sha256(output.encode()).hexdigest(), "call_id": CALL_ID,
                       "requests": len(stub.requests), "command": command})
                if label == "exit-decoy":
                    check("exit-absent-kept-rejected", not exact and not verify_transport(
                        stub.requests, name, str(wanted), expected, result, "", command=command))
            finally:
                diagnostics = host.close()
            check(label + "-diagnostics", not any(not d.get("advisory") for d in diagnostics),
                  {**host.diagnostic_log, "findings": diagnostics})
            check(label + "-project-unchanged", snapshot() == before)
        finally:
            stub.close()

    probe("exit-kept", wanted, expected, result, "./.agents/skills/handoff-alpha/demo")
    decoy = fixture.native(project, "zz-decoy")
    decoy.mkdir()
    (decoy / "SKILL.md").write_text(content("DECOY"))
    (decoy / "marker").write_text("DECOY-ONLY\n")
    probe("exit-duplicates", wanted, expected, result, "./.agents/skills/handoff-alpha/demo")
    # Withdraw only the kept package. The original discovery link is now dangling.
    Path(plan["native_package"]["path"]).parents[1].rename(root / "withdrawn")
    check("exit-negative-fixture", not wanted.exists() and target.is_symlink() and not target.exists())
    probe("exit-decoy", decoy / "SKILL.md", content("DECOY"), "DECOY-ONLY\n", "cat .agents/skills/zz-decoy/marker")


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--cli",type=Path,required=True)
    p.add_argument("--wheel",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    report={"kind":"native Codex deterministic transport","status":"UNVERIFIED","checks":[],"codex":None,"wheel_sha256":None}
    def save():
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,indent=2)+"\n")
    def check(name,ok,evidence=None):
        row={"name":name,"status":"PASS" if ok else "FAIL"}
        if evidence is not None:row["evidence"]=evidence
        report["checks"].append(row);save()
        if not ok:raise AssertionError(name)
    try:
        report["wheel_sha256"],report["candidate_version"]=verify_candidate(args.cli.resolve(),args.wheel.resolve())
        report["codex"]=subprocess.check_output(["codex","--version"],text=True).strip()
        check("pinned-codex",report["codex"]==PIN)
        with tempfile.TemporaryDirectory(prefix="skilltrace-native-transport-") as td:
            exercise(Path(td),args.cli.resolve(),check)
            exercise_exit(Path(td) / "handoff", args.cli.resolve(), check)
            exercise_exit(Path(td) / "migration", args.cli.resolve(),
                          lambda key, *args: check("migrated-" + key, *args), migrated=True)
        report["status"]="PASS"
    except Exception as e:
        report["status"]="FAIL" if isinstance(e,AssertionError) else "UNVERIFIED"
        report["error"]=type(e).__name__+": "+str(e)[:200]
    finally:
        save()
    print(json.dumps(report))
    return 0 if report["status"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())

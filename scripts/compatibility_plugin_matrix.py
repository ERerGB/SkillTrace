#!/usr/bin/env python3
"""Test mixed historical hook wrappers and wheel cores on synthetic events.

No native host dispatch, account, real project, or trust settings are used.
A return code of zero is not proof of capture: inspect the event and log.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import venv
from compatibility_inventory import LEDGER, ROOT, inventory

HISTORY = ROOT / "docs/compatibility/historical-support-v1.json"
WRAPPER = "plugins/skill-trace/scripts/sensor_hook.py"
REPO = "https://github.com/ERerGB/SkillTrace.git"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_file(commit, name, fetch=False, missing_ok=False):
    result = subprocess.run(["git", "show", commit + ":" + name], cwd=ROOT, capture_output=True)
    if result.returncode and fetch:
        subprocess.run(["git", "fetch", "--no-tags", "--depth=1", REPO, commit], cwd=ROOT, check=True)
        result = subprocess.run(["git", "show", commit + ":" + name], cwd=ROOT, capture_output=True)
    if result.returncode:
        if missing_ok: return None
        raise ValueError("missing pinned source file " + name + " at " + commit)
    return result.stdout


def checked_history():
    history = read(HISTORY)["entries"]
    ledger = read(LEDGER)
    if [x["version"] for x in history] != [x["version"] for x in ledger]:
        raise ValueError("support matrix history differs from pinned wheel ledger")
    for row, pin in zip(history, ledger):
        if row["wheel_sha256"] != pin["sha256"] or row["wheel_kind"] != pin["kind"]:
            raise ValueError("support matrix artifact identity changed")
        if pin["kind"] == "source-build" and row["source_commit"] != pin["commit"]:
            raise ValueError("source build support evidence does not match")
    return history


def run(argv, cwd, env):
    result = subprocess.run([str(x) for x in argv], cwd=cwd, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if result.returncode:
        raise RuntimeError("isolated plugin matrix prerequisite failed: " + Path(str(argv[0])).name)
    return result.stdout


def verify_install(python, wheel, digest, cwd, env):
    script = """import hashlib, pathlib, sys, zipfile, skills_auditor
wheel=pathlib.Path(sys.argv[1])
assert hashlib.sha256(wheel.read_bytes()).hexdigest()==sys.argv[2]
package=pathlib.Path(skills_auditor.__file__).resolve().parent.parent
with zipfile.ZipFile(wheel) as archive:
 paths=[p for p in archive.namelist() if p.startswith("skills_auditor/") and not p.endswith("/")]
 assert paths and all((package/p).read_bytes()==archive.read(p) for p in paths)
print(skills_auditor.__version__)
"""
    return run([python, "-I", "-c", script, wheel, digest], cwd, env).strip()


def probe(python, root, wrapper, wrapper_label, core_label, product, capture):
    case = root / (wrapper_label + "-" + core_label + "-" + str(product) + "-" + str(capture))
    case.mkdir()
    skill = case / "fixture" / "skills" / "foo" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: foo\ndescription: fixture\n---\n", encoding="utf-8")
    original = sha(skill)
    env = {k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TMPDIR","SYSTEMROOT"}}
    env.update(HOME=str(case/"home"), CODEX_HOME=str(case/"codex"), XDG_CONFIG_HOME=str(case/"config"),
               XDG_STATE_HOME=str(case/"state"), SKILLS_AUDITOR_LOG_DIR=str(case/"log"),
               SKILLTRACE_PLUGIN=str(product), SKILLS_AUDITOR_SKILL_TRACE=str(capture),
               PYTHONDONTWRITEBYTECODE="1")
    payload = {"hook_event_name":"PreToolUse", "session_id":"fixture","cwd":str(case/"fixture"),
               "tool_name":"Read","tool_input":{"file_path":str(skill)}}
    child = subprocess.run([str(python), str(wrapper), "--provider", "codex", "--print-event"],
                           input=json.dumps(payload), env=env, cwd=case, capture_output=True,
                           text=True, timeout=25)
    logs = list((case/"log").rglob("*.jsonl")) if (case/"log").exists() else []
    events = [json.loads(line) for path in logs for line in path.read_text().splitlines() if line]
    stdout = json.loads(child.stdout) if child.stdout else None
    def valid(event):
        return (isinstance(event,dict) and event.get("provider")=="codex" and
                event.get("event_type")=="skill_file_access" and event.get("operation")=="read" and
                event.get("metadata",{}).get("skill_trace")==1 and
                event.get("metadata",{}).get("hook_event_name")=="PreToolUse")
    return {"wrapper_source":wrapper_label,"wrapper_sha256":sha(wrapper),"core":core_label,
            "product":product,"capture":capture,"exit":child.returncode,
            "event_valid":valid(stdout),"printed_event":stdout is not None,
            "log_lines":len(events),"log_event_valid":len(events)==1 and valid(events[0]),
            "fixture_unchanged":sha(skill)==original,
            "stderr_category":"missing_feature_module" if "No module named 'skills_auditor.features'" in child.stderr
                              else ("other" if child.stderr else "none")}


def classify(row, history):
    # Newly upgraded core enforces both gates, even with an older hook wrapper.
    unsupported = (row["wrapper_source"] == "candidate" and row["core"] != "candidate" and
                   history[row["core"]]["latest_wrapper_on_old_core"] == "unsupported_capture")
    capture_expected = not unsupported and row["product"]==1 and row["capture"]==1
    expected = {"exit":0,"printed_event":capture_expected,"event_valid":capture_expected,
                "log_lines":int(capture_expected),"log_event_valid":capture_expected,
                "fixture_unchanged":True,"stderr_category":"missing_feature_module" if unsupported else "none"}
    return {"status":"PASS_BOUNDED" if all(row.get(k)==v for k,v in expected.items()) else "BLOCKED",
            "capture_expectation":"unsupported_capture" if unsupported else ("capture" if capture_expected else "off"),
            "mismatches":[k for k,v in expected.items() if row.get(k)!=v]}


def matrix(baselines, candidate, digest, commit, out, wheelhouse=None):
    if sha(candidate)!=digest:
        raise ValueError("candidate digest mismatch")
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()!=commit:
        raise ValueError("candidate commit does not match checked out wrapper source")
    history_rows=checked_history()
    history={row["version"]:row for row in history_rows}
    pins={x["version"]:x for x in read(LEDGER)}
    observations=[]
    with tempfile.TemporaryDirectory(prefix="skilltrace-mixed-plugin-") as temporary:
        root=Path(temporary)
        wrappers={}
        for row in history_rows:
            wrapper=root/(row["version"]+"-sensor_hook.py")
            wrapper.write_bytes(git_file(row["source_commit"], WRAPPER, fetch=True))
            if sha(wrapper)!=row["plugin_wrapper_sha256"]:
                raise ValueError("pinned plugin source mismatch: "+row["version"])
            commit_id=row["source_commit"]
            manifest=json.loads(git_file(commit_id,"plugins/skill-trace/.codex-plugin/plugin.json"))
            if manifest["version"]!=row["plugin_version"] or manifest["name"]!=row["plugin_name"]:
                raise ValueError("pinned plugin manifest mismatch: "+row["version"])
            for key,path in (("standalone_skill_sha256","SKILL.md"),
                             ("plugin_skill_sha256","plugins/skill-trace/skills/skill-trace/SKILL.md")):
                if hashlib.sha256(git_file(commit_id,path)).hexdigest()!=row[key]:
                    raise ValueError("pinned Skill source mismatch: "+row["version"])
            for key,path in (("schema_sha256","services/workspace-registry/schema.sql"),
                             ("worker_sha256","services/workspace-registry/worker.mjs")):
                raw=git_file(commit_id,path,missing_ok=True)
                if (hashlib.sha256(raw).hexdigest() if raw is not None else None)!=row["registry_source"][key]:
                    raise ValueError("pinned registry source mismatch: "+row["version"])
            wrappers[row["version"]]=wrapper
        wrappers["candidate"]=root/"candidate-sensor_hook.py"
        wrappers["candidate"].write_bytes(git_file(commit, WRAPPER))
        venv.EnvBuilder(with_pip=True).create(root/"venv")
        python=root/"venv/bin/python"
        home=root/"dependency-home";home.mkdir()
        env={"HOME":str(home),"PATH":os.environ["PATH"],"LANG":"C.UTF-8",
             "PIP_DISABLE_PIP_VERSION_CHECK":"1","PYTHONDONTWRITEBYTECODE":"1"}
        opts=["--no-index","--find-links",str(wheelhouse)] if wheelhouse else []
        run([python,"-m","pip","install",*opts,candidate],root,env)
        version=verify_install(python,candidate,digest,root,env)
        run([python,"-m","pip","check"],root,env)
        for label in [*history,"candidate"]:
            for product,capture in ((1,1),(0,1),(1,0)):
                observations.append(probe(python,root,wrappers[label],label,"candidate",product,capture))
        for label,pin in pins.items():
            wheel=baselines/("skills_auditor-"+label+"-py3-none-any.whl")
            metadata=inventory(wheel,pin)
            if metadata["requires_python"]!=history[label]["python_requires"]:
                raise ValueError("historical Python requirement differs from support matrix")
            run([python,"-m","pip","install","--no-index","--no-deps","--force-reinstall",wheel],root,env)
            if verify_install(python,wheel,pin["sha256"],root,env)!=label:
                raise ValueError("historical module version mismatch")
            run([python,"-m","pip","check"],root,env)
            for product,capture in ((1,1),(0,1),(1,0)):
                observations.append(probe(python,root,wrappers["candidate"],"candidate",label,product,capture))
    for row in observations:
        row.update(classify(row,history))
    result={"schema_version":1,"scope":"synthetic mixed hook wrapper and wheel core, not native host dispatch",
            "candidate_commit":commit,"candidate_version":version,"candidate_wheel_sha256":digest,
            "historical_wheels":[{"version":p["version"],"sha256":p["sha256"]} for p in pins.values()],
            "rows":observations,"status":"PASS_BOUNDED" if all(r["status"]=="PASS_BOUNDED" for r in observations) else "BLOCKED"}
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baselines",type=Path,required=True)
    p.add_argument("--candidate",type=Path,required=True)
    p.add_argument("--candidate-sha256",required=True)
    p.add_argument("--commit",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--wheelhouse",type=Path)
    a=p.parse_args()
    result=matrix(a.baselines.resolve(),a.candidate.resolve(),a.candidate_sha256,a.commit,a.out.resolve(),a.wheelhouse)
    print(result["status"],len(result["rows"]),"synthetic mixed-wrapper controls")
    return 0 if result["status"]=="PASS_BOUNDED" else 1


if __name__=="__main__":
    raise SystemExit(main())

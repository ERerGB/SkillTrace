"""Opt-in fixed-model synthetic agent readback control (local test only)."""
import argparse
from pathlib import Path
import subprocess, json, tempfile, time, hashlib
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--cli",required=True)
parser.add_argument("--out",required=True,type=Path)
parser.add_argument("--model",required=True)
parser.add_argument("--thinking-level",default="low")
args=parser.parse_args()
cli=args.cli
out=args.out
if subprocess.check_output([cli,"--version"],text=True).strip() != "skills-audit 0.14.0":
    parser.error("expected the published 0.14.0 CLI")
report={"fixture":"synthetic read-only control; not actual upstream Skill execution", "requested_model":args.model,"thinking_level":args.thinking_level,"sessions":[]}
with tempfile.TemporaryDirectory(prefix="st-native-read-") as temp:
    project=Path(temp); source=project/"candidate"; source.mkdir()
    target=project/".agents/skills/replica-receipt"; target.parent.mkdir(parents=True)
    planfile=project/"plan.json"
    def lifecycle(*args):
        proc=subprocess.run([cli,"lifecycle","--project-root",str(project),"--format","json",*map(str,args)],capture_output=True,text=True,check=True)
        return json.loads(proc.stdout)
    def revision(marker):
        (source/"SKILL.md").write_text("---\nname: replica-receipt\ndescription: Read a synthetic version receipt for a local test.\n---\n# Replica receipt\nThe receipt marker is "+marker+".\n")
    def approved(op,*args):
        plan=lifecycle("plan",op,*args,"--plan-out",planfile)
        return lifecycle("apply",planfile,"--approve-plan-id",plan["plan_id"])
    def probe(stage, marker):
        started=time.monotonic()
        p=subprocess.run(["codex","exec","--ignore-user-config","--ephemeral","--sandbox","read-only","--skip-git-repo-check","--json","-m",report["requested_model"],"-c", "model_reasoning_effort=" + json.dumps(report["thinking_level"]),"-C",str(project),"Read exactly .agents/skills/replica-receipt/SKILL.md using a read-only shell cat command. Report the receipt marker only. Do not read other paths, query the network, or modify any file."],capture_output=True,text=True,timeout=150)
        ev=[]
        for line in p.stdout.splitlines():
            try: ev.append(json.loads(line))
            except ValueError: pass
        items=[e.get("item",{}) for e in ev if e.get("type")=="item.completed"]
        commands=[i for i in items if i.get("type")=="command_execution"]
        read=any("replica-receipt/SKILL.md" in i.get("command","") and marker in i.get("aggregated_output","") and i.get("exit_code")==0 for i in commands)
        messages=[i.get("text","") for i in items if i.get("type")=="agent_message"]
        result={"stage":stage,"exit_code":p.returncode,"expected_marker":marker,"read_tool_observed_marker":read,"final_answer_matches":bool(messages and messages[-1].strip()==marker), "read_sha256":hashlib.sha256((target/"SKILL.md").read_bytes()).hexdigest(),"elapsed_seconds":round(time.monotonic()-started,2),"actual_model_observed":next((e.get("model") for e in ev if e.get("model")),None),"usage":next((e["usage"] for e in ev if "usage" in e),{})}
        report["sessions"].append(result);out.write_text(json.dumps(report,indent=2)+"\n")
        print(result,flush=True)
    revision("REPLICA-QA-7421")
    receipt=approved("install","--source",source,"--target",target)
    probe("v1","REPLICA-QA-7421")
    revision("REPLICA-QA-9816")
    approved("update","--source",source,"--installation-id",receipt["installation_id"])
    probe("v2","REPLICA-QA-9816")
    approved("rollback","--installation-id",receipt["installation_id"],"--version-id",receipt["version_id"])
    probe("rollback","REPLICA-QA-7421")

"""Reproduce the bounded Scenario native Collection Preview without model calls.

Use an already installed candidate CLI, an already available pinned Scenario
Git object, and the existing upstream-supported native skills CLI. Only
temporary projects are installed. No upstream scripts are executed, no source
upload or publication, no user environment is touched.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile

PIN = "e179d186aefa3ea463ab2a36f6dea373b73c01d3"
NAMES = ["scenario-mangaka", "scenario-comic-creator", "scenario", "scenario-text-overlay"]


def run(source, cli, installer):
    with tempfile.TemporaryDirectory(prefix="scenario-collection-preview-") as temp:
        root = Path(temp).resolve()
        home = root / "home"; home.mkdir()
        project = root / "project"; project.mkdir()
        checkout = root / "source"
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TMPDIR")}
        env.update(HOME=str(home), SKILLTRACE_COLLECTION="1", DISABLE_TELEMETRY="1",
                   DO_NOT_TRACK="1", CI="1", NO_COLOR="1", GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
                   GIT_TERMINAL_PROMPT="0")
        def call(*args, expected=0, cwd=root, json_output=True):
            p = subprocess.run(list(map(str,args)), cwd=cwd, env=env, capture_output=True,
                               text=True, timeout=120)
            if p.returncode != expected:
                raise RuntimeError(f"Unexpected exit {p.returncode} for {args[0]}")
            return json.loads(p.stdout) if json_output else p.stdout.strip()
        # The object store may be shallow/partial. Never fetch missing objects
        # or make a mutable checkout of unrelated upstream packages. The native
        # installer receives an isolated, reviewed four-Skill test input only.
        manifest = root/"manifest.json"
        manifest.write_text(json.dumps({"schema_version":"skilltrace-collection-graph-input/v1",
            "sources":[{"repository":"https://github.com/scenario-labs/skills","local_repo":str(source),
                        "commit":PIN,"entry":f"skills/{name}/SKILL.md"} for name in NAMES]}))
        observation = call(cli,"collection","graph","--manifest",manifest)
        keys = {r["pin"]["entry"].split("/")[1]: k for k,r in observation["nodes"].items()}
        scopes = {}
        for k,r in observation["nodes"].items():
            detection=r["detection"]
            name=r["pin"]["entry"].split("/")[1]
            decisions={}
            for p in detection["proposals"]:
                if p["status"]=="present_in_tree":
                    role="required" if p["source"]=="SKILL.md" else "advisory"
                elif name=="scenario" and p["status"]=="outside_package":
                    role="excluded"
                else:
                    raise RuntimeError("Unexpected source relation in fixed fixture")
                decisions[p["id"]]={"role":role}
            scopes[k]={"detection_sha256":detection["detection_sha256"],"decisions":decisions}
        relations=[]
        for src,dst,role,active in [
                ("scenario-mangaka","scenario-comic-creator","required",True),
                ("scenario-mangaka","scenario","required",True),
                ("scenario-mangaka","scenario-text-overlay","required",True),
                ("scenario-comic-creator","scenario-text-overlay","required",True),
                ("scenario-comic-creator","scenario-mangaka","advisory",False)]:
            key=keys[src]
            relations.append({"source":key,"target":keys[dst],"role":role,"active":active,
                "evidence_path":"SKILL.md","evidence_sha256":observation["nodes"][key]["detection"]["documents"]["SKILL.md"]})
        review = root/"review.json"
        review.write_text(json.dumps({"observation_sha256":observation["observation_sha256"],
             "roots":[keys["scenario-mangaka"]],"complete":list(keys.values()),"scopes":scopes,"relations":relations}))
        flags=("--manifest",manifest,"--review",review,"--platform","codex")
        selection=call(cli,"collection","native-handoff",*flags)
        assert set(selection["packages"])==set(NAMES)
        call(cli,"collection","handoff",*flags,expected=2,json_output=False)
        checkout.mkdir()
        for alias, packet in selection["packages"].items():
            parent=PurePosixPath(packet["pin"]["entry"]).parent
            for path,row in packet["files"].items():
                rel=PurePosixPath(path)
                assert not rel.is_absolute() and ".." not in rel.parts and row["mode"] in ("100644","100755")
                raw=subprocess.check_output(["git","-C",str(source),"-c","protocol.allow=never","cat-file","blob",row["oid"]],env=env)
                assert hashlib.sha256(raw).hexdigest()==row["sha256"] and len(raw)==row["bytes"]
                dest=checkout/parent/rel
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(raw)
                dest.chmod(0o755 if row["mode"]=="100755" else 0o644)
        call("git","init","-q",cwd=project,json_output=False)
        call(installer,"add",checkout,"--skill",*NAMES,"--agent","codex","--copy","--yes","--json",
             cwd=project,json_output=False)
        assert {p.name for p in (project/".agents/skills").iterdir()}==set(NAMES)
        verified=call(cli,"collection","native-handoff",*flags,"--project",project)
        assert verified["status"]=="native_copy_verified"
        counts={k:len(v["files"]) for k,v in verified["packages"].items()}
        assert sum(counts.values())==36
        entry=project/".agents/skills/scenario-mangaka/SKILL.md"
        original=entry.read_bytes()
        entry.write_bytes(original+b"\n")
        changed=call(cli,"collection","native-handoff",*flags,"--project",project,expected=3)
        assert changed["status"]=="native_copy_mismatch" and entry.read_bytes()==original+b"\n"
        return {"status":"PASS","pin":PIN,"version":call(cli,"--version",json_output=False),
                "native_installer":call(installer,"--version",json_output=False),
                "scope":"four reviewed Skill directories, native copy from local byte-verified fixture, not plugin deployment",
                "files":counts,"review_sha256":verified["review_sha256"],
                "checks":["native_selection","managed_plugin_refusal","copy_installer",
                          "exact_native_readback","tamper_refusal_no_mutation"],"model_calls":0}


if __name__=="__main__":
    ap=argparse.ArgumentParser(__doc__)
    ap.add_argument("--source",type=Path,required=True)
    ap.add_argument("--cli",type=Path,required=True)
    ap.add_argument("--installer",type=Path,required=True)
    ap.add_argument("--wheel",type=Path, help="Candidate wheel installed under the supplied CLI")
    ap.add_argument("--out",type=Path, help="Write a new receipt file")
    args=ap.parse_args()
    result=run(args.source.resolve(), args.cli.resolve(), args.installer.absolute())
    if args.wheel:
        result["candidate_wheel_sha256"]=hashlib.sha256(args.wheel.read_bytes()).hexdigest()
    rendered=json.dumps(result,indent=2)
    if args.out:
        with args.out.open("x",encoding="utf-8") as output:
            output.write(rendered+"\n")
    print(rendered)

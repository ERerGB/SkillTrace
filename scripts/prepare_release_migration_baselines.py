#!/usr/bin/env python3
"""Acquire pinned history: official releases or reproducible repository version builds."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from run_artifact_tests import wheel_version

ROOT=Path(__file__).resolve().parent.parent
LEDGER=ROOT/"docs/release-migration-baselines.json"
REPO="ERerGB/SkillTrace"

def run(*args,cwd=ROOT):
    subprocess.run([str(a) for a in args],cwd=cwd,check=True)

def output(*args):
    return subprocess.check_output([str(a) for a in args],cwd=ROOT,text=True).strip()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    for item in json.loads(LEDGER.read_text()):
        version=item["version"];name=f"skills_auditor-{version}-py3-none-any.whl";wheel=out/name
        if not wheel.exists():
            if item.get("kind","release")=="release":
                run("gh","release","download","v"+version,"--repo",REPO,"--pattern",name,"--dir",out)
            elif item["kind"]=="source-build":
                commit=item["commit"]
                if subprocess.run(["git","cat-file","-e",commit+"^{commit}"],cwd=ROOT,capture_output=True).returncode:
                    run("git","fetch","--no-tags","--depth=1","https://github.com/"+REPO+".git",commit)
                if output("git","rev-parse",commit+"^{commit}")!=commit:
                    raise ValueError("Historical source commit differs")
                with tempfile.TemporaryDirectory(prefix="skilltrace-source-build-") as d:
                    archive=Path(d)/"source.tar";source=Path(d)/"source";source.mkdir()
                    run("git","archive","--format=tar","--output",archive,commit)
                    run("tar","-xf",archive,"-C",source)
                    run(sys.executable,"-m","build","--no-isolation","--wheel","--outdir",out,cwd=source)
            else:
                raise ValueError("Unknown baseline provenance")
        actual=hashlib.sha256(wheel.read_bytes()).hexdigest()
        if actual!=item["sha256"] or wheel_version(wheel)!=version:
            raise ValueError("Historical wheel hash/version mismatch: "+version)
        print(version,item.get("kind","release"),item.get("commit","official-wheel"),actual,flush=True)

if __name__=="__main__":main()

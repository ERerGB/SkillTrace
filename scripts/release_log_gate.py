#!/usr/bin/env python3
"""Fail release tests on unexpected diagnostics, even when the command exits zero.

Only scan isolated test/build output. Receipts record categories and line numbers,
not log text or command arguments. User/private Agent traces are never inputs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

LIMIT = 32 * 1024 * 1024
RULES = {
    "python-warning": re.compile(r"\b(?:ResourceWarning|RuntimeWarning|DeprecationWarning|PendingDeprecationWarning|FutureWarning):"),
    "uncaught-exception": re.compile(r"Traceback \(most recent call last\):|Exception ignored in:|Task exception was never retrieved|UnhandledPromiseRejection(?:Warning)?|^\s*panic:", re.I),
    "credential-shaped": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk-(?:proj-)?[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})\b"),
}

# Narrow, exact-path-specific third-party pip vendor deprecations observed
# in the freshly created CPython 3.12 venv; keep them visible, not blocking.
PIP_ADVISORIES=(
    re.compile(r"/site-packages/pip/_internal/metadata/importlib/_envs.py:\d+: DeprecationWarning: pkg_resources is deprecated as an API\."),
    re.compile(r"/site-packages/pip/_internal/metadata/importlib/_dists.py:\d+: DeprecationWarning: Unimplemented abstract methods \{'locate_file'\}"),
    re.compile(r"/site-packages/pip/_vendor/truststore/__init__.py:\d+: DeprecationWarning: check_hostname requires server_hostname\s*$"),
)

def scan(data):
    if len(data) > LIMIT:
        return [{"rule":"output-over-limit","line":None}]
    try:
        text=data.decode("utf-8")
    except UnicodeError:
        return [{"rule":"invalid-text","line":None}]
    findings=[]
    for number,line in enumerate(text.splitlines(),1):
        for rule,pattern in RULES.items():
            if pattern.search(line):
                if rule=="python-warning" and any(p.search(line) for p in PIP_ADVISORIES):
                    findings.append({"rule":"pip-vendor-deprecation","line":number,"advisory":True})
                else:
                    findings.append({"rule":rule,"line":number})
    return findings

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--label",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("command",nargs=argparse.REMAINDER)
    args=p.parse_args(argv)
    command=args.command
    if command[:1]==["--"]:command=command[1:]
    if not command:p.error("command is required")
    env=dict(os.environ,PYTHONWARNINGS="default::ResourceWarning,default::RuntimeWarning,default::DeprecationWarning,default::FutureWarning",PYTHONUNBUFFERED="1")
    with tempfile.TemporaryFile() as log:
        child=subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT)
        log.seek(0)
        data=log.read(LIMIT+1)
    findings=scan(data)
    result={"schema_version":1,"label":args.label,"status":"PASS" if child.returncode==0 and not any(not f.get("advisory") for f in findings) else "BLOCKED",
            "exit_code":child.returncode,"output_sha256":hashlib.sha256(data).hexdigest(),"bytes_scanned":len(data),"findings":findings}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    if any(f["rule"] in {"credential-shaped","output-over-limit","invalid-text"} for f in findings):
        print("Output suppressed; inspect only in the authorized isolated environment.")
    else:
        sys.stdout.buffer.write(data);sys.stdout.buffer.flush()
    print("Release log gate "+result["status"]+": "+args.label+"; findings="+str(len(findings)))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__":raise SystemExit(main())

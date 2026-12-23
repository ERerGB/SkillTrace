#!/usr/bin/env python3
"""Build versioned public documentation from the same release commit; verify site readback."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from run_artifact_tests import resolve_wheel, wheel_version

ROOT=Path(__file__).resolve().parents[1]
LIMIT=8*1024*1024

def sha(data):return hashlib.sha256(data).hexdigest()

def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])

def source(version,commit):
    if git("rev-parse","HEAD").decode().strip()!=commit:
        raise ValueError("document source commit must be the checked-out candidate")
    files=git("ls-tree","-r","--name-only","-z",commit,"README.md","SKILL.md","docs").decode().split("\0")
    files={name:git("show",commit+":"+name) for name in files if name}
    for lang in ("docs/","docs/zh-CN/"):
        for name in ("install.md","getting-started.md","releases/README.md","releases/"+version+".md"):
            path=lang+name
            if path not in files or version not in files[path].decode():
                raise ValueError("missing or stale release documentation: "+path)
        if ("releases/download/v"+version+"/skills_auditor-"+version+"-py3-none-any.whl").encode() not in files[lang+"install.md"]:
            raise ValueError("installation asset version mismatch: "+lang)
        if ("["+version+"]("+version+".md)").encode() not in files[lang+"releases/README.md"]:
            raise ValueError("release index missing candidate: "+lang)
    if ("--branch v"+version).encode() not in files["README.md"]:
        raise ValueError("README stable installation version mismatch")
    return files

def generate(version,commit,wheel,out):
    files=source(version,commit)
    manifest={"schema_version":1,"version":version,"commit":commit,"wheel_sha256":sha(wheel.read_bytes()),
              "files":{k:sha(v) for k,v in sorted(files.items())}}
    out.mkdir(parents=True,exist_ok=True)
    manifest_bytes=(json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode()
    (out/"release-docs-manifest.json").write_bytes(manifest_bytes)
    with ZipFile(out/("skilltrace-docs-"+version+".zip"),"w",compression=ZIP_DEFLATED) as z:
        for name,data in sorted({**files,"release-docs-manifest.json":manifest_bytes}.items()):
            info=ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=ZIP_DEFLATED;info.external_attr=0o644<<16
            z.writestr(info,data)
    return manifest

class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.text=[];self.links=[];self.meta={};self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
        if tag=="meta":
            values=dict(attrs)
            if values.get("name"):self.meta[values["name"]]=values.get("content")
        for key,value in attrs:
            if tag=="a" and key=="href":self.links.append(value)
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip:self.skip-=1
    def handle_data(self,value):
        if not self.skip:self.text.append(value)

def fetch(origin,path):
    url=origin+path
    request=Request(url,headers={"Cache-Control":"no-cache","User-Agent":"SkillTrace release docs verifier"})
    with urlopen(request,timeout=15) as response:
        if urlsplit(response.geturl()).netloc!=urlsplit(origin).netloc:
            raise ValueError("unexpected redirect outside selected site")
        data=response.read(LIMIT+1)
        if len(data)>LIMIT:raise ValueError("site response exceeds bound")
        return data

def site_check(origin,expected,get=fetch):
    u=urlsplit(origin)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.path not in ("","/") or u.query or u.fragment:
        raise ValueError("provide a concrete HTTPS documentation origin")
    origin=origin.rstrip("/")
    version=expected["version"]
    rows=[]
    def check(path,fn):
        try:ok=fn(get(origin,path))
        except Exception as e:
            rows.append({"path":path,"status":"BLOCKED","reason":type(e).__name__});return
        rows.append({"path":path,"status":"PASS" if ok else "BLOCKED"})
    check("/release-docs-manifest.json",lambda b:json.loads(b)==expected)
    for lang in ("","/zh-cn"):
        for route in ("/docs/releases/","/docs/releases/"+version,"/docs/install","/docs/getting-started"):
            def content(data,route=route):
                page=Page();page.feed(data.decode("utf-8"))
                visible=" ".join(page.text)
                if version not in visible:return False
                source_prefix="docs/zh-CN/" if lang else "docs/"
                source_name={
                    "/docs/releases/":"releases/README.md",
                    "/docs/releases/"+version:"releases/"+version+".md",
                    "/docs/install":"install.md","/docs/getting-started":"getting-started.md"}[route]
                if page.meta.get("skilltrace-release-commit")!=expected["commit"] or page.meta.get("skilltrace-source-sha256")!=expected["files"].get(source_prefix+source_name):
                    return False
                if route=="/docs/releases/":return any(link and link.rstrip("/").endswith("/"+version) for link in page.links)
                if route=="/docs/install":return ("skills_auditor-"+version+"-py3-none-any.whl") in visible
                if route=="/docs/getting-started":return ("--branch v"+version) in visible
                return True
            check(lang+route,content)
    return rows

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate",type=Path)
    p.add_argument("--commit")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--site")
    a=p.parse_args(argv)
    if a.manifest:
        if not a.site:p.error("verify a supplied manifest against an explicit site")
        manifest=json.loads(a.manifest.read_text())
    else:
        if not a.candidate or not a.commit:p.error("candidate wheel and commit required")
        wheel=resolve_wheel(a.candidate)
        manifest=generate(wheel_version(wheel),a.commit,wheel,a.out)
    rows=site_check(a.site,manifest) if a.site else []
    result={"status":"BLOCKED" if any(r["status"]!="PASS" for r in rows) else "PASS","scope":"published-site" if a.site else "candidate-source-and-artifact","version":manifest["version"],"commit":manifest["commit"],"wheel_sha256":manifest["wheel_sha256"],"checks":rows}
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"docs-gate.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__":raise SystemExit(main())

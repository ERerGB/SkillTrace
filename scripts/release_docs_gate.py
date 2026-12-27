#!/usr/bin/env python3
"""Build versioned public documentation from the same release commit; verify site readback."""
import argparse
import hashlib
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor
import json
import re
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

def heading_levels(data):
    levels=[]; fence=None
    for line in data.decode("utf-8").splitlines():
        marker=re.match(r"^ {0,3}(`{3,}|~{3,})",line)
        if marker:
            token=marker.group(1)
            if fence is None:fence=token
            elif token[0]==fence[0] and len(token)>=len(fence):fence=None
            continue
        if fence is None:
            match=re.match(r"^ {0,3}(#{1,6})[ \t]+",line)
            if match:levels.append(len(match.group(1)))
    return levels

def code_blocks(data):
    blocks=[]; fence=None; body=[]
    for line in data.decode("utf-8").splitlines(keepends=True):
        marker=re.match(r"^ {0,3}(`{3,}|~{3,})",line)
        if marker:
            token=marker.group(1)
            if fence is None:
                fence=token;body=[];continue
            if token[0]==fence[0] and len(token)>=len(fence):
                blocks.append("".join(body));fence=None;continue
        if fence is not None:body.append(line)
    if fence is not None:raise ValueError("unclosed code fence")
    return blocks

def bilingual_pairs(files):
    # Match the current public bilingual publisher's page set; release pages
    # are dynamic. An English-only engineering doc outside that set is allowed.
    published=("getting-started","install","examples","workspace-management","managed-lifecycle","security",
               "skill-trace","troubleshooting","alternatives","ci","vendir-integration","grok-environments",
               "workspace-catalog","feature-flags","feedback","resource-scopes","skill-contract","integration-contract","source-identity")
    english={"docs/"+x+".md" for x in published}
    english.update(x for x in files if re.fullmatch(r"docs/releases/(?:README|next|\d+\.\d+\.\d+)\.md",x))
    for name in sorted(english):
        other="docs/zh-CN/"+name.removeprefix("docs/")
        if name not in files or other not in files:
            raise ValueError("missing bilingual publication page: "+name)
        if heading_levels(files[name])!=heading_levels(files[other]):
            raise ValueError("bilingual publisher heading mismatch: "+other)
        if code_blocks(files[name])!=code_blocks(files[other]):
            raise ValueError("bilingual publisher command example mismatch: "+other)

MIGRATION_HEADINGS = {
    "docs/": ("Deprecations and migration", "Deprecated or removed",
              "Compatibility and migration steps", "Verification and rollback"),
    "docs/zh-CN/": ("弃用与迁移", "弃用或移除", "兼容性与迁移步骤", "验证与回滚"),
}

def migration_notes(files, version):
    # 0.15.0 is already public: do not change its historical release notes.
    # Candidates using that version must carry the pending draft instead.
    page = "next" if tuple(map(int, version.split("."))) <= (0, 15, 0) else version
    for lang, headings in MIGRATION_HEADINGS.items():
        path = lang + "releases/" + page + ".md"
        if path not in files:
            raise ValueError("missing deprecation and migration release notes: " + path)
        # Ignore fenced code (including fake headings) and require exactly one
        # nonempty subsection in the version-specific migration section.
        sections = []
        fence = None
        for line in files[path].decode("utf-8").splitlines():
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if marker:
                token = marker.group(1)
                if fence is None:
                    fence = token
                elif token[0] == fence[0] and len(token) >= len(fence):
                    fence = None
                continue
            if fence is not None:
                continue
            heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$", line)
            if heading:
                sections.append((len(heading[1]), heading[2], []))
            elif sections and line.strip():
                sections[-1][2].append(line.strip())
        parents = [i for i, row in enumerate(sections) if row[:2] == (2, headings[0])]
        if len(parents) != 1:
            raise ValueError("missing or duplicate migration heading: " + path)
        children = []
        for row in sections[parents[0] + 1:]:
            if row[0] <= 2:
                break
            if row[0] == 3:
                children.append(row)
        if [row[1] for row in children] != list(headings[1:]) or any(
            not row[2] or all(not re.search(r"[^\W_]", line) for line in row[2])
            for row in children
        ):
            raise ValueError("missing or empty migration subsection: " + path)

def source(version,commit):
    if git("rev-parse","HEAD").decode().strip()!=commit:
        raise ValueError("document source commit must be the checked-out candidate")
    files=git("ls-tree","-r","--name-only","-z",commit,"README.md","SKILL.md","docs").decode().split("\0")
    files={name:git("show",commit+":"+name) for name in files if name}
    bilingual_pairs(files)
    migration_notes(files,version)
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
    sdists=list(wheel.parent.glob("skills_auditor-"+version+".tar.gz"))
    if len(sdists)!=1:raise ValueError("exactly one matching source distribution required")
    manifest={"schema_version":1,"version":version,"commit":commit,"wheel_sha256":sha(wheel.read_bytes()),"sdist_sha256":sha(sdists[0].read_bytes()),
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
        super().__init__();self.text=[];self.links=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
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
    # The existing OSS Traffic Ops publisher already emits a source commit
    # and rendered-byte SHA-256 map at /docs-release.json. Reuse it rather than
    # inventing another per-page identity protocol.
    published={}
    def renderer_manifest(data):
        value=json.loads(data)
        pages=value.get("pages")
        if value.get("source")!=expected["commit"] or not isinstance(pages,dict) or not 1<=len(pages)<=256:
            return False
        if any(not isinstance(path,str) or not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path or
               not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest) for path,digest in pages.items()):
            return False
        published.update(pages)
        return True
    check("/docs-release.json",renderer_manifest)
    check("/release-docs-manifest.json",lambda b:json.loads(b)==expected)
    for lang in ("","/zh-cn"):
        for route in ("/docs/releases/","/docs/releases/"+version,"/docs/install","/docs/getting-started"):
            def content(data,route=route):
                page=Page();page.feed(data.decode("utf-8"))
                visible=" ".join(page.text)
                if version not in visible:return False
                if published.get(lang+route)!=sha(data):
                    return False
                if route=="/docs/releases/":return any(link and link.rstrip("/").endswith("/"+version) for link in page.links)
                if route=="/docs/install":return ("skills_auditor-"+version+"-py3-none-any.whl") in visible
                if route=="/docs/getting-started":return ("--branch v"+version) in visible
                return True
            check(lang+route,content)
    for page in ("feature-flags", "feedback"):
        if "docs/"+page+".md" in expected["files"]:
            for lang in ("","/zh-cn"):
                path=lang+"/docs/"+page
                check(path,lambda data,path=path: published.get(path)==sha(data))
    verified_paths={r["path"] for r in rows}
    def other_page(path):
        try:ok=sha(get(origin,path))==published[path]
        except Exception as e:return {"path":path,"status":"BLOCKED","reason":type(e).__name__}
        return {"path":path,"status":"PASS" if ok else "BLOCKED"}
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows.extend(pool.map(other_page,sorted(set(published)-verified_paths)))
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
        if not a.candidate or not a.commit:p.error("candidate wheel/source distribution and commit required")
        wheel=resolve_wheel(a.candidate)
        manifest=generate(wheel_version(wheel),a.commit,wheel,a.out)
    rows=site_check(a.site,manifest) if a.site else []
    result={"status":"BLOCKED" if any(r["status"]!="PASS" for r in rows) else "PASS","scope":"published-site" if a.site else "candidate-source-and-artifact","version":manifest["version"],"commit":manifest["commit"],"wheel_sha256":manifest["wheel_sha256"],"checks":rows}
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"docs-gate.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__":raise SystemExit(main())

"""Routing acceptance on exact pinned public Skill package trees.

Only Git objects and local bytes are read; no upstream instructions, scripts,
plugins, tools, or network requests are executed. Explicit manually verified
identity relations are fixtures, not automatic origin inference.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
import zipfile

from runtime_routing_extended import Fixture

EDU="17b648edd3aeab085f3cae80c5c0d769b71cf7c1"
AIPOCH="e12621d6a3bdc8ef2def65d467bcf0590cbf761a"
EDU_NAME="formative-assessment-loop-designer"
MIRROR="adaptive-hint-sequence-designer"
MED_NAME="cover-letter-drafter"


def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args])


def tree(repo,rev,root):
    return git(repo,"rev-parse",rev+":"+root).decode().strip()


def export(repo,rev,root,dst):
    dst.mkdir(parents=True)
    prefix=root+"/"
    for row in git(repo,"ls-tree","-r","-z",rev,"--",root).split(b"\0"):
        if not row:continue
        meta,rawpath=row.split(b"\t",1)
        mode,kind,oid=meta.decode().split()
        path=rawpath.decode()
        assert path.startswith(prefix) and kind=="blob" and mode in {"100644","100755"}
        relative=Path(path[len(prefix):])
        assert not relative.is_absolute() and ".." not in relative.parts
        output=dst/relative
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_bytes(git(repo,"cat-file","blob",oid))
        output.chmod(0o755 if mode=="100755" else 0o644)


def digest(root):
    result=hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            # Immutable snapshot removes writable bits; executable identity is preserved.
            result.update(str(p.relative_to(root)).encode()+b"\0")
            result.update(str(bool(p.stat().st_mode & 0o111)).encode()+b"\0")
            result.update(hashlib.sha256(p.read_bytes()).digest())
    return result.hexdigest()


def replace(repo,rev,entry,dst):
    shutil.rmtree(dst)
    export(repo,rev,entry,dst)


def uid(repo,canonical):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,repo+"#"+canonical))


def run(root,cli,repos,ids=None):
    f=Fixture(root,cli);checks=[]
    ids = ids or {}
    def check(label,expected,actual):
        ok=expected==actual and type(expected)==type(actual)
        checks.append({"step":label,"expected":expected,"observed":actual,"status":"passed" if ok else "failed"})
        if not ok:raise AssertionError(label)
    e=repos/"D06"; m=repos/"D11"
    canon="skills/ai-learning-science/"+EDU_NAME
    plugin="plugins/edu-ai/skills/"+EDU_NAME
    complete="plugins/education-agent-skills/skills/"+EDU_NAME
    canonical_id=ids.get(canon) or uid("GarethManning/education-agent-skills",canon)
    # Exact actual generated packaging relationship has been verified from repository build script.
    source=root/"education-source"
    export(e,EDU,canon,source/EDU_NAME)
    h_default=digest(source/EDU_NAME)
    check("education-generated-plugin-distinct-tree",True,tree(e,EDU,canon)!=tree(e,EDU,plugin))
    check("education-two-plugin-generated-trees",tree(e,EDU,plugin),tree(e,EDU,complete))
    f.source("edu",source,[EDU_NAME])
    edu=f.workspace("edu",["edu"],{EDU_NAME:canonical_id})
    f.deploy("edu")
    native=f.native(edu,EDU_NAME)
    check("education-default-bytes",h_default,digest(native))
    replace(e,EDU,plugin,source/EDU_NAME);h_routed=digest(source/EDU_NAME)
    p,path=f.deploy("edu");binding=f.bind("edu",p,path)
    b=binding["bindings"][0]
    check("education-single-portable-identity",canonical_id,b["portable_skill_id"])
    check("education-routed-artifact",h_routed,digest(native))
    check("education-plugin-reference-split",True,(native/"references/example-output.md").is_file())
    f.switch("edu","off")
    check("education-off-exact-canonical",h_default,digest(native))
    check("education-off-reference-layout-restored",False,(native/"references/example-output.md").is_file())
    f.switch("edu","on")
    check("education-on-exact-generated",h_routed,digest(native))
    # Byte-identical source and two plugin mirrors should not manufacture a routed version.
    mirror_paths=["skills/ai-learning-science/"+MIRROR,"plugins/edu-ai/skills/"+MIRROR,
                  "plugins/education-agent-skills/skills/"+MIRROR]
    check("education-byte-identical-three-git-trees",1,len({tree(e,EDU,p) for p in mirror_paths}))
    mirror_src=root/"mirror-source";export(e,EDU,mirror_paths[0],mirror_src/MIRROR)
    f.source("mirror",mirror_src,[MIRROR]);f.workspace("mirror",["mirror"],{MIRROR:ids.get(mirror_paths[0]) or uid("GarethManning/education-agent-skills",mirror_paths[0])})
    f.deploy("mirror");replace(e,EDU,mirror_paths[1],mirror_src/MIRROR)
    p,path=f.deploy("mirror");check("education-identical-distribution-no-version-change",0,p["summary"]["changes"])
    check("education-identical-distribution-not-bindable", "routing_scope",
          f.call("routing","bind","mirror",path,"--approve-plan-id",p["plan_id"],expected=3)["code"])
    # Two distinct implementations with overlapping name are not a version family.
    med1="scientific-skills/Academic Writing/"+MED_NAME
    med2="awesome-med-research-skills/Academic Writing/"+MED_NAME
    sid1=ids.get(med1) or uid("aipoch/medical-research-skills",med1);sid2=ids.get(med2) or uid("aipoch/medical-research-skills",med2)
    src1=root/"med1";src2=root/"med2"
    export(m,AIPOCH,med1,src1/MED_NAME);export(m,AIPOCH,med2,src2/MED_NAME)
    h1=digest(src1/MED_NAME);h2=digest(src2/MED_NAME)
    check("aipoch-distinct-real-implementation",True,h1!=h2)
    f.source("med-one",src1,[MED_NAME]);f.source("med-two",src2,[MED_NAME])
    sc=f.workspace("medical-scientific",["med-one"],{MED_NAME:sid1})
    aw=f.workspace("medical-awesome",["med-two"],{MED_NAME:sid2})
    amb=f.workspace("ambiguous",["med-one","med-two"])
    p=f.call("plan","ambiguous","--plan-out",root/"ambiguous.json",expected=3)
    check("aipoch-same-name-ambiguous-plan-blocked","blocked",p["status"])
    check("aipoch-ambiguous-no-native-target",False,(f.native(amb,MED_NAME)).exists())
    f.deploy("medical-scientific","medical-awesome")
    check("aipoch-scientific-native",h1,digest(f.native(sc,MED_NAME)))
    check("aipoch-awesome-native",h2,digest(f.native(aw,MED_NAME)))
    # Local inert draft marker only; upstream git objects, instructions and script bytes are untouched.
    (src1/MED_NAME/"synthetic-routing-draft.txt").write_text("TEST-ONLY-DRAFT")
    h1draft=digest(src1/MED_NAME)
    p,path=f.deploy("medical-scientific")
    binding=f.bind("medical-scientific",p,path)
    check("aipoch-independent-identity-scientific",sid1,binding["bindings"][0]["portable_skill_id"])
    check("aipoch-distinct-uid",True,sid1!=sid2)
    f.switch("medical-scientific","off")
    check("aipoch-default-only-scientific",h1,digest(f.native(sc,MED_NAME)))
    check("aipoch-off-other-unchanged",h2,digest(f.native(aw,MED_NAME)))
    f.switch("medical-scientific","on")
    check("aipoch-routed-only-scientific",h1draft,digest(f.native(sc,MED_NAME)))
    check("aipoch-on-other-unchanged",h2,digest(f.native(aw,MED_NAME)))
    # Native same-name decoy from the other actual implementation must block routing.
    decoy=sc/".agents/skills/foreign-cover-letter"
    export(m,AIPOCH,med2,decoy)
    check("aipoch-native-same-name-decoy-status","unknown",f.call("routing","status","medical-scientific",expected=3)["mode"])
    f.call("routing","plan","medical-scientific","off","--plan-out",root/"decoy-plan.json",expected=3)
    check("aipoch-decoy-preserved",h2,digest(decoy))
    check("aipoch-active-not-replaced",h1draft,digest(f.native(sc,MED_NAME)))
    return {"scope":"exact public package trees + inert test-only local draft; no upstream execution; manually established provenance",
        "pins":{"GarethManning/education-agent-skills":EDU,"aipoch/medical-research-skills":AIPOCH},"checks":checks}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli",type=Path,required=True);p.add_argument("--wheel",type=Path,required=True)
    p.add_argument("--git-objects",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    installed=Path(subprocess.check_output([str(a.cli.parent/"python"),"-c","import skills_auditor; print(skills_auditor.__file__)"],cwd="/tmp",text=True).strip()).parent.parent
    with zipfile.ZipFile(a.wheel) as z:
        for n in z.namelist():
            if n.startswith("skills_auditor/") and n.endswith(".py"):assert (installed/n).read_bytes()==z.read(n)
    with tempfile.TemporaryDirectory(prefix="st81-source-routing-") as d:
        r=run(Path(d),a.cli,a.git_objects)
        r["wheel_sha256"]=hashlib.sha256(a.wheel.read_bytes()).hexdigest()
        a.out.write_text(json.dumps(r,indent=2)+"\n");print("checks",len(r["checks"]),"passed",sum(c["status"]=="passed" for c in r["checks"]))

if __name__=="__main__":main()

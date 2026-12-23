"""#79: evidence-based relationship preflight, not a Collection implementation.

Run against the exact released 0.14.2 wheel and already-approved immutable Git
objects. Never execute an upstream Skill, install a native plugin, infer full
dependency closure, or mutate the pinned source repositories. Typed edges are
human-reviewed fixture inputs; the ready-queue is a small reference oracle.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from graphlib import TopologicalSorter, CycleError
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--groups",type=Path,required=True)
p.add_argument("--repos",type=Path,required=True)
p.add_argument("--wheel",type=Path,required=True)
p.add_argument("--cli",type=Path,required=True)
p.add_argument("--out",type=Path,required=True)
a=p.parse_args()
sys.path.insert(0,str(a.groups))
from source_identity_admission import PINS, education_review
from runtime_routing_sources import export,digest
from runtime_routing_guard import verify_wheel
WHEEL_SHA="f2d1f5faeb06ad558e132b702092a151f8258ca62d49518d00a76cf593def149"
assert verify_wheel(a.cli,a.wheel)==WHEEL_SHA
assert subprocess.check_output([str(a.cli),"--version"],text=True).strip()=="skills-audit 0.14.2"
receipt={"release":"0.14.2","wheel_sha256":WHEEL_SHA,"scope":"pinned source and reviewed bounded graph experiments; no production parser, wrap implementation, native distribution or Agent behavior claim","checks":[],"source_pins":{k:{"repo":PINS[k][0],"commit":PINS[k][1]} for k in ("D01","D06")}}
def save():
 a.out.write_text(json.dumps(receipt,indent=2)+"\n")
def check(group,step,expected,actual):
 ok=type(expected) is type(actual) and actual==expected
 receipt["checks"].append(dict(group=group,step=step,expected=expected,observed=actual,status="passed" if ok else "failed"))
 save()
 if not ok:raise AssertionError(step)
def cli(*args,expected=0):
 proc=subprocess.run([str(a.cli),"workspace",*map(str,args)],capture_output=True,text=True,timeout=90)
 if proc.returncode!=expected:raise RuntimeError("unexpected installed CLI exit code")
 return json.loads(proc.stdout)
def index(rid,review=None):
 repo,rev,_=PINS[rid];args=["identity","index","--root",a.repos/rid,"--repository","https://github.com/"+repo,"--commit",rev]
 if review:args.extend(["--review",review])
 return cli(*args)
def content(rid,rel):
 repo,rev,_=PINS[rid]
 return subprocess.check_output(["git","-c","protocol.allow=never","-C",str(a.repos/rid),"show",rev+":"+rel],text=True)
def artifact(entry):
 return (entry["skill_id"],entry["artifact_id"],entry["artifact_revision"])

@dataclass(frozen=True)
class Node:
 key: tuple
 complete: bool = True
 valid: bool = True
 fail: bool = False
@dataclass(frozen=True)
class Edge:
 parent: str
 target: str
 kind: str
 condition: str = ""
def active(e,selected):
 return e.kind=="required" or (e.kind=="conditioned" and e.condition in selected)
def queue(nodes,edges,selected=(),already=()):
 """Bounded snapshot oracle. No dependency becomes known by mentioning it."""
 required={name:set() for name in nodes}
 for e in edges:
    if active(e,selected):required[e.parent].add(e.target)
 pending=set(nodes); success=set(already); blocked={}; order=[];keys=set(); receipts={}; executions=[]; reused=[]
 for n in list(pending):
    if not nodes[n].valid:blocked[n]="invalid"
    elif not nodes[n].complete:blocked[n]="scan_incomplete"
    elif any(x not in nodes for x in required[n]):blocked[n]="unresolved"
 pending-=set(blocked)
 while pending:
    bad={n for n in pending if any(dep in blocked for dep in required[n])}
    for n in bad:blocked[n]="dependency_blocked"
    pending-=bad
    ready=sorted(n for n in pending if required[n]<=success)
    if not ready:break
    order.append(ready)
    for n in ready:
        pending.remove(n)
        node=nodes[n]
        if node.fail:blocked[n]="wrap_failed";continue
        success.add(n)
        if node.key not in keys:
            keys.add(node.key)
            executions.append(n)
        else:
            reused.append(n)
        receipts[n]=node.key
 # Distinguish actual cyclic SCCs from dependents of a cycle.
 def cyclic(n,cur,seen):
    for dep in required[cur]:
        if dep==n:return True
        if dep in pending and dep not in seen and cyclic(n,dep,seen|{dep}):return True
    return False
 cyc={n for n in pending if cyclic(n,n,{n})}
 for n in pending:blocked[n]="cycle" if n in cyc else "cycle_dependence"
 return {"ready_batches":order,"success":sorted(success),"blocked":blocked,"wrapped_artifacts":len(keys),"wrap_executions":executions,"reused":reused,"receipts":receipts}
def synthetic(n,**kw):
 return Node((n,"artifact","v1"),**kw)

with tempfile.TemporaryDirectory(prefix="st79-preflight-") as td:
 tmp=Path(td)
 scenario=index("D01")
 check("released-index","scenario-all-existing-manifests-observed",207,scenario["summary"]["entries"])
 check("released-index","scenario-sibling-edges-not-automatically-inferred",0,scenario["summary"]["reference_edges"])
 sed={e["path"]:e for e in scenario["entries"]}
 comic="skills/scenario-comic-creator";manga="skills/scenario-mangaka";text="skills/scenario-text-overlay"
 for q in (comic,manga,text):
    check("source-evidence",q+"-resolved",True,bool(sed[q]["skill_id"]))
 com=content("D01",comic+"/SKILL.md");man=content("D01",manga+"/SKILL.md")
 check("source-evidence","comic-selects-manga-extension",True,"Manga adds `scenario-mangaka`" in com)
 check("source-evidence","manga-explicitly-runs-comic-parent",True,"`scenario-comic-creator`: run every phase" in man)
 check("source-evidence","both-refer-to-text-overlay",True,all("`scenario-text-overlay`" in x for x in (com,man)))
 receipt["scenario_review"]=[
 {"from":manga,"to":comic,"kind":"required_parent_protocol","evidence":"Overview, manga layer over comic; runs parent phases"},
 {"from":comic,"to":manga,"kind":"selection/optional_extension","evidence":"Overview, Manga adds the manga Skill; not a compulsory reverse packaging edge"},
 {"from":comic,"to":text,"kind":"conditional_selected_lettering","evidence":"Overview exact text"},
 {"from":manga,"to":text,"kind":"conditional_selected_lettering","evidence":"Overview lettering"}]
 # This is deliberately only the reviewed subgraph for a selected lettering route;
 # other Scenario dependencies remain outside this bounded oracle, not asserted absent.
 nodes={"M":Node(artifact(sed[manga])),"C":Node(artifact(sed[comic])),"T":Node(artifact(sed[text]))}
 edges=[Edge("M","C","required"),Edge("C","M","optional-extension"),Edge("M","T","conditioned","lettering"),Edge("C","T","conditioned","lettering")]
 res=queue(nodes,edges,{"lettering"})
 check("scenario","typed-reverse-edge-does-not-create-cycle",[["T"],["C"],["M"]],res["ready_batches"])
 check("scenario","shared-resolved-text-artifact-wrap-once",3,res["wrapped_artifacts"])
 check("scenario","both-incoming-lettering-edges-preserved",2,sum(e.target=="T" for e in edges))
 naive=queue(nodes,[Edge(e.parent,e.target,"required") for e in edges])
 check("scenario","naive-all-links-as-dependency-blocks-real-pair",{"C":"cycle","M":"cycle"},naive["blocked"])
 # Shared physical identity: no duplicate receipt on independent callers using
 # the same exact artifact/version; a different version must stay separate.
 diamond={"A":synthetic("A"),"B":synthetic("B"),"C":synthetic("C"),"D":Node(artifact(sed[text]))}
 de=[Edge("A","B","required"),Edge("A","C","required"),Edge("B","D","required"),Edge("C","D","required")]
 dm=queue(diamond,de)
 check("scheduler","diamond-ready-order",[["D"],["B","C"],["A"]],dm["ready_batches"])
 check("scheduler","diamond-one-receipt-per-resolved-artifact",4,dm["wrapped_artifacts"])
 duplicate={"B":synthetic("B"),"C":synthetic("C"),"D-direct":Node(artifact(sed[text])),"D-alias":Node(artifact(sed[text]))}
 dup_edges=[Edge("B","D-direct","required"),Edge("C","D-alias","required")]
 dups=queue(duplicate,dup_edges)
 check("scheduler","same-resolved-artifact-two-discovered-labels-one-wrap-action",3,len(dups["wrap_executions"]))
 check("scheduler","alias-reuses-completion-not-a-second-wrap",["D-direct"],dups["reused"])
 check("scheduler","both-alias-paths-retain-exact-receipt",True,dups["receipts"]["D-direct"]==dups["receipts"]["D-alias"])
 check("scheduler","both-parent-to-alias-edges-preserved",2,len(dup_edges))
 # A true cycle and a separate disconnected leaf; ancestors of cycle are blocked.
 cycle=queue({**nodes,"I":synthetic("I"),"P":synthetic("P")},[Edge("M","C","required"),Edge("C","M","required"),Edge("P","M","required")])
 check("scheduler","true-cycle-does-not-block-independent-nodes",["I","T"],cycle["success"])
 check("scheduler","cycle-is-distinct-from-dependent-parent",{"C":"cycle","M":"cycle","P":"cycle_dependence"},cycle["blocked"])
 missing=queue({"P":synthetic("P"),"L":synthetic("L"),"U":synthetic("U",complete=False),"Q":synthetic("Q")},[Edge("P","unknown","required"),Edge("Q","U","required")])
 check("scheduler","missing-and-incomplete-never-treated-as-leaves",["L"],missing["success"])
 check("scheduler","missing-incomplete-parent-reasons",{"P":"unresolved","U":"scan_incomplete","Q":"dependency_blocked"},missing["blocked"])
 naive_py=TopologicalSorter({"parent":{"not-yet-discovered"}})
 naive_py.prepare()
 check("scheduler","stdlib-unknown-predecessor-becomes-ready",["not-yet-discovered"],list(naive_py.get_ready()))
 unfinished=queue({"R":synthetic("R",complete=False),"L":synthetic("L")},[])
 check("scheduler","unfinished-detection-is-not-leaf",["L"],unfinished["success"])
 completed=queue({"R":synthetic("R"),"L":synthetic("L"),"new":synthetic("new")},[Edge("R","new","required")])
 check("scheduler","late-detected-required-edge-observed-before-parent",[["L","new"],["R"]],completed["ready_batches"])
 failure=queue({"P":synthetic("P",fail=True),"D":synthetic("D"),"I":synthetic("I"),"U":synthetic("U")},[Edge("P","D","required"),Edge("U","P","required")])
 check("scheduler","root-wrap-failure-preserves-descendant-and-independent-leaf",["D","I"],failure["success"])
 check("scheduler","wrap-failure-blocks-only-upstream",{"P":"wrap_failed","U":"dependency_blocked"},failure["blocked"])
 # Actual released CLI parser fault test, using a separate Git repo of disposable
 # manifest-only fixture copies. This is not evidence of an upstream formatter bug.
 fault=tmp/"fault-repo";fault.mkdir()
 def git(*args):
    return subprocess.check_output(["git","-c","core.hooksPath=/dev/null","-C",str(fault),*args],text=True).strip()
 git("init","-q");git("config","user.email","fixture@example.invalid");git("config","user.name","Fixture")
 for k,raw in ((comic,com),(manga,man),(text,content("D01",text+"/SKILL.md"))):
    path=fault/k/"SKILL.md";path.parent.mkdir(parents=True);path.write_text(raw)
 git("add",".");git("-c","commit.gpgsign=false","commit","-qm","valid fixture")
 valid=cli("identity","index","--root",fault,"--repository","https://github.com/skilltrace-fixtures/collection-preflight","--commit",git("rev-parse","HEAD"))
 check("released-index","baseline-three-synthetic-manifest-copies-resolved",3,valid["summary"]["logical_candidates"])
 (fault/manga/"SKILL.md").write_text("---\ndescription: malformed fixture no standard name\n---\n")
 git("add",".");git("-c","commit.gpgsign=false","commit","-qm","fault fixture")
 invalid=cli("identity","index","--root",fault,"--repository","https://github.com/skilltrace-fixtures/collection-preflight","--commit",git("rev-parse","HEAD"))
 bad={r["path"]:r for r in invalid["entries"]}
 check("released-index","malformed-root-reports-missing-name","missing_name",bad[manga]["manifest_issue"])
 check("released-index","malformed-root-has-no-selectable-identity",None,bad[manga]["skill_id"])
 check("released-index","two-valid-descendants-still-indexable",2,invalid["summary"]["logical_candidates"])
 # Education: explicit-only physical reference stays in package but not active
 # for routine formative assessment. The original review records it as a
 # materialized, non-installable artifact and not yet an activation policy.
 edu=index("D06")
 review=tmp/"review.json";review.write_text(json.dumps(education_review(a.repos/"D06",edu)))
 edu=index("D06",review)
 check("released-index","education-reviewed-reference-count",152,edu["summary"]["reference_edges"])
 router="plugins/educator-toolkit/skills/ai-literacy-learning-design"
 leaf="skills/ai-learning-science/formative-assessment-loop-designer"
 special="skills/ai-learning-science/cognitive-tutoring-architecture-designer"
 pkg="plugins/edu-ai/skills/formative-assessment-loop-designer"
 er={e["path"]:e for e in edu["entries"]}
 raw=content("D06",router+"/SKILL.md")
 check("source-evidence","education-explicit-only-gated",True,"explicitly names that skill/framework or confirms" in raw)
 check("source-evidence","canonical-special-no-auto-invocation",True,"disable-model-invocation: true" in content("D06",special+"/SKILL.md").split("---")[1])
 r1=next(e for e in edu["reference_edges"] if e["router_path"]==router and e["canonical_path"]==leaf)
 r2=next(e for e in edu["reference_edges"] if e["router_path"]==router and e["canonical_path"]==special)
 check("released-index","reference-edges-not-installable",[False,False],[r1["installable_entry"],r2["installable_entry"]])
 check("released-index","reference-record-has-no-activation-policy",True,all("condition" not in e for e in (r1,r2)))
 original=tmp/"original-education-package"; export(a.repos/"D06",PINS["D06"][1],router,original)
 copy=tmp/"damaged-education-package";shutil.copytree(original,copy)
 formative=Path(r1["reference_path"]).relative_to(router);tutoring=Path(r2["reference_path"]).relative_to(router)
 check("education","both-selected-and-explicit-only-assets-belong-to-package",[True,True],[(original/formative).is_file(),(original/tutoring).is_file()])
 full=digest(original);(copy/tutoring).unlink()
 check("education","missing-inactive-asset-fails-full-package-integrity",True,digest(copy)!=full)
 check("education","routine-formative-selected-file-remains-intact",hashlib.sha256((original/formative).read_bytes()).hexdigest(),hashlib.sha256((copy/formative).read_bytes()).hexdigest())
 check("education","explicit-tutoring-selected-file-is-missing",False,(copy/tutoring).is_file())
 check("education","upstream-export-original-unchanged",full,digest(original))
 # Route availability on manual reviewed selection, not actual model behavior.
 rn={"R":Node(artifact(er[router])),"F":Node(artifact(r1)),"T":Node(artifact(r2),valid=False),"L":synthetic("unrelated")}
 re=[Edge("R","F","conditioned","formative"),Edge("R","T","conditioned","explicit-tutoring")]
 routine=queue(rn,re,{"formative"}); explicit=queue(rn,re,{"explicit-tutoring"})
 check("education","routine-route-and-independent-leaf-can-complete",["F","L","R"],routine["success"])
 check("education","explicit-route-blocks-on-required-missing-reference",{"T":"invalid","R":"dependency_blocked"},explicit["blocked"])
 check("education","independent-leaves-survive-explicit-route-failure",["F","L"],explicit["success"])
 check("version","reviewed-education-forms-same-logical-id",er[leaf]["skill_id"],er[pkg]["skill_id"])
 check("version","canonical-and-generated-distinct-artifact-revisions",True,artifact(er[leaf])!=artifact(er[pkg]))
 different_version=queue({"old":Node(artifact(er[leaf])),"new":Node((er[leaf]["skill_id"],er[leaf]["artifact_id"],"synthetic-next-revision"))},[])
 check("version","same-logical-id-different-revision-two-receipts",2,different_version["wrapped_artifacts"])
 check("version","different-reviewed-package-shapes-two-receipts",2,queue({"direct":Node(artifact(er[leaf])),"pack":Node(artifact(er[pkg]))},[])["wrapped_artifacts"])
 receipt["education_review"]={"router":router,"routine_reference":r1["reference_path"],"explicit_only_reference":r2["reference_path"],"package_integrity":"fails when any required physical asset missing","route_availability":"selected route-only; not installation eligibility for entire malformed package"}
receipt["status"]="passed"
save()
print("passed",len(receipt["checks"]),"assertions",flush=True)

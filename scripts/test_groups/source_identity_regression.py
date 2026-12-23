"""Foundational installed-wheel identity regression, with opt-in real App Server.

Synthetic repos reproduce Education's reviewed package/reference topology and
AIPOCH's independent same-name objects. No third-party prompt/code execution.
The local and existing Cloudflare staging runner invoke the identical script.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from runtime_routing_extended import Fixture, Session, markers, revision
from runtime_routing_guard import exercise as guard_exercise, verify_wheel
from runtime_routing_sources import digest

REPOSITORY = "https://github.com/skilltrace-fixtures/identity"
LEAF = "routing-alpha-fixture"
PARENT = "routing-beta-fixture"
CANON = "canonical/" + LEAF
MIRROR = "packaged/" + LEAF
FOREIGN = "independent/" + LEAF
ROUTER = "suite/" + PARENT


def run(root, cli, check, model=None, effort="low", turn_receipts=None):
    f = Fixture(root, cli)
    repo = root / "repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    git("init", "-q")
    git("config", "user.email", "identity@example.invalid")
    git("config", "user.name", "Identity fixture")
    git("config", "commit.gpgsign", "false")
    def commit():
        git("add", ".")
        git("commit", "-qm", "fixture")
        return git("rev-parse", "HEAD")
    revision(repo / "canonical", "DEFAULT")
    shutil.rmtree(repo / "canonical" / PARENT)
    shutil.copytree(repo / CANON, repo / MIRROR)
    (repo / MIRROR / "generated.txt").write_text("generated packaging metadata")
    revision(repo / "independent", "ROUTED")
    shutil.rmtree(repo / "independent" / PARENT)
    revision(repo / "suite", "DEFAULT")
    shutil.rmtree(repo / "suite" / LEAF)
    (repo / "generator.md").write_text("Reviewed fixture: packaged leaf from canonical; suite embeds leaf reference.")
    old = commit()
    def index(rev, review=False, select=(), expected=0):
        args = ["identity", "index", "--root", repo, "--repository", REPOSITORY, "--commit", rev]
        if review:
            data = {"schema_version": "skills-auditor-workspace-source-identity-review/v1",
                    "repository": REPOSITORY, "commit": rev, "skill_ids": {},
                    "relations": {MIRROR: {"canonical_path": CANON, "evidence_path": "generator.md",
                                          "reason": "Reviewed fixture packaging"}},
                    "references": [{"router_path": ROUTER, "canonical_path": CANON,
                                    "reference_path": ROUTER + "/references/marker.txt",
                                    "evidence_path": "generator.md", "reason": "Reviewed fixture materialized reference"}]}
            file = root / "review.json"
            file.write_text(json.dumps(data))
            args.extend(["--review", file])
        for path in select:
            args.extend(["--select", path])
        return f.call(*args, expected=expected)
    raw = index(old)
    raw_rows = {r["path"]: r for r in raw["entries"]}
    check("identity", "unreviewed-paths-independent", 4, len({r["skill_id"] for r in raw_rows.values()}))
    reviewed = index(old, True)
    rows = {r["path"]: r for r in reviewed["entries"]}
    a, b, router = rows[CANON]["skill_id"], rows[FOREIGN]["skill_id"], rows[ROUTER]["skill_id"]
    check("identity", "reviewed-packages-share-identity", a, rows[MIRROR]["skill_id"])
    check("identity", "reviewed-packages-distinct-artifacts", True, rows[CANON]["artifact_id"] != rows[MIRROR]["artifact_id"])
    check("identity", "same-name-independent", True, a != b)
    edge = reviewed["reference_edges"][0]
    check("identity", "router-and-reference-lineage", [router, a, False], [edge["router_skill_id"], edge["skill_id"], edge["installable_entry"]])
    for paths in ((CANON, FOREIGN), (CANON, MIRROR), (edge["reference_path"],)):
        check("identity", "ambiguous-or-reference-selection-"+str(len(paths))+"-"+paths[-1],
              "source_identity_selection", index(old, True, paths, 3)["code"])
    sources = {"direct": CANON, "pack": MIRROR, "other": FOREIGN, "upper": ROUTER}
    for key, p in sources.items():
        dest = root / (key+"-source")
        shutil.copytree(repo / p, dest / Path(p).name)
        f.source(key, dest, [Path(p).name])
    projects = {}
    for key, p in sources.items():
        chosen = index(old, True, (p,))["declaration_skill_ids"]
        projects[key] = f.workspace(key, [key], chosen)
    f.deploy(*sources)
    def verified(key):
        value = f.call("verify", key)["targets"][0]["results"]
        assert len(value)==1
        item = value[0]
        return {k:item[k] for k in ("installation_id","version_id")}
    prior = {k:verified(k) for k in sources}
    check("isolation", "same-logical-independent-installations", True, prior["direct"]["installation_id"] != prior["pack"]["installation_id"])
    check("isolation", "different-package-versions", True, prior["direct"]["version_id"] != prior["pack"]["version_id"])
    check("isolation", "same-name-independent-installations", True, prior["direct"]["installation_id"] != prior["other"]["installation_id"])
    byte_prior = {k:digest(f.native(projects[k], Path(p).name)) for k,p in sources.items()}
    for key, p in sources.items():
        check("isolation", key+"-exact-installed-bytes", digest(repo/p), byte_prior[key])

    def observe(key, variant, stage):
        if not model:
            return
        name = Path(sources[key]).name
        entry = f.native(projects[key],name)/"SKILL.md"
        app = Session(projects[key],model,effort)
        try:
            app.start()
            selected = app.selection(name,True)
            check("runtime",stage+"-exact-native-selector", True, bool(selected and Path(selected).resolve()==entry.resolve()))
            ids = verified(key)
            selected_ref = entry.parent/"references/marker.txt"
            record = app.turn(name,selected,variant,stage,"identity-regression")
            record["logical_skill_id"] = rows[sources[key]]["skill_id"]
            record["artifact_id"] = rows[sources[key]]["artifact_id"]
            record.update(ids)
            # The exact rooted path/content check is independent of the model's answer.
            record["reference_expected"] = markers(name,variant)[1]
            record["reference_bytes_match"] = selected_ref.read_text() == record["reference_expected"]
            if key == "upper":
                record["reviewed_reference_skill_id"] = edge["skill_id"]
                record["reviewed_reference_artifact_id"] = edge["artifact_id"]
            if turn_receipts is not None:
                turn_receipts.append(record)
            check("runtime",stage+"-completed-without-reported-reroute","completed",record["status"])
            check("runtime",stage+"-fixed-config",{"model":model,"effort":effort},record["configured"])
            check("runtime",stage+"-no-reported-reroute",False,record["reported_reroute"])
            check("runtime",stage+"-actual-reference-and-behavior",True,record["ref_verified"] and record["answer_matches"] and record["reference_bytes_match"])
            check("runtime",stage+"-installation-stays-fixed",prior[key]["installation_id"],verified(key)["installation_id"])
            check("runtime",stage+"-version-stays-fixed-during-turn",ids["version_id"],verified(key)["version_id"])
        finally:
            app.close()
    # Explicit native selection of independent same-name objects and an upper entry.
    observe("direct","DEFAULT","direct-default")
    observe("other","ROUTED","independent-same-name")
    observe("upper","DEFAULT","upper-reference")
    # Edit only fixture-owned canonical content, then observe pinned source revision.
    revision(repo/"canonical","ROUTED")
    shutil.rmtree(repo/"canonical"/PARENT)
    new = commit()
    new_rows = {r["path"]:r for r in index(new,True)["entries"]}
    check("version","logical-id-stable",a,new_rows[CANON]["skill_id"])
    check("version","artifact-id-stable",rows[CANON]["artifact_id"],new_rows[CANON]["artifact_id"])
    check("version","artifact-revision-changes",True,rows[CANON]["artifact_revision"]!=new_rows[CANON]["artifact_revision"])
    check("version","other-pinned-artifact-unchanged",rows[FOREIGN],new_rows[FOREIGN])
    check("version","old-pin-still-exact",rows[CANON],{r["path"]:r for r in index(old,True)["entries"]}[CANON])
    shutil.rmtree(root/"direct-source"/LEAF)
    shutil.copytree(repo/CANON,root/"direct-source"/LEAF)
    p,path=f.deploy("direct")
    binding=f.bind("direct",p,path)["bindings"][0]
    switched=verified("direct")
    check("version","binding-portable-id",a,binding["portable_skill_id"])
    check("version","installation-id-stays-fixed",prior["direct"]["installation_id"],switched["installation_id"])
    check("version","new-runtime-version",True,prior["direct"]["version_id"]!=switched["version_id"])
    check("version","new-bytes",digest(repo/CANON),digest(f.native(projects["direct"],LEAF)))
    observe("direct","ROUTED","direct-routed")
    f.switch("direct","off")
    check("version","rollback-exact-version",prior["direct"],verified("direct"))
    check("version","rollback-exact-bytes",byte_prior["direct"],digest(f.native(projects["direct"],LEAF)))
    observe("direct","DEFAULT","direct-restored")
    f.switch("direct","on")
    check("version","restore-exact-routed-version",switched,verified("direct"))
    for key in ("pack","other","upper"):
        check("isolation",key+"-unchanged-version",prior[key],verified(key))
        check("isolation",key+"-unchanged-bytes",byte_prior[key],digest(f.native(projects[key],Path(sources[key]).name)))
    # Ambiguous native source selection fails before a replica is installed.
    amb=f.workspace("ambiguous",["direct","other"])
    plan=f.call("plan","ambiguous","--plan-out",root/"ambiguous.json",expected=3)
    check("identity","same-name-plan-fails-closed","blocked",plan["status"])
    check("identity","ambiguity-no-write",False,f.native(amb,LEAF).exists())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli",type=Path,required=True)
    p.add_argument("--wheel",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--model")
    p.add_argument("--effort",default="low")
    a=p.parse_args()
    receipt={"group":"source-identity-regression","wheel_sha256":verify_wheel(a.cli.resolve(),a.wheel.resolve()),
             "requested_model":a.model,"requested_effort":a.effort if a.model else None,
             "scope":"synthetic source topology; explicit native paths; cooperating App Server only",
             "status":"running","checks":[],"turns":[]}
    def save():
        a.out.write_text(json.dumps(receipt,indent=2)+"\n")
    def check(group,step,expected,observed):
        ok=type(expected) is type(observed) and expected==observed
        receipt["checks"].append(dict(group=group,step=step,expected=expected,observed=observed,status="passed" if ok else "failed"))
        save()
        if not ok: raise AssertionError(step)
    try:
        with tempfile.TemporaryDirectory(prefix="skilltrace-identity-regression-") as d:
            root=Path(d)
            (root/"identity").mkdir()
            run(root/"identity",a.cli.resolve(),check,a.model,a.effort,receipt["turns"])
            if a.model:
                (root/"guard").mkdir()
                guard = guard_exercise(root/"guard",a.cli.resolve(),a.model,a.effort,lambda _:None)
                for row in guard["checks"]:
                    check("runtime-concurrency",row["step"],row["expected"],row["observed"])
                receipt["guard_turns"]=[guard["off_turn"],guard["on_turn"]]
            else:
                receipt["runtime_status"]="unverified-no-model-requested"
            receipt["status"]="passed" if a.model else "passed-offline"
    except Exception as e:
        receipt["status"]="failed"
        receipt["failure_class"]=type(e).__name__
        raise
    finally:
        save()
    print(receipt["status"],len(receipt["checks"]),"checks",flush=True)


if __name__=="__main__":
    main()

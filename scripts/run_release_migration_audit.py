#!/usr/bin/env python3
"""Replay installed historical wheels, upgrade the SAME venv and state, and report.
Only synthetic, isolated environments. No real user data, network model calls or
native host configuration. Old release hashes are pinned in the baseline ledger.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import venv
import zipfile
from datetime import datetime, timezone
from run_artifact_tests import resolve_wheel, wheel_version
from release_log_gate import scan
from release_upgrade_contract import GATE, require as require_upgrade_evidence

sys.path.insert(0, str(Path(__file__).resolve().parent / "test_groups"))
from runtime_routing_extended import Fixture, NAMES, markers, revision
import release_upgrade_sentinels

HISTORY_HELPER = Path(__file__).resolve().parent/"test_groups/historical_migration.py"

LEDGER = Path(__file__).resolve().parent.parent / "docs/release-migration-baselines.json"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def inventory(root):
    result = {}
    for p in sorted(root.rglob("*")):
        key = str(p.relative_to(root))
        if p.is_symlink():
            result[key] = ["link", os.readlink(p)]
        elif p.is_file():
            result[key] = ["file", sha(p), p.stat().st_mode & 0o777]
    return result

def call(args, root, env):
    child_env=dict(env,PYTHONWARNINGS="default::ResourceWarning,default::RuntimeWarning,default::DeprecationWarning,default::FutureWarning")
    result=subprocess.run([str(x) for x in args], cwd=root, env=child_env,
                          check=False, capture_output=True, timeout=180)
    findings=scan(result.stderr)+scan(result.stdout)
    blocking=[f for f in findings if not f.get("advisory")]
    if blocking:
        raise RuntimeError("Historical command emitted blocking log categories: "+str(sorted({f["rule"] for f in blocking})))
    if findings:
        print("Historical command observed narrow pip vendor advisory; count="+str(len(findings)),flush=True)
    result.check_returncode()
    return result.stdout.decode("utf-8")

def install_exact(wheel, wheelhouse, python, cli, root, env, check):
    opts=["--no-index","--find-links",str(wheelhouse)] if wheelhouse else []
    call([python,"-m","pip","install","--force-reinstall",*opts,wheel],root,env)
    check("installed "+wheel_version(wheel),call([cli,"--version"],root,env).strip().endswith(wheel_version(wheel)))
    call([python,"-m","pip","check"],root,env)
    installed=Path(call([python,"-c","import skills_auditor; print(skills_auditor.__file__)"],root,env).strip()).parent.parent
    with zipfile.ZipFile(wheel) as archive:
        entries=[n for n in archive.namelist() if n.startswith("skills_auditor/") and not n.endswith("/")]
        check("exact installed wheel bytes "+wheel_version(wheel),bool(entries) and all((installed/n).read_bytes()==archive.read(n) for n in entries))

def run_sentinels(old, candidate, wheelhouse, row, save):
    def check(name, actual, expected=True):
        ok = actual == expected
        row["checks"].append({"name":name,"status":"PASS" if ok else "FAIL"})
        save()
        if not ok:
            raise AssertionError(name)
    release_upgrade_sentinels.run(old, candidate, wheelhouse, check, call, install_exact)

def run(old, candidate, version, wheelhouse, row, save, intermediates=()):
    checks = row["checks"]
    def check(name, actual, expected=True):
        ok = actual == expected
        checks.append({"name":name,"status":"PASS" if ok else "FAIL"})
        save()
        if not ok:
            raise AssertionError(name)
    with tempfile.TemporaryDirectory(prefix="skilltrace-upgrade-") as d:
        root=Path(d).resolve()
        state=root/"state"; state.mkdir()
        home=root/"isolated-home";home.mkdir()
        env={k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TMPDIR","SYSTEMROOT"}}
        env.update(HOME=str(home),XDG_CONFIG_HOME=str(home/"config"),XDG_STATE_HOME=str(home/"state"),
                   XDG_DATA_HOME=str(home/"data"),CODEX_HOME=str(home/"codex"),
                   SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(state/"capture-settings.json"),
                   SKILLS_AUDITOR_LOG_DIR=str(state/"capture"),
                   PIP_DISABLE_PIP_VERSION_CHECK="1",PYTHONDONTWRITEBYTECODE="1")
        venv.EnvBuilder(with_pip=True).create(root/"venv")
        python=root/"venv/bin/python";cli=root/"venv/bin/skills-audit"
        def install(wheel):
            install_exact(wheel, wheelhouse, python, cli, root, env, check)
        install(old)
        # Fixture's constructor creates a controller and a distinct native home;
        # use a sanitized environment even for the first CLI invocation.
        saved=os.environ.copy()
        try:
            os.environ.clear();os.environ.update(env)
            f=Fixture(state,cli)
        finally:
            os.environ.clear();os.environ.update(saved)
        source=state/"source";source.mkdir();revision(source,"DEFAULT")
        f.source("fixture",source,NAMES)
        project=f.workspace("primary",["fixture"]);sibling=f.workspace("sibling",["fixture"])
        def versions(name):
            r=f.call("verify",name)
            check("verify "+name,r["valid"])
            return {x["installation_id"]:x["version_id"] for x in r["targets"][0]["results"]}
        def read(name, label):
            return all((f.native(name,n)/"references/marker.txt").read_text()==markers(n,label)[1] for n in NAMES)
        f.deploy("primary","sibling")
        baseline=versions("primary");sibling_ids=versions("sibling")
        revision(source,"ROUTED");update,fp=f.deploy("primary")
        update_file=state/"original-update.json";update_file.write_bytes(fp.read_bytes())
        active=versions("primary")
        check("old version history is distinct",baseline!=active)
        has_routing=tuple(map(int,version.split("."))) >= (0,14,1)
        named=tuple(map(int,version.split("."))) >= (0,14,3)
        history = None
        if named:
            f.call("routing","bind-profile","primary",update_file,"--approve-plan-id",update["plan_id"],"--model","fixture-model","--effort","low")
            revision(source,"OTHER_PROFILE")
            other, other_file=f.deploy("primary")
            other_ids=versions("primary")
            f.call("routing","bind-profile","primary",other_file,"--approve-plan-id",other["plan_id"],"--model","fixture-model","--effort","medium")
            pfile=state/"old-select.json"
            p=f.call("routing","profile-plan","primary","--model","fixture-model","--effort","low","--plan-out",pfile)
            check("old profile returns to first approved revision",f.call("apply",pfile,"--approve-plan-id",p["plan_id"])["status"],"completed")
            history=f.call("routing","status","primary")["profile_history"]
        elif has_routing:
            f.bind("primary",update,update_file)
        # Exercise a previously disabled legacy route as well as enabled routes.
        was_off=version=="0.14.1"
        if was_off:
            f.switch("primary","off")
            check("old disabled route selects original",versions("primary"),baseline)
        def historical(section, phase):
            result=json.loads(call([python,HISTORY_HELPER,section,phase,state],state,f.environment))
            blocked=result.pop("compatibility_legacy_catalog_blocked",False)
            deferred=result.pop("compatibility_legacy_catalog_deferred",False)
            for name,passed in result.items():check(section+" "+phase+" "+name,passed)
            return "BLOCKED" if blocked else "DEFERRED" if deferred else None
        historical("scope","seed")
        historical("handbook","seed")
        historical("flags","seed")
        if version=="0.13.0":
            f.workspace("catalog-history",["fixture"])
            historical("catalog","seed")
        # Existing unmanaged Skill and an unapproved edit to the managed source.
        custom=sibling/".agents/skills/user-owned";custom.mkdir()
        (custom/"SKILL.md").write_text("---\nname: user-owned\ndescription: personal fixture\n---\nKeep my edits.\n")
        revision(source,"USER_EDIT")
        capture_code=("from pathlib import Path; from skills_auditor.skill_trace import set_enabled; "
            "from skills_auditor.observability import SensorEvent,write_sensor_event; import os; "
            "set_enabled(False); write_sensor_event(SensorEvent(provider='codex',event_type='pre_tool_use',"
            "source='hook',session_id='historical-fixture',cwd=os.getcwd()),Path(os.environ['SKILLS_AUDITOR_LOG_DIR']))")
        call([python,"-c",capture_code],state,env)
        trace_code=("import json,os; from pathlib import Path; from skills_auditor.skill_trace import read_settings; "
            "from skills_auditor.observability import load_sensor_events; "
            "e,f=load_sensor_events(Path(os.environ['SKILLS_AUDITOR_LOG_DIR'])); "
            "print(json.dumps({'enabled':read_settings()['enabled'],'events':e,'findings':len(f)},sort_keys=True))")
        trace=call([python,"-c",trace_code],state,env)
        check("old trace contains one event",len(json.loads(trace)["events"]),1)
        pending=None
        if version=="0.14.2":
            reader=f.call("routing","turn-begin","primary","--platform","codex","--turn-id","historical-reader")
            pending_file=state/"old-pending-off.json"
            pending=f.call("routing","plan","primary","off","--plan-out",pending_file)
            check("old reader queues approved writer",f.call("apply",pending_file,"--approve-plan-id",pending["plan_id"])["status"],"pending")
        before_mode=f.call("routing","status","primary")["mode"] if has_routing else None
        before=inventory(state)
        old_source=inventory(source);old_custom=inventory(custom)
        # No source checkout import; same installed venv, exact same state.
        for intermediate in intermediates:
            install(intermediate)
            v=wheel_version(intermediate)
            check(v+" staged step preserves existing bytes/links",inventory(state),before)
            check(v+" staged step preserves active IDs",versions("primary"),active)
            check(v+" staged step preserves selected bytes",read(project,"ROUTED"))
            historical("scope","verify")
            historical("handbook","verify")
            historical("flags","intermediate")
            check(v+" staged step preserves historic trace",call([python,"-c",trace_code],state,env),trace)
            before=inventory(state)
        install(candidate)
        check("installation itself preserves all existing bytes/links",inventory(state),before)
        historical("scope","verify")
        historical("handbook","verify")
        historical("flags","verify")
        catalog_result=historical("catalog","verify") if version=="0.13.0" else None
        if catalog_result=="DEFERRED":
            row["compatibility_findings"]=[{"id":"legacy-catalog-plan","status":"DEFERRED","reason":"Hosted Catalog is paused by default; the installed candidate rejects new plans/apply/resume without transport, preserves historical credentials, pins and receipts, and retains offline runtime operations. Explicit opt-in still reproduces the legacy directory 404. Re-enable only after revalidating compatibility."}]
            save()
        elif catalog_result=="BLOCKED":
            row["compatibility_findings"]=[{"id":"legacy-catalog-plan","status":"BLOCKED","reason":"0.13 client can plan against immutable-release-only Worker; 0.14.3 resolves the same pinned bytes but planning requires /directory/<pin>. Legacy Worker returns 404; requires an explicit compatibility/migration path, not silent auto-subscription."}]
            save()
        check("historical trace and capture consent read unchanged",call([python,"-c",trace_code],state,env),trace)
        check("active installation and version identities survive",versions("primary"),baseline if was_off else active)
        check("original selected bytes survive",read(project,"DEFAULT" if was_off else "ROUTED"))
        if has_routing:
            check("existing route mode preserved",f.call("routing","status","primary")["mode"],before_mode)
            if named:
                check("existing named profile history unchanged",f.call("routing","status","primary")["profile_history"],history)
            if pending:
                guard=f.call("routing","status","primary")["guard"]
                check("historical reader lease retained",guard["active_readers"],1)
                check("historical writer remains pending",guard["pending_plan_id"] is not None)
                check("pending writer cannot swap until reader ends",f.call("recover",pending_file,"--mode","resume","--approve-plan-id",pending["plan_id"])["status"],"pending")
                check("old reader still sees old version bytes",read(project,"ROUTED"))
                f.call("routing","turn-end","primary","--lease-id",reader["lease_id"])
                check("old approved pending transaction resumes after upgrade",f.call("recover",pending_file,"--mode","resume","--approve-plan-id",pending["plan_id"])["status"],"completed")
                check("resumed pending transaction restores original IDs",versions("primary"),baseline)
                f.switch("primary","on")
            if was_off:
                # Explicit old switch; conversion itself must not activate a disabled route.
                f.switch("primary","on")
                check("explicit legacy reactivation restores approved IDs",versions("primary"),active)
            if not named:
                f.call("routing","bind-profile","primary",update_file,"--approve-plan-id",update["plan_id"],"--model","fixture-model","--effort","low")
            recorded=f.call("routing","status","primary")["profile_history"]
            f.call("routing","bind-profile","primary",update_file,"--approve-plan-id",update["plan_id"],"--model","fixture-model","--effort","low")
            check("repeat binding cannot duplicate or lose history",f.call("routing","status","primary")["profile_history"],recorded)
            # Conversion or existing named profile must retain original and exact revision.
            f.switch("primary","off")
            check("routing off restores original IDs",versions("primary"),baseline)
            check("routing off restores original bytes",read(project,"DEFAULT"))
            pfile=state/"named.json"
            p=f.call("routing","profile-plan","primary","--model","fixture-model","--effort","low","--plan-out",pfile)
            check("named profile switch completes",f.call("apply",pfile,"--approve-plan-id",p["plan_id"])["status"],"completed")
            check("named profile restores prior IDs",versions("primary"),active)
            check("named profile restores prior bytes",read(project,"ROUTED"))
            if named:
                pfile=state/"other-select.json"
                p=f.call("routing","profile-plan","primary","--model","fixture-model","--effort","medium","--plan-out",pfile)
                check("other historical profile still selectable",f.call("apply",pfile,"--approve-plan-id",p["plan_id"])["status"],"completed")
                check("other historical profile restores exact IDs",versions("primary"),other_ids)
                check("other historical profile restores exact bytes",read(project,"OTHER_PROFILE"))
        else:
            inverse=state/"inverse.json"
            p=f.call("rollback",update_file,"--plan-out",inverse)
            check("old approved transaction rollback completes",f.call("apply",inverse,"--approve-plan-id",p["plan_id"])["status"],"completed")
            check("rollback restores original IDs",versions("primary"),baseline)
            check("rollback restores original bytes",read(project,"DEFAULT"))
        check("sibling installation untouched",versions("sibling"),sibling_ids)
        check("sibling original bytes untouched",read(sibling,"DEFAULT"))
        check("unapproved user source edits preserved",inventory(source),old_source)
        check("unmanaged Skill preserved",inventory(custom),old_custom)
        check("historic trace remains readable after changes",call([python,"-c",trace_code],state,env),trace)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate",type=Path,required=True)
    p.add_argument("--baselines",type=Path,required=True)
    p.add_argument("--wheelhouse",type=Path)
    p.add_argument("--latest-tag",required=True,help="Latest stable release tag resolved from GitHub")
    p.add_argument("--require-release-ready",action="store_true",help="Block release on migration compatibility findings as well as test failures")
    p.add_argument("--candidate-commit",required=True,help="Exact Git commit of candidate build")
    p.add_argument("--out",type=Path,required=True,help="JSON path; adjacent Markdown report")
    args=p.parse_args()
    candidate=resolve_wheel(args.candidate)
    ledger=json.loads(LEDGER.read_text())
    report={"schema_version":1,"candidate_version":wheel_version(candidate),"candidate_sha256":sha(candidate),
            "candidate_commit":args.candidate_commit,"latest_stable_tag":args.latest_tag,
            "checked_at":datetime.now(timezone.utc).isoformat(),"scope":"synthetic installed CLI and stable/candidate process-boundary gates, no real host or model calls",
            "status":"BLOCKED","rows":[]}
    def save():
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,indent=2)+"\n")
        lines=["# Release migration audit","",f"Candidate: {report['candidate_version']} / SHA-256 `{report['candidate_sha256']}`",
               f"Commit: `{report['candidate_commit']}` · latest stable: {report['latest_stable_tag']}",
               f"Result: **{report['status']}** · {report['checked_at']}","",
               "| Historical baseline | Provenance | Transition | Wheel SHA-256 | Passed | Failed | Test result |",
               "|---|---|---|---|---:|---:|---|"]
        for row in report["rows"]:
            lines.append(f"| {row['version']} | {row.get('kind','release')} | {row['transition']} | `{row['sha256']}` | {sum(c['status']=='PASS' for c in row['checks'])} | {sum(c['status']=='FAIL' for c in row['checks'])} | {row['status']} |")
        lines+=["",f"Release migration readiness: **{report.get('release_readiness','BLOCKED')}**",""]
        for row in report["rows"]:
            for finding in row.get("compatibility_findings",[]):
                lines.append(f"- {row['version']} {finding['status']}: {finding['reason']}")
        lines+=["","Scope: actual old wheel → same venv/state → candidate; separate exact-wheel process gates (cooperating reader, interrupted lifecycle transaction). Inert fixtures; no native GUI, app-binary downgrade, or real user data verification.",""]
        for row in report["rows"]:
            lines += [f"## {row['version']}",""]+[f"- {c['status']}: {c['name']}" for c in row["checks"]]
            if "error" in row: lines.append("- BLOCKED: "+row["error"])
            lines.append("")
        args.out.with_suffix(".md").write_text("\n".join(lines)+"\n")
    save()
    if not ledger or args.latest_tag not in {"v"+b["version"] for b in ledger}:
        raise SystemExit("Latest published stable release missing from pinned ledger; update it before releasing")
    for baseline in ledger:
        version=baseline["version"];row={**baseline,"status":"BLOCKED","checks":[],"transition":"same-version replay" if version==report["candidate_version"] else "upgrade"};report["rows"].append(row);save()
        try:
            old=(args.baselines / f"skills_auditor-{version}-py3-none-any.whl").resolve()
            if sha(old)!=baseline["sha256"] or wheel_version(old)!=version:
                raise ValueError("historical baseline hash/version mismatch")
            run(old,candidate,version,args.wheelhouse,row,save)
            row["status"]="PASS"
        except Exception as exc:
            row["status"]="FAIL"
            row["error"]=type(exc).__name__+": "+str(exc)[:500]
        save()
    if all(r["status"]=="PASS" for r in report["rows"]):
        first=ledger[0]
        def key(v):return tuple(map(int,v.split(".")))
        chain=[b for b in ledger[1:] if key(b["version"])<key(report["candidate_version"])]
        row={**first,"status":"BLOCKED","checks":[],"transition":"sequential: "+ " → ".join([first["version"]]+[b["version"] for b in chain]+[report["candidate_version"]])}
        report["rows"].append(row);save()
        try:
            path=lambda b:(args.baselines/f"skills_auditor-{b['version']}-py3-none-any.whl").resolve()
            run(path(first),candidate,first["version"],args.wheelhouse,row,save,[path(b) for b in chain])
            row["status"]="PASS"
        except Exception as exc:
            row["status"]="FAIL";row["error"]=type(exc).__name__+": "+str(exc)[:500]
        save()
    # Always require the process-boundary sentinel using the exact latest stable.
    # Keep its own row so a missing/failed receipt cannot be obscured by old tests.
    stable=next(b for b in ledger if "v"+b["version"]==args.latest_tag)
    row={**stable,"gate":GATE,"status":"BLOCKED","checks":[],"transition":"stable/candidate process-boundary compatibility"}
    report["rows"].append(row);save()
    try:
        old=(args.baselines/f"skills_auditor-{stable['version']}-py3-none-any.whl").resolve()
        if sha(old)!=stable["sha256"] or wheel_version(old)!=stable["version"]:
            raise ValueError("stable baseline hash/version mismatch")
        run_sentinels(old,candidate,args.wheelhouse,row,save)
        row["status"]="PASS"
        require_upgrade_evidence(report,ledger)
    except Exception as exc:
        row["status"]="FAIL"
        row["error"]=type(exc).__name__+": "+str(exc)[:500]
    save()
    report["status"]="PASS" if all(r["status"]=="PASS" for r in report["rows"]) else "BLOCKED"
    report["release_readiness"]="PASS" if report["status"]=="PASS" and not any(f["status"]=="BLOCKED" for r in report["rows"] for f in r.get("compatibility_findings",[])) else "BLOCKED"
    save()
    return 0 if report["status"]=="PASS" and (not args.require_release_ready or report["release_readiness"]=="PASS") else 1

if __name__=="__main__":
    raise SystemExit(main())

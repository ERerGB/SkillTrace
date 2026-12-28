"""Installed CLI regression against isolated historical workspace state."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def wheel_identity(wheel):
    with zipfile.ZipFile(wheel) as archive:
        files=sorted(name for name in archive.namelist() if name.startswith("skills_auditor/") and
                     (name.endswith(".py") or "/schemas/" in name and name.endswith(".json")))
        digest=hashlib.sha256()
        for name in files:
            digest.update(name.removeprefix("skills_auditor/").encode()+b"\0")
            digest.update(hashlib.sha256(archive.read(name)).digest())
    return hashlib.sha256(Path(wheel).read_bytes()).hexdigest(), digest.hexdigest()


def run(old_cli, candidate_cli, reference_root, old_wheel, candidate_wheel):
    old_cli, candidate_cli, reference_root = (Path(p).resolve() for p in (old_cli, candidate_cli, reference_root))
    checks = []
    def check(label, passed):
        if not passed:
            raise RuntimeError("Focused upgrade gate failed: " + label)
        checks.append(label)
    with tempfile.TemporaryDirectory(prefix="skilltrace-focused-upgrade-") as temp:
        root = Path(temp).resolve()
        home = root / "home"
        home.mkdir()
        # Isolated registries, host roots and PATH; no real user configuration.
        env = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")}
        if os.environ.get("GITHUB_ACTIONS") == "true" and "GIT_TRACE2_EVENT" in os.environ:
            env["GIT_TRACE2_EVENT"] = os.environ["GIT_TRACE2_EVENT"]
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home/"config"), XDG_STATE_HOME=str(home/"state"),
                   CODEX_HOME=str(home/"codex"), PATH=os.pathsep.join([str(candidate_cli.parent), "/usr/bin", "/bin"]),
                   SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(home/"capture.json"),
                   SKILLS_AUDITOR_LOG_DIR=str(home/"logs"), PYTHONDONTWRITEBYTECODE="1")
        if "GIT_TRACE2_EVENT" in env:
            subprocess.run(["git", "-c", "skilltrace.probe=isolated", "version"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        def cli(executable, *args, exit_code=0):
            result = subprocess.run([str(executable), *map(str, args)], env=env, cwd=root, capture_output=True,
                                    text=True, timeout=60)
            if result.returncode not in (exit_code if isinstance(exit_code, tuple) else (exit_code,)):
                raise RuntimeError("Unexpected CLI exit: " + str(result.returncode) + ": " + result.stdout[:300])
            return json.loads(result.stdout)
        def ws(executable, *args, **options):
            return cli(executable, "workspace", "--registry-root", root/"registry", *args, **options)
        project, source, personal = root/"project", root/"source", root/"personal"
        project.mkdir()
        for base, values in ((source, {"alpha": "A1", "beta": "B1"}), (personal, {"beta": "PERSONAL-BETA"})):
            for name, content in values.items():
                folder = base/name
                folder.mkdir(parents=True)
                (folder/"SKILL.md").write_text("---\nname: "+name+"\ndescription: fixture\n---\n"+content+"\n")
        declaration = project/"declaration.json"
        declaration.write_text(json.dumps({"schema_version":"skills-auditor-workspace-declaration/v1",
                                           "baseline":["shared"],"platforms":["codex"]}))
        ws(old_cli, "environment","add","local","--provider","local","--generation","fixture","--state-dir",root/"node")
        ws(old_cli, "source","add","shared","--root",source,"--kind","local","--include","alpha","--entry","alpha=alpha",
           "--include","beta","--entry","beta=beta","--platform","codex")
        ws(old_cli, "register","project","--environment","local","--path",project,"--declaration",declaration)
        planfile = root/"initial.json"
        initial = ws(old_cli,"plan","project","--plan-out",planfile)
        check("old installed CLI activates both",ws(old_cli,"apply",planfile,"--approve-plan-id",initial["plan_id"])["status"]=="completed")
        def records(executable):
            rows = ws(executable, "status")["environments"]["local"]["installations"]
            return {r["name"]:r for r in rows}
        beta = records(old_cli)["beta"]
        # Simulate a legitimate existing personal update not reflected in old baseline declaration.
        state = root/"node/managed"
        pfile = root/"personal-update.json"
        p = cli(old_cli,"lifecycle","--project-root",state,"--format","json","plan","update","--installation-id",beta["installation_id"],
                "--source",personal,"--entrypoint","beta","--plan-out",pfile)
        cli(old_cli,"lifecycle","--project-root",state,"--format","json","apply",pfile,"--approve-plan-id",p["plan_id"])
        before = records(candidate_cli)
        def body(name):
            return (project/".agents/skills"/name/"SKILL.md").read_text()
        check("historical personal bytes reside in the active native path","PERSONAL-BETA" in body("beta"))
        (source/"alpha/SKILL.md").write_text("---\nname: alpha\ndescription: fixture\n---\nA2\n")
        full = ws(candidate_cli,"plan","project")
        check("ordinary stale declaration would roll back beta",full["summary"]["changes"]==2)
        reviewed = root/"focused.json"
        focus = ws(candidate_cli,"plan","project","--focus-skill","alpha","--plan-out",reviewed)
        check("reviewed focus exactly one changed and one explicitly preserved",focus["summary"]["changes"]==1 and focus["summary"]["preserved"]==1)
        check("unrelated declaration divergence visible",any(a.get("name")=="beta" and a.get("declaration_alignment")=="differs"
              for a in focus["targets"][0]["plan"]["actions"]))
        check("candidate applies exact reviewed ID",ws(candidate_cli,"apply",reviewed,"--approve-plan-id",focus["plan_id"])["status"]=="completed")
        after = records(candidate_cli)
        check("unrelated installed identity, version, grant and state unchanged",after["beta"]==before["beta"])
        check("selected installed identity preserved",after["alpha"]["installation_id"]==before["alpha"]["installation_id"])
        check("native target actually reads new and retained bytes","A2" in body("alpha") and "PERSONAL-BETA" in body("beta"))
        check("effective installation state verifies",ws(candidate_cli,"verify","project")["valid"])
        check("replay has no unrelated effects",ws(candidate_cli,"apply",reviewed,"--approve-plan-id",focus["plan_id"])["status"]=="completed" and records(candidate_cli)==after)
        inverse_path=root/"inverse.json"
        inverse=ws(candidate_cli,"rollback",reviewed,"--plan-out",inverse_path)
        check("scoped inverse retains outside-scope installation",inverse["summary"]["preserved"]==1 and
              ws(candidate_cli,"apply",inverse_path,"--approve-plan-id",inverse["plan_id"])["status"]=="completed")
        check("inverse restores selected version without rolling back personal beta","A1" in body("alpha") and records(candidate_cli)["beta"]==before["beta"])
        shadow=home/".agents/skills/beta"
        shadow.parent.mkdir(parents=True)
        shadow.symlink_to((project/".agents/skills/beta").resolve())
        denied=ws(candidate_cli,"plan","project","--focus-skill","alpha",exit_code=3)
        check("same-name global alias blocks before another install",denied["status"]=="blocked" and shadow.is_symlink() and "A1" in body("alpha"))
        inventory=cli(candidate_cli,"upgrade","inspect","--release-root",reference_root,
                      "--entrypoint",candidate_cli,"--skill-entry",reference_root,
                      "--plugin-root",reference_root/"plugins/skill-trace","--registry-root",root/"registry","--workspace-runtime","local")
        check("candidate source, CLI and actual registered worker bytes align",inventory["status"]=="aligned" and len(inventory["rows"])>=4)
        # Duplicate route uses the actual old wheel, not a mocked version string.
        # Same-version replay is allowed only when bytes really are the same.
        stale=cli(candidate_cli,"upgrade","inspect","--release-root",reference_root,"--entrypoint",old_cli,
                  exit_code=(0,3))
        row=next(row for row in stale["rows"] if row["path"]==str(old_cli))
        check("older package digest distinguishes stale versus same-byte replay",bool(row["package_sha256"]) and
              row["status"]==("aligned" if row["package_sha256"]==inventory["expected"]["package_sha256"] else "mismatch"))
        legacy=root/"legacy-package/skills_auditor"
        legacy.mkdir(parents=True)
        (legacy/"_version.py").write_text('__version__ = "0.0.0"')
        legacy_wrapper=root/"legacy-wrapper"
        legacy_wrapper.write_text('#!/bin/sh\nexec env PYTHONPATH="'+str(legacy.parent)+'" python3 -B -m skills_auditor "$@"\n')
        mismatched=cli(candidate_cli,"upgrade","inspect","--release-root",reference_root,"--entrypoint",legacy_wrapper,exit_code=3)
        check("synthetic stale legacy route blocks without execution",any(
            r["path"]==str(legacy_wrapper) and r["status"]=="mismatch" for r in mismatched["rows"]))
        old_wheel_digest, old_package_digest=wheel_identity(old_wheel)
        wheel_digest, candidate_package_digest=wheel_identity(candidate_wheel)
        check("candidate wheel payload equals observed running package",candidate_package_digest==inventory["expected"]["package_sha256"])
        check("old wheel payload equals observed historical CLI",old_package_digest==row["package_sha256"])
        check("old versus candidate identity determines entrypoint alignment",row["status"]==
              ("aligned" if old_package_digest==candidate_package_digest else "mismatch"))
        check("no capture settings created or hook trust granted",not (home/"capture.json").exists() and not (home/"codex/config.toml").exists())
    return {"schema_version":"skilltrace-focused-upgrade-gate/v1","status":"passed","checks":checks,"count":len(checks),
            "candidate_wheel_sha256":wheel_digest, "candidate_package_sha256":candidate_package_digest,
            "old_wheel_sha256":old_wheel_digest, "old_package_sha256":old_package_digest,
            "candidate_version":inventory["expected"]["package"],
            "replay_identity":"same_package" if old_package_digest==candidate_package_digest else "different_package",
            "native_agent_read":"unverified","candidate_cli_sha256":hashlib.sha256(candidate_cli.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--old-cli",required=True,type=Path)
    p.add_argument("--candidate-cli",required=True,type=Path)
    p.add_argument("--release-root",required=True,type=Path)
    p.add_argument("--old-wheel",required=True,type=Path)
    p.add_argument("--candidate-wheel",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    result=run(a.old_cli,a.candidate_cli,a.release_root,a.old_wheel,a.candidate_wheel)
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print("Focused Upgrade Gate: "+str(result["count"])+" passed")


if __name__=="__main__":
    main()

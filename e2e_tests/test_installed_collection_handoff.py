"""Installed-wheel release gate for opt-in Collection handoff and native copy verification."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

CLI = os.environ["SKILLS_AUDITOR_CLI"]


class InstalledCollectionHandoff(unittest.TestCase):
    def test_install_verify_inverse_and_native_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / "home"; home.mkdir()
            repo = root / "repo"; repo.mkdir()
            project = root / "project"; project.mkdir()
            env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / "codex"))
            env.pop("SKILLTRACE_COLLECTION", None)
            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args],
                                               stderr=subprocess.DEVNULL).decode().strip()
            def invoke(*args, expected=0, flag="1"):
                e = dict(env)
                if flag is not None:
                    e["SKILLTRACE_COLLECTION"] = flag
                process = subprocess.run([CLI, *map(str, args)], cwd=root, env=e,
                                         capture_output=True, text=True, timeout=30)
                self.assertEqual(process.returncode, expected, process.stderr)
                return json.loads(process.stdout) if process.stdout else {}
            git("init", "-q")
            git("config", "user.name", "Fixture")
            git("config", "user.email", "fixture@example.invalid")
            names = ("alpha", "beta")
            for name in names:
                folder = repo / "skills" / name
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: fixture\n---\nBody.\n")
                (folder / "file.txt").write_text(name)
            manifest_path, review_path = root / "manifest.json", root / "review.json"
            def reviewed():
                git("add","-A");git("commit","-qm","fixture")
                pin = git("rev-parse","HEAD")
                manifest_path.write_text(json.dumps({"schema_version":"skilltrace-collection-graph-input/v1",
                    "sources":[{"repository":"https://github.com/example/repo","local_repo":str(repo),
                                "commit":pin,"entry":f"skills/{name}/SKILL.md"} for name in names]}))
                observation = invoke("collection","graph","--manifest",manifest_path)
                ids = {r["pin"]["entry"].split("/")[1]: k for k,r in observation["nodes"].items()}
                review_path.write_text(json.dumps({"observation_sha256":observation["observation_sha256"],
                    "roots":[ids["alpha"]], "complete":list(ids.values()),
                    "relations":[{"source":ids["alpha"],"target":ids["beta"],"role":"required","active":True,
                        "evidence_path":"SKILL.md","evidence_sha256":observation["nodes"][ids["alpha"]]["detection"]["documents"]["SKILL.md"]}],
                    "scopes":{k:{"detection_sha256": r["detection"]["detection_sha256"],"decisions":{}}
                              for k,r in observation["nodes"].items()}}))
            reviewed()
            args = ("--manifest",manifest_path,"--review",review_path,"--platform","codex")
            for flag in (None,"0","invalid"):
                invoke("collection","handoff",*args,expected=3,flag=flag)
                invoke("collection","native-handoff",*args,expected=3,flag=flag)
            receipt = invoke("collection","handoff",*args)
            release = invoke("collection","handoff",*args,"--emit","release")
            decl = invoke("collection","handoff",*args,"--emit","declaration")
            self.assertEqual(receipt["release_id"], release["release_id"])
            self.assertNotIn("data", json.dumps(receipt))
            self.assertNotIn(str(repo), json.dumps(release))
            release_path = root/"release.json"; release_path.write_text(json.dumps(release))
            declaration = project/"declaration.json"; declaration.write_text(json.dumps(decl))
            def workspace(*args, **kw):
                return invoke("workspace","--registry-root",root/"controller",*args,**kw)
            workspace("environment","add","local","--provider","local","--generation","one","--state-dir",root/"node")
            workspace("register","project","--environment","local","--path",project,"--declaration",declaration)
            plan_path = root/"plan.json"
            plan = workspace("plan","project","--release",release_path,"--plan-out",plan_path)
            self.assertEqual(plan["status"],"planned")
            workspace("apply",plan_path,"--approve-plan-id","wrong",expected=3)
            self.assertFalse((project/".agents/skills/alpha").exists())
            workspace("apply",plan_path,"--approve-plan-id",plan["plan_id"])
            self.assertTrue(workspace("verify","project")["valid"])
            for name in names:
                self.assertEqual((project/".agents/skills"/name/"file.txt").read_text(),name)
            reverse_path = root/"reverse.json"
            reverse = workspace("rollback",plan_path,"--plan-out",reverse_path,flag="0")
            workspace("apply",reverse_path,"--approve-plan-id",reverse["plan_id"],flag="0")
            self.assertFalse((project/".agents/skills/alpha").exists())
            # Marketplace source remains native-owned; no standalone conversion.
            (repo/".claude-plugin").mkdir()
            (repo/".claude-plugin/marketplace.json").write_text("{}")
            reviewed()
            invoke("collection","handoff",*args,expected=2)
            native = invoke("collection","native-handoff",*args)
            self.assertEqual(native["status"],"native_selection_prepared")
            native_root=root/"native"; target=native_root/".agents/skills";target.mkdir(parents=True)
            for name in names:
                shutil.copytree(repo/"skills"/name,target/name)
            self.assertEqual(invoke("collection","native-handoff",*args,"--project",native_root)["status"],"native_copy_verified")
            (target/"beta/file.txt").write_text("wrong")
            result=invoke("collection","native-handoff",*args,"--project",native_root,expected=3)
            self.assertEqual(result["status"],"native_copy_mismatch")
            self.assertEqual((target/"beta/file.txt").read_text(),"wrong")

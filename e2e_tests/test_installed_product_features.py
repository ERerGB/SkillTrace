"""Read and enforce feature policy through the real installed console script."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI=os.environ["SKILLS_AUDITOR_CLI"]

class InstalledProductFeatures(unittest.TestCase):
    def test_legacy_and_plugin_policy_preserve_existing_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cfg=root/"consent.json";logs=root/"logs";traces=root/"traces";skills=root/"skills"
            pack=skills/"pack";dup=pack/"copy/SKILL.md";dup.parent.mkdir(parents=True);original=pack/"SKILL.md"
            text="---\nname: pack\n---\n";original.write_text(text);dup.write_text(text)
            env=dict(os.environ,HOME=str(root),CODEX_HOME=str(root/"codex"),SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(cfg))
            env.pop("SKILLS_AUDITOR_SKILL_TRACE",None)
            def call(*args,flags=None,expected=0):
                p=subprocess.run([CLI,*map(str,args)],cwd=root,env={**env,**(flags or {})},capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return p
            call("skill-trace","enable","--format","json")
            saved=cfg.read_bytes()
            flags={"SKILLTRACE_PLUGIN":"0","SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES":"0"}
            value=json.loads(call("skill-trace","status","--format","json",flags=flags).stdout)
            self.assertTrue(value["user_capture_enabled"])
            self.assertFalse(value["enabled"])
            self.assertFalse(value["product_feature_enabled"])
            self.assertEqual(cfg.read_bytes(),saved)
            features=json.loads(call("feature-flags","status",flags=flags).stdout)["features"]
            keyed = {f['key']: f for f in features}
            self.assertTrue({'hosted-catalog','handbook-pilot','legacy-route-dedup-writes','skill-trace-plugin','feedback-submit','focused-upgrade-admission','model-profile-admission'} <= set(keyed))
            self.assertEqual(keyed['cross-environment-inventory']['reason'],'default')
            call("route","--skills-dir",skills,"--platform","codex","--strategy","delete","--trace-dir",traces,flags=flags)
            self.assertFalse(traces.exists())
            for command in (("dedup","--skills-dir",skills,"--apply"),("route","--skills-dir",skills,"--platform","codex","--strategy","delete","--trace-dir",traces,"--apply")):
                result=call(*command,flags=flags,expected=3)
                self.assertIn("feature_disabled",result.stderr)
            self.assertEqual(dup.read_text(),text);self.assertFalse(dup.is_symlink());self.assertEqual(original.read_text(),text);self.assertFalse(traces.exists())
            value=json.loads(call("skill-trace","status","--format","json",flags={"SKILLTRACE_PLUGIN":"1"}).stdout)
            self.assertTrue(value["enabled"]);self.assertEqual(cfg.read_bytes(),saved)
            call("dedup","--skills-dir",skills,"--apply",flags={"SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES":"1"})
            self.assertTrue(dup.is_symlink())

    def test_candidate_flags_fail_closed_and_focus_admission_is_real(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            env={**os.environ,"HOME":str(root),
                 "SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY":"1",
                 "SKILLTRACE_MODEL_REGRESSION_EVALUATION":"1",
                 "SKILLTRACE_FOCUSED_UPGRADE_ADMISSION":"0"}
            def invoke(*args):
                return subprocess.run([CLI,*args],cwd=root,env=env,capture_output=True,text=True,timeout=30)
            flags=invoke("feature-flags","status")
            self.assertEqual(flags.returncode,0,flags.stderr)
            keyed={f["key"]:f for f in json.loads(flags.stdout)["features"]}
            self.assertTrue(keyed["cross-environment-inventory"]["enabled"])
            for key in ("offline-selection","model-regression-evaluation"):
                self.assertEqual(keyed[key]["reason"],"not_implemented")
                self.assertFalse(keyed[key]["enabled"])
            failure=invoke("workspace","--registry-root",str(root/"state"),"plan","demo",
                           "--focus-skill","foo","--plan-out",str(root/"plan.json"))
            self.assertEqual(failure.returncode,3,failure.stdout+failure.stderr)
            self.assertEqual(json.loads(failure.stdout)["code"],"feature_disabled")
            self.assertFalse((root/"plan.json").exists())
            self.assertFalse((root/"state/releases").exists())

    def test_collection_pinned_detect_and_reviewed_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);repo=root/"repo";repo.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
            git("init","-q");git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
            (repo/"SKILL.md").write_text("---\nname: fixture\n---\n[read](references/guide.md)\n")
            (repo/"references").mkdir();(repo/"references/guide.md").write_text("fixture guide")
            git("add","-A");git("commit","-qm","fixture")
            pin=git("rev-parse","HEAD");home=root/"home";home.mkdir()
            env={**os.environ,"HOME":str(home)}
            args=["--repo",str(repo),"--commit",pin,"--entry","SKILL.md"]
            def call(action,flag=None,extra=(),expected=0):
                e=dict(env);e.pop("SKILLTRACE_COLLECTION",None)
                if flag is not None:e["SKILLTRACE_COLLECTION"]=flag
                p=subprocess.run([CLI,"collection",action,*args,*extra],cwd=root,env=e,capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return p
            self.assertIn("feature_disabled",call("detect",expected=3).stderr)
            self.assertIn("feature_disabled",call("detect","garbage",expected=3).stderr)
            d=json.loads(call("detect","1").stdout)
            self.assertEqual(d["status"],"review_required")
            self.assertEqual(len(d["proposals"]),1)
            review=root/"review.json"
            review.write_text(json.dumps({"detection_sha256":d["detection_sha256"],"decisions":{d["proposals"][0]["id"]:{"role":"required"}}}))
            r=json.loads(call("scope","1",("--review",str(review))).stdout)
            self.assertEqual(r["status"],"selected_scope_available")
            self.assertFalse(r["graph_sealed"])
            self.assertEqual(r["selected_paths"],["SKILL.md","references/guide.md"])
            self.assertEqual(git("status","--porcelain"),"")
            self.assertEqual(list(home.iterdir()),[])

    def test_collection_reviewed_graph_order_no_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); repo=root/"repo"; repo.mkdir(); home=root/"home"; home.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,text=True).strip()
            git("init","-q"); git("config","user.name","Fixture"); git("config","user.email","fixture@example.invalid")
            for name in ("first","second"):
                p=repo/name; p.mkdir(); (p/"SKILL.md").write_text("---\nname: "+name+"\n---\nReviewed relation.\n")
            git("add","-A"); git("commit","-qm","fixture")
            pin=git("rev-parse","HEAD")
            manifest=root/"manifest.json"; review=root/"review.json"
            manifest.write_text(json.dumps({"schema_version":"skilltrace-collection-graph-input/v1","sources":[
                {"repository":"https://github.com/example/project","local_repo":str(repo),"commit":pin,
                 "entry":name+"/SKILL.md"} for name in ("first","second")]}))
            def call(flag,*extra,expected=0):
                env={**os.environ,"HOME":str(home),"SKILLTRACE_COLLECTION":flag}
                p=subprocess.run([CLI,"collection","graph","--manifest",str(manifest),*extra],cwd=root,
                                 env=env,capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return json.loads(p.stdout) if expected==0 else None
            call("0",expected=3)
            r=call("1")
            by_name={n["pin"]["entry"]:k for k,n in r["nodes"].items()}
            a,b=by_name["first/SKILL.md"],by_name["second/SKILL.md"]
            scope={k:{"detection_sha256":n["detection"]["detection_sha256"],"decisions":{}}
                   for k,n in r["nodes"].items()}
            review.write_text(json.dumps({"observation_sha256":r["observation_sha256"],"roots":[a],
                "complete":[a,b],"scopes":scope,"relations":[{"source":a,"target":b,"role":"required",
                "active":True,"evidence_path":"SKILL.md","evidence_sha256":r["nodes"][a]["detection"]["documents"]["SKILL.md"]}]}))
            result=call("1","--review",str(review))
            self.assertEqual(result["verification_order"],[b,a])
            self.assertEqual(result["status"],"reviewed_source_graph_available")
            self.assertFalse(result["graph_sealed"])
            self.assertEqual(git("status","--porcelain"),"")
            self.assertEqual(list(home.iterdir()),[])

    def test_collection_rebuild_uses_only_fresh_reviewed_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();repo=root/"repo";repo.mkdir();home=root/"home";home.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,text=True).strip()
            git("init","-q");git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
            (repo/"SKILL.md").write_text("---\nname: fixture\n---\nNo required relation.\n")
            git("add","-A");git("commit","-qm","fixture")
            manifest=root/"manifest.json";review=root/"review.json"
            manifest.write_text(json.dumps({"schema_version":"skilltrace-collection-graph-input/v1","sources":[
                {"repository":"https://github.com/example/project","local_repo":str(repo),
                 "commit":git("rev-parse","HEAD"),"entry":"SKILL.md"}]}))
            def call(*args,flag="1",expected=0):
                p=subprocess.run([CLI,"collection",*args],cwd=root,
                    env={**os.environ,"HOME":str(home),"SKILLTRACE_COLLECTION":flag},capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return json.loads(p.stdout) if expected==0 else None
            d=call("graph","--manifest",str(manifest));k=next(iter(d["nodes"]))
            review.write_text(json.dumps({"observation_sha256":d["observation_sha256"],"roots":[k],
                "scopes":{k:{"detection_sha256":d["nodes"][k]["detection"]["detection_sha256"],"decisions":{}}},
                "complete":[k],"relations":[]}))
            base=("rebuild","--manifest",str(manifest),"--review",str(review),"--generation","fixture")
            call(*base,flag="0",expected=3)
            cold=call(*base)
            self.assertEqual(cold["transition"]["recomputed_receipts"],[k])
            warm=call(*base,"--previous-manifest",str(manifest),"--previous-review",str(review))
            self.assertEqual(warm["transition"]["reused_receipts"],[k])
            self.assertEqual(warm["transition"]["logical_receipts"],cold["transition"]["logical_receipts"])
            self.assertFalse(warm["transition"]["source_readback_skipped"])
            self.assertFalse(warm["graph_sealed"])
            call(*base,"--previous-manifest",str(manifest),expected=2)
            self.assertEqual(git("status","--porcelain"),"")
            self.assertEqual(list(home.iterdir()),[])

    def test_collection_base_dir_literal_is_a_review_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); repo=root/"repo";repo.mkdir(); home=root/"home";home.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,text=True).strip()
            git("init","-q");git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
            (repo/"SKILL.md").write_text("---\nname: fixture\n---\nRun `uv run {baseDir}/scripts/format.py --check`.\n")
            (repo/"scripts").mkdir();(repo/"scripts/format.py").write_text("raise RuntimeError('must not execute')\n")
            git("add","-A");git("commit","-qm","fixture");pin=git("rev-parse","HEAD")
            args=("--repo",str(repo),"--commit",pin,"--entry","SKILL.md")
            def call(action,*extra,expected=0,flag="1"):
                p=subprocess.run([CLI,"collection",action,*args,*extra],cwd=root,
                    env={**os.environ,"HOME":str(home),"SKILLTRACE_COLLECTION":flag},capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return json.loads(p.stdout) if expected==0 else None
            call("detect",flag="0",expected=3)
            result=call("detect");p=result["proposals"][0]
            self.assertEqual(p["relation"],"base-dir-path")
            self.assertEqual(p["targets"],["scripts/format.py"])
            review=root/"review.json"
            review.write_text(json.dumps({"detection_sha256":result["detection_sha256"],"decisions":{}}))
            self.assertEqual(call("scope","--review",str(review))["status"],"review_required")
            review.write_text(json.dumps({"detection_sha256":result["detection_sha256"],"decisions":{p["id"]:{"role":"required"}}}))
            self.assertEqual(call("scope","--review",str(review))["selected_paths"],["SKILL.md","scripts/format.py"])
            self.assertEqual(git("status","--porcelain"),"")
            self.assertEqual(list(home.iterdir()),[])

    def test_collection_explicit_local_relation_via_installed_cli(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); repo=root/"repo";repo.mkdir(); home=root/"home";home.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,text=True).strip()
            git("init","-q");git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
            (repo/"SKILL.md").write_text("---\nname: fixture\n---\nFenced workflow.\n")
            (repo/"scripts").mkdir();(repo/"scripts/render.py").write_text("raise RuntimeError('must not execute')\n")
            (repo/"template.html").write_text("template")
            git("add","-A");git("commit","-qm","fixture")
            args=("--repo",str(repo),"--commit",git("rev-parse","HEAD"),"--entry","SKILL.md")
            def call(action,*extra,expected=0):
                p=subprocess.run([CLI,"collection",action,*args,*extra],cwd=root,
                    env={**os.environ,"HOME":str(home),"SKILLTRACE_COLLECTION":"1"},capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return json.loads(p.stdout) if expected==0 else None
            result=call("detect");self.assertEqual(result["proposals"],[])
            edges=[{"source":a,"source_sha256":hashlib.sha256((repo/a).read_bytes()).hexdigest(),
                    "target":b,"decision":{"role":"required"}}
                   for a,b in (("SKILL.md","scripts/render.py"),("scripts/render.py","template.html"))]
            review=root/"review.json"
            data={"detection_sha256":result["detection_sha256"],"decisions":{},"reviewed_relations":edges}
            review.write_text(json.dumps(data))
            scope=call("scope","--review",str(review))
            self.assertEqual(scope["selected_paths"],["SKILL.md","scripts/render.py","template.html"])
            self.assertFalse(scope["graph_sealed"])
            data["reviewed_relations"][1]["source_sha256"]="0"*64
            review.write_text(json.dumps(data))
            call("scope","--review",str(review),expected=2)
            self.assertEqual(git("status","--porcelain"),"")
            self.assertEqual(list(home.iterdir()),[])

    def test_plugin_off_does_not_disable_project_scope_enforcement(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"one").mkdir();(root/"two").mkdir();(root/"one"/"DESIGN.md").write_text("owned")
            env=dict(os.environ,HOME=str(root),SKILLTRACE_PLUGIN="0",SKILLS_AUDITOR_SKILL_TRACE="1")
            def invoke(action,*extra,text=None):
                return subprocess.run([CLI,"skill-trace","scope",action,"--project-root",str(root/"one"),"--state-dir",str(root/"state"),"--environment","fixture","--generation","one","--workspace","one","--skill","fixture",*extra],cwd=root,env=env,input=text,capture_output=True,text=True,timeout=30)
            initialized=invoke("init","--project-id","one","--context","DESIGN.md")
            self.assertEqual(initialized.returncode,0,initialized.stderr+initialized.stdout)
            self.assertEqual(invoke("write-private","--name","x",text="private").returncode,0)
            self.assertEqual(invoke("read-private","--name","x").stdout,"private")
            self.assertNotEqual(invoke("read-private","--name","x","--target",str(root/"two")).returncode,0)

    def test_inventory_guard_and_selected_counts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); project=root/"project";project.mkdir()
            home=root/"home";home.mkdir()
            registry=root/"registry";node=root/"node"
            scope=root/"scope.json"
            scope.write_text(json.dumps({"projects":{"demo":{}}}))
            decl=project/"declaration.json"
            decl.write_text(json.dumps({"schema_version":"skills-auditor-workspace-declaration/v1",
                                       "baseline":["fixture"],"platforms":["codex"]}))
            env={**os.environ,"HOME":str(home),"CODEX_HOME":str(home/".codex")}
            def call(*args, enabled="0", expected=0):
                p=subprocess.run([CLI,"workspace","--registry-root",str(registry),*map(str,args)],cwd=root,
                                 env={**env,"SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY":enabled},
                                 capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
                return json.loads(p.stdout)
            denied=call("inventory",root/"missing.json",expected=3)
            self.assertEqual(denied["code"],"feature_disabled")
            self.assertFalse(registry.exists())
            call("environment","add","local","--provider","local","--generation","one","--state-dir",node)
            call("register","demo","--environment","local","--path",project,"--declaration",decl)
            entry=project/".agents/skills/example/SKILL.md";entry.parent.mkdir()
            entry.write_text("---\nname: example\ndescription: synthetic\n---\n")
            before={p:p.read_bytes() for p in root.rglob("*") if p.is_file()}
            observed=call("inventory",scope,"--counts",enabled="1")
            self.assertEqual(observed["status"],"observed",observed)
            self.assertEqual(observed["summary"]["unconfirmed_entries"],1)
            self.assertNotIn(str(root),json.dumps(observed))
            self.assertEqual({p:p.read_bytes() for p in root.rglob("*") if p.is_file()},before)

    def test_plugin_readiness_opt_in_never_enables_capture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            env={**os.environ,"HOME":str(root),"CODEX_HOME":str(root/"codex"),
                 "SKILLTRACE_PLUGIN":"1"}
            for key in ("SKILLS_AUDITOR_SKILL_TRACE","SKILLS_AUDITOR_SKILL_TRACE_CONFIG","CODEX_THREAD_ID","CODEX_SESSION_ID"):
                env.pop(key,None)
            args=[CLI,"plugin","status","--host","codex","--local-only","--format","json"]
            off=subprocess.run(args,cwd=root,env={**env,"SKILLTRACE_NATIVE_PLUGIN_ONBOARDING":"0"},
                               capture_output=True,text=True,timeout=30)
            self.assertEqual(off.returncode,3,off.stdout+off.stderr)
            self.assertIn("feature_disabled",off.stderr)
            on=subprocess.run(args,cwd=root,env={**env,"SKILLTRACE_NATIVE_PLUGIN_ONBOARDING":"1"},
                              capture_output=True,text=True,timeout=30)
            self.assertEqual(on.returncode,0,on.stdout+on.stderr)
            status=json.loads(on.stdout)
            self.assertEqual(status["installation"]["status"],"not_checked")
            self.assertEqual(status["hook_trust"]["status"],"not_inspected")
            self.assertFalse(status["capture"]["effective"])
            self.assertEqual(status["task_read_evidence"]["status"],"not_checked")
            self.assertEqual(list(root.iterdir()),[])

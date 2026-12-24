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
            self.assertEqual(len(features),4)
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

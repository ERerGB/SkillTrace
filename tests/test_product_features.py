import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor import features
from skills_auditor import handbook_pilot as pilot
from skills_auditor.cli import apply_dedup, apply_route, plan_dedup, route_pipeline
from skills_auditor.observability import sensor_event_from_payload
from skills_auditor.skill_trace import read_settings, set_enabled

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT/"plugins/skill-trace/scripts/sensor_hook.py"


class ProductFeatureTests(unittest.TestCase):
    def test_registry_defaults_explicit_and_malformed(self):
        for flag in features.FEATURES:
            self.assertEqual(features.evaluate(flag, {}).enabled, flag.default)
            for value, expected in (("0",False),("1",True),("true",False),("",False)):
                result=features.evaluate(flag,{flag.environment:value})
                self.assertEqual(result.enabled, expected if flag.implemented else False)
                self.assertEqual(result.reason, ("environment" if value in ("0","1") else "invalid") if flag.implemented else "not_implemented")
        self.assertFalse(features.HOSTED_CATALOG.default)
        self.assertFalse(features.HANDBOOK_PILOT.default)
        self.assertTrue(features.LEGACY_WRITES.default)
        self.assertTrue(features.SKILL_TRACE_PLUGIN.default)
        self.assertFalse(features.FEEDBACK_SUBMIT.default)

    def test_feature_catalog_can_be_queried_without_state_or_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            env={k:v for k,v in os.environ.items() if k in ("PATH","LANG","PYTHONPATH")}
            env.update(HOME=str(root), SKILLTRACE_PLUGIN="unsafe-secret-shaped-value")
            value=subprocess.run([sys.executable,str(ROOT/"scripts/skills_audit.py"),"feature-flags","status"],env=env,cwd=root,capture_output=True,text=True,check=True)
            flags={f["key"]:f for f in json.loads(value.stdout)["features"]}
            self.assertEqual(set(flags), {f.key for f in features.FEATURES})
            self.assertFalse(flags['cross-environment-inventory']['enabled'])
            self.assertEqual(flags['cross-environment-inventory']['reason'],'not_implemented')
            self.assertFalse(flags["skill-trace-plugin"]["enabled"])
            self.assertEqual(flags["skill-trace-plugin"]["reason"],"invalid")
            self.assertNotIn("unsafe-secret-shaped-value",value.stdout+value.stderr)
            self.assertEqual(list(root.iterdir()),[])

    def test_plugin_off_does_not_read_payload_or_erase_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);settings=root/"consent.json";logs=root/"logs"
            env=dict(os.environ,HOME=str(root),CODEX_HOME=str(root/"codex"),SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(settings),SKILLS_AUDITOR_REPO=str(ROOT))
            env.pop("SKILLS_AUDITOR_SKILL_TRACE",None)
            with patch.dict(os.environ,env,clear=True):
                set_enabled(True)
            before=settings.read_bytes()
            off={**env,"SKILLTRACE_PLUGIN":"0"}
            def run(extra,environment):
                return subprocess.run([sys.executable,str(HOOK),"--provider","codex","--log-dir",str(logs),*extra],env=environment,cwd=root,capture_output=True,text=True,check=True)
            result=run(["--input-file",str(root/"missing")],off)
            self.assertEqual(result.stdout+result.stderr,"")
            self.assertFalse(logs.exists())
            with patch.dict(os.environ,off,clear=True):
                state=read_settings()
                self.assertTrue(state["user_capture_enabled"])
                self.assertFalse(state["enabled"])
                self.assertFalse(state["product_feature_enabled"])
            payload=root/"payload.json"
            payload.write_text(json.dumps({"hook_event_name":"PreToolUse","session_id":"fixture","tool_use_id":"call","cwd":str(root),"tool_name":"Read","tool_input":{"file_path":str(root/"SKILL.md")}}))
            on={**env,"SKILLTRACE_PLUGIN":"1"}
            run(["--input-file",str(payload)],on)
            self.assertEqual(len(list(logs.rglob("*.jsonl"))),1)
            self.assertEqual(settings.read_bytes(),before)
            observed={p:p.read_bytes() for p in logs.rglob("*.jsonl")}
            run(["--input-file",str(payload)],{**on,"SKILLS_AUDITOR_SKILL_TRACE":"0"})
            self.assertEqual({p:p.read_bytes() for p in logs.rglob("*.jsonl")},observed)

    def test_legacy_off_keeps_preview_and_blocks_direct_mutation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);skills=root/"skills";pack=skills/"pack";canon=pack/"SKILL.md";dup=pack/"deep"/"SKILL.md"
            dup.parent.mkdir(parents=True);data=b"---\nname: pack\n---\n";canon.write_bytes(data);dup.write_bytes(data)
            traces=root/"traces"
            with patch.dict(os.environ,{features.LEGACY_WRITES.environment:"0"}):
                actions,_=plan_dedup(skills)
                self.assertEqual(len(actions),1)
                _,routing=route_pipeline(skills,"codex","delete",traces)
                self.assertFalse(traces.exists())
                for invoke in (lambda:apply_dedup(actions),lambda:apply_route(routing,skills)):
                    with self.assertRaises(features.FeatureDisabledError):invoke()
                self.assertEqual(canon.read_bytes(),data)
                self.assertEqual(dup.read_bytes(),data)
                self.assertFalse(dup.is_symlink())
            with patch.dict(os.environ,{features.LEGACY_WRITES.environment:"1"}):
                self.assertEqual(apply_dedup(actions),1)
                self.assertTrue(dup.is_symlink())

    def test_handbook_product_off_prevents_new_sessions_but_retains_old_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);skill=root/"SKILL.md";skill.write_text("---\nname: fixture\n---\n");catalog=root/"catalog.json"
            catalog.write_text(json.dumps([{"id":"fixture/skill","maintenance_scope":"user_maintained","source_revision":"a"*40,"sha256":hashlib.sha256(skill.read_bytes()).hexdigest(),"paths":[str(skill)]}]))
            config=root/"pilot.json";db=root/"db"
            base={pilot.CONFIG_ENV:str(config),"SKILLS_AUDITOR_SKILL_TRACE":"1",features.SKILL_TRACE_PLUGIN.environment:"1"}
            with patch.dict(os.environ,{**base,features.HANDBOOK_PILOT.environment:"0"}):
                with self.assertRaises(features.FeatureDisabledError):pilot.initialize(catalog,db,path=config)
                self.assertFalse(db.exists());self.assertFalse(config.exists())
            def observe(session):
                p={"session_id":session,"hook_event_name":"PreToolUse","tool_use_id":"call","cwd":str(root),"tool_name":"Read","model":"fixture","tool_input":{"file_path":str(skill)}}
                return pilot.observe_hook(sensor_event_from_payload(p,provider="codex"),p)
            with patch.dict(os.environ,{**base,features.HANDBOOK_PILOT.environment:"1"}):
                state=pilot.initialize(catalog,db,path=config)
                observe("first")
                self.assertEqual(pilot.report(state)["observed_sessions"],1)
            snapshot=(config.read_bytes(),(db/"pilot.sqlite3").read_bytes())
            for flags in ({features.HANDBOOK_PILOT.environment:"0"},{features.HANDBOOK_PILOT.environment:"1",features.SKILL_TRACE_PLUGIN.environment:"0"},{features.HANDBOOK_PILOT.environment:"1","SKILLS_AUDITOR_SKILL_TRACE":"0"}):
                with patch.dict(os.environ,{**base,**flags}):
                    observe("second")
                    self.assertEqual(pilot.report(pilot.read_config(config))["observed_sessions"],1)
                    self.assertEqual((config.read_bytes(),(db/"pilot.sqlite3").read_bytes()),snapshot)
            with patch.dict(os.environ,{**base,features.HANDBOOK_PILOT.environment:"1"}):
                observe("second")
                self.assertEqual(pilot.report(pilot.read_config(config))["observed_sessions"],2)
                self.assertEqual(config.read_bytes(),snapshot[0])

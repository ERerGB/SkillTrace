import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from skills_auditor.cli import main
from skills_auditor.features import NATIVE_PLUGIN_ONBOARDING, FeatureDisabledError
from skills_auditor.observability import SensorEvent, write_sensor_event
from skills_auditor.plugin_readiness import native_status, parse_native_status, readiness, task_read_evidence
from skills_auditor.skill_trace import log_root, set_enabled


def plugin(installed=True, enabled=True, **extra):
    return dict(name="skill-trace", marketplaceName="skills-auditor-local", version="0.4.2",
                source={"source": "local", "path": "/not-returned"}, installed=installed, enabled=enabled, **extra)


class NativeStatusTests(unittest.TestCase):
    def test_shape_matches_observed_native_and_never_echoes_private_fields(self):
        correct = {"installed": [plugin()], "available": []}
        self.assertEqual(parse_native_status(correct)["status"], "installed_enabled")
        self.assertNotIn("not-returned", json.dumps(parse_native_status(correct)))
        self.assertEqual(parse_native_status({"installed": [plugin(enabled=False)], "available": []})["status"], "installed_disabled")
        self.assertEqual(parse_native_status({"installed": [], "available": [plugin(False, False)]})["status"], "available")
        other = {**plugin(), "marketplaceName": "other"}
        self.assertEqual(parse_native_status({"installed": [other], "available": []})["status"], "not_listed")
        self.assertEqual(parse_native_status({"installed": [other, plugin()], "available": []})["status"], "installed_enabled")
        malformed = ({}, {"installed": [None], "available": []},
                     {"installed": [plugin(), plugin()], "available": []},
                     {"installed": [plugin(False, False)], "available": []},
                     {"installed": [], "available": [plugin(False, True)]},
                     {"installed": [{**plugin(), "version": "secret / path"}], "available": []},
                     {"installed": [{**plugin(), "enabled": "true"}], "available": []})
        for row in malformed:
            self.assertEqual(parse_native_status(row)["status"], "unknown")
        self.assertEqual(parse_native_status({"installed": [{**plugin(), "source": {"source": "remote"}}], "available": []})["status"], "unexpected_source")

    def test_native_command_only_selected_marketplace_no_raw_errors(self):
        with patch("skills_auditor.plugin_readiness.shutil.which", return_value=None):
            self.assertEqual(native_status()["reason"], "codex_unavailable")
        with patch("skills_auditor.plugin_readiness.shutil.which", return_value="/fixture/codex"):
            result = SimpleNamespace(returncode=0, stdout=json.dumps({"installed":[plugin()], "available":[]}).encode())
            with patch("skills_auditor.plugin_readiness.subprocess.run", return_value=result) as run:
                self.assertEqual(native_status()["status"], "installed_enabled")
            self.assertEqual(run.call_args.args[0], ["/fixture/codex","plugin","list","--marketplace","skills-auditor-local","--available","--json"])
            for bad in (SimpleNamespace(returncode=1,stdout=b"private"), SimpleNamespace(returncode=0,stdout=b"private-not-json"),
                        SimpleNamespace(returncode=0,stdout=b"x" * (1024*1024+1))):
                with patch("skills_auditor.plugin_readiness.subprocess.run", return_value=bad):
                    self.assertEqual(native_status()["reason"], "native_listing_unavailable")
            with patch("skills_auditor.plugin_readiness.subprocess.run", side_effect=subprocess.TimeoutExpired("fixture",15)):
                self.assertEqual(native_status()["reason"], "native_listing_unavailable")


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve(); previous=Path.cwd();os.chdir(self.root);self.addCleanup(os.chdir,previous)
        env=patch.dict(os.environ,{"CODEX_HOME":str(self.root/"codex"),"CODEX_THREAD_ID":"task",
                                  NATIVE_PLUGIN_ONBOARDING.environment:"1","SKILLTRACE_PLUGIN":"1"})
        env.start();self.addCleanup(env.stop)
        for key in ("SKILLS_AUDITOR_SKILL_TRACE","SKILLS_AUDITOR_SKILL_TRACE_CONFIG","SKILLS_AUDITOR_LOG_DIR"):
            os.environ.pop(key,None)

    def event(self, hook, call_id, path="skills/demo/SKILL.md", response=False, **extra):
        fields=dict(provider="codex",event_type="skill_file_access",source="hook",session_id="task",cwd=str(self.root),
                    tool_name="Read",operation="read",path=path,call_id=call_id,
                    metadata={"skill_trace":1,"hook_event_name":hook,"has_tool_response":response})
        fields.update(extra)
        return write_sensor_event(SensorEvent(**fields),log_root(self.root))

    def test_admission_and_independent_states(self):
        with patch.dict(os.environ,{NATIVE_PLUGIN_ONBOARDING.environment:"0"}), patch("skills_auditor.plugin_readiness.native_status") as query:
            with self.assertRaises(FeatureDisabledError):
                readiness()
            query.assert_not_called()
        with patch("skills_auditor.plugin_readiness.native_status",return_value={"status":"installed_enabled"}):
            off=readiness()
            self.assertEqual(off["installation"]["status"],"installed_enabled")
            self.assertFalse(off["capture"]["effective"])
            self.assertEqual(off["hook_trust"]["status"],"not_inspected")
            self.assertEqual(off["task_read_evidence"]["status"],"not_checked")
            self.assertIn("choose whether",off["next_step"])
        with patch("skills_auditor.plugin_readiness.native_status") as query:
            local=readiness(local_only=True); query.assert_not_called()
            self.assertEqual(local["installation"]["status"],"not_checked")
        self.assertFalse((self.root/"codex").exists())
        for state in ("available","not_listed","unexpected_source","installed_disabled","unknown"):
            with patch("skills_auditor.plugin_readiness.native_status",return_value={"status":state}):
                self.assertEqual(readiness()["installation"]["status"],state)
        with self.assertRaises(ValueError):readiness(host="cursor")

    def test_stricter_same_call_read_evidence_not_hook_health_or_trust(self):
        set_enabled(True)
        self.event("PreToolUse","different-a");self.event("PostToolUse","different-b",response=True)
        self.event("PreToolUse","ambiguous");self.event("PostToolUse","ambiguous",path="other/SKILL.md",response=True)
        self.event("PreToolUse","failed");self.event("PostToolUse","failed",status="failed",response=True)
        self.event("PreToolUse","wrong-task");self.event("PostToolUse","wrong-task",session_id="other",response=True)
        self.event("PreToolUse","wrong-cwd");self.event("PostToolUse","wrong-cwd",cwd=str(self.root/"other"),response=True)
        self.event("PreToolUse","no-skill",path="README.md");self.event("PostToolUse","no-skill",path="README.md",response=True)
        self.event("PreToolUse","stale",timestamp=(datetime.now(timezone.utc)-timedelta(minutes=6)).isoformat())
        self.event("PostToolUse","stale",response=True)
        self.event("PostToolUse","reversed",response=True);self.event("PreToolUse","reversed")
        with patch("skills_auditor.plugin_readiness.native_status",return_value={"status":"installed_enabled"}):
            unmatched=readiness()
            self.assertEqual(unmatched["hook_health"],"healthy")
            self.assertEqual(unmatched["task_read_evidence"]["status"],"not_observed")
            self.event("PreToolUse","paired");self.event("PostToolUse","paired",response=True)
            self.event("PreToolUse","pair-no-response");self.event("PostToolUse","pair-no-response")
            before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
            result=readiness()
            self.assertEqual(result["task_read_evidence"],{"status":"paired_read_hooks","matched_read_calls":2,"response_observed_calls":1})
            self.assertEqual(result["hook_trust"]["status"],"not_inspected")
            self.assertNotIn(str(self.root),json.dumps(result))
            self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual(task_read_evidence({"enabled":True})["reason"],"task_id_required")
        with patch("skills_auditor.plugin_readiness._tail_events",side_effect=PermissionError("fixture")):
            self.assertEqual(readiness(local_only=True)["task_read_evidence"]["status"],"unknown")

    def test_cli_package_operation_and_flag_off(self):
        def cli(*args):
            out,err=io.StringIO(),io.StringIO()
            with patch("sys.argv",["skills-audit",*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                code=main()
            return code,out.getvalue(),err.getvalue()
        with patch.dict(os.environ,{NATIVE_PLUGIN_ONBOARDING.environment:"0"}):
            code,out,err=cli("plugin","status","--host","codex","--local-only","--format","json")
            self.assertEqual(code,3);self.assertIn("feature_disabled",err)
        code,out,err=cli("plugin","status","--host","codex","--local-only","--format","json")
        self.assertEqual(code,0,err)
        self.assertEqual(json.loads(out)["installation"]["status"],"not_checked")
        code,out,err=cli("plugin","status","--host","codex","--local-only")
        self.assertEqual(code,0);self.assertIn("Hook trust: not_inspected",out)

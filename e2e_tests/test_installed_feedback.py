"""Installed wheel acceptance for the local, consent-gated feedback boundary."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI=os.environ["SKILLS_AUDITOR_CLI"]


class InstalledFeedback(unittest.TestCase):
    def test_local_preview_and_denial_leave_existing_state_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            old=root/"prior-user-state"
            old.write_bytes(b"existing fixture")
            env={**os.environ,"HOME":str(root),"SKILLTRACE_FEEDBACK_SUBMIT":"0"}
            def call(*args,flags=None):
                return subprocess.run([CLI,"feedback",*map(str,args)], cwd=root,
                                      env={**env,**(flags or {})}, capture_output=True,text=True,timeout=10)
            preview=call("preview","--stage","upgrade","--domain","delivery",
                         "--code","unrelated_change","--outcome","blocked")
            self.assertEqual(preview.returncode,0,preview.stderr)
            report=json.loads(preview.stdout)
            self.assertEqual(report["report"]["domain"],"delivery")
            self.assertEqual(list(root.iterdir()),[old])
            path=root/"report.json"
            path.write_text(preview.stdout,encoding="utf-8")
            result=call("send",path,"--approve-report-id",report["report_id"])
            self.assertEqual(result.returncode,3,result.stderr)
            result=call("send",path,"--approve-report-id","a"*64,flags={"SKILLTRACE_FEEDBACK_SUBMIT":"1"})
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertIn("approval_required",result.stderr)
            self.assertEqual(old.read_bytes(),b"existing fixture")
            self.assertEqual(path.read_text(encoding="utf-8"),preview.stdout)

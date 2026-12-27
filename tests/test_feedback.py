import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

from skills_auditor import feedback as f
from skills_auditor.features import FEEDBACK_SUBMIT, FeatureDisabledError

ROOT = Path(__file__).resolve().parents[1]


class FeedbackTests(unittest.TestCase):
    def report(self, **values):
        return f.prepare_feedback(**{"stage": "upgrade", "outcome": "blocked",
                                      "code": "unsupported_platform", **values})

    def test_preview_is_local_and_structured(self):
        with patch.object(f, "_request") as network, patch.object(f.platform, "system", return_value="Darwin"):
            report = self.report()
            self.assertEqual(report["report"]["platform"], "macos")
            self.assertEqual(report["report"]["domain"], "general")
            self.assertEqual(report["report"]["target_version"], report["report"]["client_version"])
            self.assertNotIn("note", report["report"])
            self.assertNotEqual(report["report_id"], self.report()["report_id"])
            self.assertEqual(f._parse_json(f.validate_feedback(report)), report)
            network.assert_not_called()
            for system, expected in (("Windows", "windows"), ("Linux", "linux"), ("Other", "other")):
                f.platform.system.return_value = system
                self.assertEqual(self.report()["report"]["platform"], expected)
        with patch.object(f.uuid, "uuid4", return_value=SimpleNamespace(hex="1"*32)), patch.object(f, "__version__", "0.15.0"):
            report = self.report(domain="delivery", platform_name="windows", previous_version="0.15.0",
                                 target_version="0.15.0", note="启动失败，无法完成升级。🙂")
        self.assertEqual(f.validate_feedback(report), (ROOT/"services/feedback/fixture.json").read_bytes())

    def test_optional_note_and_version_validation(self):
        for note in ("", " spaces ", "raw /etc/private", r"C:\private", "name@example.test",
                     "token=secret", "Bearer dummy", "https:foo", "-----BEGIN KEY",
                     "sk-testabcdefgh", "ghp_abcdefgh", "a"*32, "127.0.0.1",
                     "line\nline", "\ud800", "secret\u00a0=private", "note\ufefftext", "中文"*100):
            with self.subTest(note=repr(note)[:50]), self.assertRaises(f.FeedbackError) as error:
                self.report(note=note)
            self.assertEqual(error.exception.code, "unsafe_note")
        self.assertEqual(self.report(note="升级失败。")["report"]["note"], "升级失败。")
        for version in ("0.1", "a", "0.15.0\n", "x"*200, 1):
            with self.assertRaises(f.FeedbackError):
                self.report(previous_version=version)
        for fields in ({"stage":"unknown"}, {"domain":"delivery-test"}, {"component":None},
                       {"platform_name":"private-host"}):
            with self.assertRaises(f.FeedbackError):
                self.report(**fields)

    def test_report_id_binds_exact_payload_and_recipient(self):
        report = self.report()
        for mutate in (lambda r: r.update(destination="https://invalid.example"),
                       lambda r: r["report"].update(code="other"),
                       lambda r: r["report"].update(path="/private"),
                       lambda r: r["report"].pop("nonce"),
                       lambda r: r["report"].update(nonce="x"),
                       lambda r: r.update(report_id=False),
                       lambda r: r.update(extra="private")):
            changed = json.loads(json.dumps(report))
            mutate(changed)
            with self.assertRaises(f.FeedbackError):
                f.validate_feedback(changed)
        for value in (None, [], {}, {"destination":None,"report":None,"report_id":None}):
            with self.assertRaises(f.FeedbackError):
                f.validate_feedback(value)

    def test_bounded_regular_file_and_duplicate_keys(self):
        report = self.report()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(f.read_feedback(path), report)
            for raw in (b'{"report_id":"a","report_id":"b"}', b"\xff", b"["*4097,
                        b'{"x":NaN}', b"["*1000+b"]"*1000):
                path.write_bytes(raw)
                with self.assertRaises(f.FeedbackError):
                    f.read_feedback(path)
            for bad in (path.parent, path.parent/"absent"):
                with self.assertRaises(f.FeedbackError):
                    f.read_feedback(bad)
        with self.assertRaises(f.FeedbackError):
            f._canonical({"extra": float("inf")})

    def test_submit_requires_feature_and_exact_approval(self):
        report = self.report()
        with patch.object(f, "_request") as network:
            for env in ({}, {FEEDBACK_SUBMIT.environment:"0"}, {FEEDBACK_SUBMIT.environment:"true"}):
                with patch.dict(os.environ, env, clear=True), self.assertRaises(FeatureDisabledError):
                    f.submit_feedback(report, approved_report_id=report["report_id"])
            with patch.dict(os.environ,{FEEDBACK_SUBMIT.environment:"1"},clear=True):
                for wrong in ("a"*64, "", None):
                    with self.assertRaises(f.FeedbackError) as error:
                        f.submit_feedback(report, approved_report_id=wrong)
                    self.assertEqual(error.exception.code,"approval_required")
            network.assert_not_called()

    def test_transport_and_receipt_bound_to_report(self):
        report = self.report()
        receipt = {"schema_version":f.RECEIPT_SCHEMA,"report_id":report["report_id"],
                   "received_at":"2026-12-27T08:00:00Z","status":"accepted"}
        with patch.dict(os.environ,{FEEDBACK_SUBMIT.environment:"1"}, clear=True):
            with patch.object(f, "_request", return_value=f._canonical(receipt)) as network:
                self.assertEqual(f.submit_feedback(report,approved_report_id=report["report_id"]),receipt)
                network.assert_called_once_with(f.validate_feedback(report))
            for response in (b"invalid", f._canonical({**receipt,"report_id":"a"*64}),
                             f._canonical({**receipt,"extra":"sensitive"}),
                             f._canonical({**receipt,"status":"resolved"}),
                             f._canonical({**receipt,"received_at":"unknown"}),
                             f._canonical({**receipt,"received_at":"2026-02-30T08:00:00Z"})):
                with patch.object(f, "_request",return_value=response),self.assertRaises(f.FeedbackError) as error:
                    f.submit_feedback(report,approved_report_id=report["report_id"])
                self.assertEqual(error.exception.code,"submission_unknown")
            with patch.object(f, "_request", side_effect=f.FeedbackError("rate_limited","test")),self.assertRaises(f.FeedbackError):
                f.submit_feedback(report,approved_report_id=report["report_id"])

    def test_https_transport_no_redirect_no_ambient_proxy(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 201
        response.read.return_value = b"test"
        with patch.object(f.urllib.request, "build_opener",return_value=opener) as factory:
            self.assertEqual(f._request(b"test"),b"test")
            self.assertEqual(factory.call_args.args[0].proxies,{})
            self.assertIsNone(factory.call_args.args[1].redirect_request(None,None,307,None,None,"http://invalid"))
            req = opener.open.call_args.args[0]
            self.assertEqual(req.full_url,f.DESTINATION)
            self.assertEqual(req.get_method(),"POST")
            self.assertNotIn("Authorization",req.headers)
            self.assertEqual(req.data,b"test")
            response.status=503
            with self.assertRaises(f.FeedbackError) as error:
                f._request(b"test")
            self.assertEqual(error.exception.code,"submission_failed")
            for status,code in ((429,"rate_limited"),(307,"submission_failed")):
                response_body = io.BytesIO(b"redacted HTTP response fixture")
                opener.open.side_effect=urllib.error.HTTPError(f.DESTINATION,status,"unsafe response",{},response_body)
                with self.assertRaises(f.FeedbackError) as error:
                    f._request(b"test")
                self.assertEqual(error.exception.code,code)
                self.assertNotIn("unsafe response",str(error.exception))
                self.assertTrue(response_body.closed)
            opener.open.side_effect=OSError("private path")
            with self.assertRaises(f.FeedbackError) as error:
                f._request(b"test")
            self.assertEqual(error.exception.code,"submission_unknown")
            self.assertNotIn("private path",str(error.exception))

    def test_cli_preview_and_send_approval_in_isolated_root(self):
        cli=[sys.executable,str(ROOT/"scripts/skills_audit.py"),"feedback"]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            env={**os.environ, "HOME":str(root)}
            env.pop(FEEDBACK_SUBMIT.environment,None)
            def call(*args,flags=None):
                return subprocess.run([*cli,*args],cwd=root,env={**env,**(flags or {})},
                                      capture_output=True,text=True, timeout=10)
            preview=call("preview","--stage","upgrade","--code","version_mismatch","--outcome","partial")
            self.assertEqual(preview.returncode,0,preview.stderr)
            self.assertEqual(list(root.iterdir()),[])
            report=json.loads(preview.stdout)
            path=root/"feedback.json"
            path.write_text(preview.stdout,encoding="utf-8")
            before=path.read_bytes()
            blocked=call("send",str(path),"--approve-report-id",report["report_id"])
            self.assertEqual(blocked.returncode,3,blocked.stderr)
            self.assertIn("feature_disabled",blocked.stderr)
            altered=call("send",str(path),"--approve-report-id","0"*64,flags={FEEDBACK_SUBMIT.environment:"1"})
            self.assertEqual(altered.returncode,2,altered.stderr)
            self.assertIn("approval_required",altered.stderr)
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(list(root.iterdir()),[path])

    def test_cli_error_does_not_echo_rejected_content(self):
        err=io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(f.main(["preview","--stage","upgrade","--code","other","--outcome","failed",
                                    "--note","token=secret-value"]),2)
        self.assertNotIn("secret-value",err.getvalue())

"""Regression for native Windows admission without pretending POSIX locks exist."""
from argparse import Namespace
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor import cli, platform_support
from skills_auditor.lifecycle.common import atomic_json, durable_mkdir
from skills_auditor.lifecycle.repository import Repository
from skills_auditor.workspace.registry import Registry


class WindowsSupportTest(unittest.TestCase):
    def test_allowlist_is_narrow(self):
        allowed = [Namespace(command=cmd) for cmd in ("metadata", "audit-discovery", "feature-flags")]
        allowed += [Namespace(command="audit", with_drift=False),
                    Namespace(command="skill-trace", action="status"),
                    Namespace(command="skill-trace", action="check")]
        denied = [Namespace(command=cmd) for cmd in ("workspace", "protocol", "integrate", "apply", "verify",
                                                    "future-mutation", "metadata-repair", "lifecycle", "sync")]
        denied += [Namespace(command="audit", with_drift=True),
                   Namespace(command="skill-trace", action="enable"),
                   Namespace(command="skill-trace", action="disable")]
        with patch.object(platform_support, "is_native_windows", return_value=True):
            for args in allowed:
                platform_support.require_cli_capability(args)
            for args in denied:
                with self.subTest(args=args):
                    with self.assertRaises(platform_support.PlatformUnsupportedError) as error:
                        platform_support.require_cli_capability(args)
                    self.assertEqual(error.exception.code, "platform_unsupported")
                    self.assertEqual(error.exception.exit_code, 3)

    def test_posix_has_no_new_restrictions(self):
        with patch.object(platform_support, "is_native_windows", return_value=False):
            platform_support.require_posix_backend("anything")
            platform_support.require_cli_capability(Namespace(command="future-mutation"))

    def test_no_managed_directory_or_state_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "not-created"
            with patch.object(platform_support, "is_native_windows", return_value=True):
                for call in (lambda: durable_mkdir(root), lambda: atomic_json(root / "plan.json", {}),
                             lambda: Repository(root), lambda: Registry(root)):
                    with self.assertRaises(platform_support.PlatformUnsupportedError):
                        call()
                    self.assertFalse(root.exists())

    def test_public_entrypoint_reports_stable_refusal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = io.StringIO()
            with patch.object(platform_support, "is_native_windows", return_value=True):
                with patch.object(sys, "argv", ["skills-audit", "lifecycle", "--project-root",
                                                 str(root), "--format", "json", "list"]):
                    with redirect_stdout(output):
                        self.assertEqual(cli.main(), 3)
                self.assertEqual(json.loads(output.getvalue())["code"], "platform_unsupported")
                self.assertFalse((root / ".skills-auditor-local").exists())
                error = io.StringIO()
                with patch.object(sys, "argv", ["skills-audit", "metadata-repair", "--skills-dir",
                                                 str(root), "--apply"]):
                    with redirect_stderr(error):
                        self.assertEqual(cli.main(), 3)
                self.assertIn("platform_unsupported", error.getvalue())
                self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

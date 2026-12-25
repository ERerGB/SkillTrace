"""Read the same retained package from the lifecycle CLI and an independent caller."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.domains import package
from skills_auditor.lifecycle import cli
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.lifecycle.locking import locked_paths
from skills_auditor.protocol_resources import HOSTS


def evidence(root):
    def entry(path):
        info = path.lstat()
        data = (os.readlink(path) if path.is_symlink() else
                hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
        return info.st_ino, info.st_mode, info.st_mtime_ns, info.st_ctime_ns, data
    return {str(path.relative_to(root)): entry(path) for path in root.rglob("*")}


class RetainedProtocol(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        consent = patch.dict(os.environ, SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(self.root / "consent"))
        consent.start()
        self.addCleanup(consent.stop)
        self.source = self.root / "source"
        self.entry = self.source / "nested/SKILL.md"
        self.entry.parent.mkdir(parents=True)
        self.header = "---\nname: review\ndescription: fixture\ncontext: fork\nagent: reviewer\n---\n"
        self.entry.write_text(self.header + "[guide](first.md)\n")
        (self.entry.parent / "first.md").write_text("Original")
        self.project = self.root / "project"
        self.project.mkdir()
        self.manager = Manager(self.project)
        self.addCleanup(self.manager.repository.close)
        first = self.activate("install", target=self.root / "installed")
        self.v1 = first["version_id"]
        self.installation = first["installation_id"]

    def activate(self, operation, **inputs):
        plan = self.manager.plan(operation, source=self.source, entrypoint="nested", **inputs)
        return self.manager.apply(plan, approve_plan_id=plan["plan_id"])

    def console(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli.main(["--project-root", str(self.project), "--format", "json", "protocol", *args])
        return code, json.loads(output.getvalue())

    def assert_blocked(self, version, expected, flags=(), **options):
        before = evidence(self.root)
        with self.assertRaises(LifecycleError) as caught:
            package.inspect_retained_protocol(self.manager, version, **options)
        code, report = self.console(version, *flags)
        self.assertEqual((caught.exception.code, report["code"]), (expected, expected))
        self.assertNotEqual(code, 0)
        if expected != "invalid_arguments":
            self.assertEqual(caught.exception.to_dict(), {k: report[k] for k in caught.exception.to_dict()})
        self.assertEqual(evidence(self.root), before)

    def test_read_exact_historical_and_current_versions_without_refresh_or_plan(self):
        self.entry.write_text(self.header + "[guide](second.md)\n")
        v2 = self.activate("update", installation_id=self.installation)["version_id"]
        self.entry.write_text("Changed upstream")
        before = evidence(self.root)
        with patch.object(Manager, "verify", side_effect=AssertionError("Unexpected installation write")), \
                patch.object(Manager, "plan", side_effect=AssertionError("Unexpected plan")):
            for version, status in ((self.v1, "file"), (v2, "missing")):
                for host in HOSTS:
                    with self.subTest(version=version, host=host):
                        report = package.inspect_retained_protocol(self.manager, version, resources=host)
                        self.assertEqual(self.console(version, "--resources", host), (0, report))
                        self.assertEqual(report["source"]["version_id"], version)
                        self.assertEqual(report["source"]["file"], "nested/SKILL.md")
                        self.assertEqual(report["resources"][0]["status"], status)
                for claude in (False, True):
                    report = package.inspect_retained_protocol(self.manager, version, claude_code=claude)
                    self.assertEqual(report["source"]["kind"], "claude-skill" if claude else "skill")
                    self.assertEqual(self.console(version, *(["--claude-code"] if claude else [])), (0, report))
        self.assertEqual(evidence(self.root), before)

    def test_cli_delegates_once_to_the_opened_owner(self):
        with patch.object(package, "inspect_retained_protocol", wraps=package.inspect_retained_protocol) as read:
            code, report = self.console(self.v1, "--resources", "codex")
        self.assertEqual((code, report["host"]), (0, "codex"))
        read.assert_called_once()
        manager, version = read.call_args.args
        self.assertEqual((manager.project_root, version), (self.project, self.v1))
        self.assertEqual(read.call_args.kwargs, {"claude_code": False, "resources": "codex"})

    def test_no_implicit_protocol_or_unscoped_owner(self):
        with patch.object(Manager, "protocol_relations", side_effect=AssertionError("Unexpected read")):
            for manager, version, options in ((None, self.v1, {}), (self.manager, None, {}),
                                              (self.manager, self.v1, {"claude_code": None}),
                                              (self.manager, self.v1, {"claude_code": 1}),
                                              (self.manager, self.v1, {"resources": []})):
                with self.assertRaises(LifecycleError) as caught:
                    package.inspect_retained_protocol(manager, version, **options)
                self.assertEqual((caught.exception.code, caught.exception.exit_code), ("invalid_arguments", 2))
            self.assert_blocked(self.v1, "invalid_arguments", ["--claude-code=false"], claude_code="false")
            self.assert_blocked(self.v1, "invalid_arguments", ["--resources", "unknown"], resources="unknown")
            self.assert_blocked(self.v1, "invalid_arguments", ["--resources", "codex", "--claude-code"],
                                resources="codex", claude_code=True)

    def test_missing_corrupt_and_locked_versions_do_not_fall_back(self):
        self.assert_blocked("absent", "record_missing")
        with locked_paths([self.manager.state_root / "registry"]):
            self.assert_blocked(self.v1, "lock_contended")
        helper = (self.root / "installed/first.md").resolve(strict=True)
        helper.chmod(0o644)
        helper.write_text("changed")
        self.assert_blocked(self.v1, "snapshot_corrupt")

    def test_bad_retained_document_keeps_the_cli_error_and_legacy_reader(self):
        self.entry.write_text("No frontmatter")
        bad = self.activate("update", installation_id=self.installation)["version_id"]
        with self.assertRaises(ValueError):
            self.manager.protocol_relations(bad)
        self.assert_blocked(bad, "operation_failed")
        self.assertEqual(self.console(self.v1)[0], 0)

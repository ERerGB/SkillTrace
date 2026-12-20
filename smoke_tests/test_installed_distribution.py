"""Smoke tests for an installed skills-auditor wheel.

These tests deliberately do not import ``skills_auditor`` from the test process.
The artifact runner supplies paths to a clean virtual environment so every probe
crosses the installed distribution boundary.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


def required_path(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} must be provided by the artifact test runner")
    return Path(value).resolve()


CLI = required_path("SKILLS_AUDITOR_CLI")
PYTHON = required_path("SKILLS_AUDITOR_PYTHON")
PROJECT_ROOT = required_path("SKILLS_AUDITOR_PROJECT_ROOT")
EXPECTED_VERSION = os.environ.get("SKILLS_AUDITOR_EXPECTED_VERSION", "")


class TestInstalledDistributionSmoke(unittest.TestCase):

    def test_audit_help_matches_observed_exit_codes(self) -> None:
        help_result = self.run_process(str(CLI), "audit", "--help")
        self.assertEqual(help_result.returncode, 0)
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            for folder in ("first", "second"):
                skill = root / folder
                skill.mkdir()
                (skill / "SKILL.md").write_text(
                    "---\nname: shared\ndescription: Test skill\n---\n", encoding="utf-8"
                )
            invalid = root / "invalid"
            invalid.mkdir()
            (invalid / "SKILL.md").write_text("# Missing frontmatter\n", encoding="utf-8")
            broken = root / "broken"
            broken.symlink_to(root / "absent")

            cases = [
                (5, "invalid_metadata", ["--fail-on-duplicate-names"]),
                (4, "duplicate_names", ["--allow-invalid-metadata", "--fail-on-duplicate-names"]),
                (3, "broken_link", ["--allow-invalid-metadata"]),
                (0, "passed", ["--allow-invalid-metadata"]),
            ]
            for code, reason, options in cases:
                with self.subTest(code=code):
                    if code == 0:
                        broken.unlink()
                    result = self.run_process(str(CLI), "audit", "--skills-dir", base, *options)
                    self.assertEqual(result.returncode, code, result.stderr)
                    summary = result.stdout.splitlines()[-1]
                    prefix = f"audit result: exit={code} reason={reason} | "
                    self.assertTrue(summary.startswith(prefix), summary)
                    explanation = summary[len(prefix):]
                    self.assertTrue(explanation.strip())
                    self.assertIn(f"{code} {reason}: {explanation}", help_result.stdout)

        invalid_args = self.run_process(str(CLI), "audit", "--skills-dir")
        self.assertEqual(invalid_args.returncode, 2)
        self.assertIn("--skills-dir", invalid_args.stderr)
        self.assertIn("2 invalid_arguments:", help_result.stdout)

    def test_installed_manual_and_sample_are_available_offline(self) -> None:
        for topic in ("index", "demo", "first-audit"):
            result = self.run_process(str(CLI), "docs", topic)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("skills-audit", result.stdout)
        result = self.run_process(str(CLI), "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("demo-skill", result.stdout)

    def test_package_name_opens_help_and_the_same_manual(self) -> None:
        alias = CLI.with_name("skills-auditor" + CLI.suffix)
        help_result = self.run_process(str(alias), "--help")
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("docs", help_result.stdout)
        manual = self.run_process(str(alias), "docs")
        primary = self.run_process(str(CLI), "docs")
        self.assertEqual(manual.returncode, 0, manual.stderr)
        self.assertEqual(primary.returncode, 0, primary.stderr)
        self.assertEqual(manual.stdout, primary.stdout)

    def run_process(self, *command: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as base:
            return subprocess.run(
                list(command),
                cwd=base,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

    def test_console_entry_point_reports_built_version(self) -> None:
        result = self.run_process(str(CLI), "--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.strip(), f"skills-audit {EXPECTED_VERSION}")

    def test_module_entry_point_matches_console_entry_point(self) -> None:
        console = self.run_process(str(CLI), "--version")
        module = self.run_process(str(PYTHON), "-m", "skills_auditor", "--version")
        self.assertEqual(module.returncode, 0, module.stderr)
        self.assertEqual(module.stderr, "")
        self.assertEqual(module.stdout, console.stdout)

    def test_help_exposes_the_transactional_lifecycle(self) -> None:
        result = self.run_process(str(CLI), "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        for command in ("integrate", "apply", "verify"):
            with self.subTest(command=command):
                self.assertIn(command, result.stdout)

    def test_protocol_command_reads_links_from_installed_wheel(self) -> None:
        entry = PROJECT_ROOT / "skills" / "discover" / "SKILL.md"
        result = self.run_process(str(CLI), "protocol", str(entry))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["source"]["name"], "skills-auditor-discover")
        self.assertIn(("references", "../../SKILL.md"),
                      [(edge["relation"], edge["target"]) for edge in report["relations"]])

    def test_resource_check_from_installed_wheel(self) -> None:
        entry = PROJECT_ROOT / "scripts/test_groups/fixture/expense-review/SKILL.md"
        result = self.run_process(str(CLI), "protocol", str(entry), "--resources", "cursor")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["host"], "cursor")
        self.assertEqual([(r["target"], r["status"]) for r in report["resources"]],
                         [("assets/expense.txt", "file")])

    def test_import_resolves_outside_the_source_checkout(self) -> None:
        probe = (
            "import json, pathlib, skills_auditor; "
            "print(json.dumps({'path': str(pathlib.Path(skills_auditor.__file__).resolve()), "
            "'version': skills_auditor.__version__}))"
        )
        result = self.run_process(str(PYTHON), "-I", "-c", probe)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        installed_path = Path(payload["path"])
        self.assertEqual(payload["version"], EXPECTED_VERSION)
        self.assertFalse(
            installed_path.is_relative_to(PROJECT_ROOT),
            f"artifact smoke imported the source checkout: {installed_path}",
        )

    def test_skill_trace_controls_work_from_installed_wheel(self) -> None:
        with tempfile.TemporaryDirectory() as base:
            settings = Path(base) / "plugin-settings.json"
            env = os.environ.copy()
            env.pop("SKILLS_AUDITOR_SKILL_TRACE", None)
            env["SKILLS_AUDITOR_SKILL_TRACE_CONFIG"] = str(settings)
            for action, enabled in (("status", False), ("enable", True), ("disable", False)):
                result = subprocess.run(
                    [str(CLI), "skill-trace", action, "--format", "json"],
                    cwd=base, env=env, capture_output=True, text=True, timeout=30, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["enabled"], enabled)
                if not enabled:
                    self.assertEqual(payload["status"], "disabled")
            self.assertEqual(sorted(path.name for path in Path(base).iterdir()), [settings.name])


if __name__ == "__main__":
    unittest.main(verbosity=2)

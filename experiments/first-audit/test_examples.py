"""Exercise the candidate examples through this checkout's real CLI."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="first-audit-examples-")
        self.root = Path(self.temporary.name)
        binary = self.root / "bin"
        binary.mkdir()
        self.cli = binary / "skills-audit"
        # Use the same public module entrypoint, with an isolated executable shim.
        self.cli.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable)
                            + ' -m skills_auditor "$@"\n', encoding="utf-8")
        self.cli.chmod(0o700)
        self.env = {**os.environ, "PATH": str(binary) + os.pathsep + os.environ.get("PATH", ""),
                    "PYTHONPATH": str(ROOT), "HOME": str(self.root),
                    "SKILLS_AUDITOR_LOG_DIR": str(self.root / "no-capture")}

    def tearDown(self):
        self.temporary.cleanup()

    def test_demo_runs_real_audit_and_cleans_its_fixture(self):
        result = subprocess.run([sys.executable, str(HERE / "demo.py")], env=self.env,
                                cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("demo-skill", result.stdout)
        self.assertIn("No report was sent", result.stdout)
        self.assertFalse((self.root / "no-capture").exists())

    def test_actual_audit_reports_metadata_findings_without_modifying_skill(self):
        skills = self.root / "my actual skills"
        skill = skills / "broken-skill" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        original = "# Deliberately missing metadata\n"
        skill.write_text(original, encoding="utf-8")
        result = subprocess.run(["sh", str(HERE / "actual-audit.sh")], env=self.env,
                                input=str(skills) + "\n", cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 5, result.stdout + result.stderr)
        self.assertIn("missing_frontmatter", result.stdout)
        self.assertEqual(skill.read_text(), original)
        self.assertEqual(list(skills.rglob("*")), [skill.parent, skill])

    def test_invalid_or_missing_directory_is_not_an_audit(self):
        for value in ("", "relative/path", str(self.root / "missing")):
            result = subprocess.run(["sh", str(HERE / "actual-audit.sh")], env=self.env,
                                    input=value + "\n", cwd=self.root, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("no audit was run", result.stderr)
            self.assertNotIn("metadata:", result.stdout)

    def test_empty_existing_directory_does_not_claim_actual_audit_completion(self):
        skills = self.root / "empty-skills"
        skills.mkdir()
        result = subprocess.run(["sh", str(HERE / "actual-audit.sh")], env=self.env,
                                input=str(skills) + "\n", cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("An empty or wrong directory", result.stdout)
        self.assertEqual(list(skills.iterdir()), [])

    def test_example_does_not_repeat_the_voluntary_reporting_prompt(self):
        manifest = json.loads((HERE / "variants.json").read_text())
        self.assertNotIn("report completion", manifest["example"]["explanation_after"].lower())
        script = (HERE / manifest["example"]["adds"]).read_text()
        self.assertNotIn("before reporting completion", script.lower())

    def test_manifest_keeps_public_assignment_off_and_references_actual_example(self):
        manifest = json.loads((HERE / "variants.json").read_text())
        self.assertFalse(manifest["public_assignment_enabled"])
        self.assertEqual(manifest["example"]["adds"], "actual-audit.sh")
        self.assertEqual(manifest["status"], "offline_preparation_only")


if __name__ == "__main__":
    unittest.main()

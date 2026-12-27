"""Smoke tests for an installed skills-auditor wheel.

These tests deliberately do not import ``skills_auditor`` from the test process.
The artifact runner supplies paths to a clean virtual environment so every probe
crosses the installed distribution boundary.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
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

    def test_branded_and_legacy_entrypoints_share_installed_contract(self) -> None:
        branded = CLI.with_name("skilltrace.exe" if CLI.suffix == ".exe" else "skilltrace")
        self.assertTrue(branded.is_file(), "published wheel must install the branded CLI")
        version = self.run_process(str(branded), "--version")
        self.assertEqual((version.returncode, version.stderr, version.stdout.strip()),
                         (0, "", f"skilltrace {EXPECTED_VERSION}"))
        for args in (("feature-flags", "status"), ("workspace", "--help"), ("lifecycle", "--help")):
            with self.subTest(args=args):
                old = self.run_process(str(CLI), *args)
                new = self.run_process(str(branded), *args)
                self.assertEqual((old.returncode, old.stderr), (0, ""))
                self.assertEqual((new.returncode, new.stderr), (0, ""))
                if args[-1] == "--help":
                    self.assertEqual(new.stdout.replace("skilltrace", "skills-audit").split(), old.stdout.split())
                else:
                    self.assertEqual(json.loads(new.stdout), json.loads(old.stdout))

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

    def test_claude_project_inventory_shipped_hook_from_installed_wheel(self) -> None:
        # This is the shipped native hook command, exercised outside the source
        # checkout with the artifact interpreter on PATH; not Claude dispatch.
        marketplace = json.loads((PROJECT_ROOT / ".claude-plugin/marketplace.json").read_text())
        entry = next(p for p in marketplace["plugins"] if p["name"] == "skill-trace")
        plugin = PROJECT_ROOT / entry["source"]
        manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(manifest["name"], "skill-trace")
        hook = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(hook["type"], "command")
        self.assertTrue((plugin / "skills/skill-trace/SKILL.md").is_file())
        command = shlex.split(hook["command"])
        with tempfile.TemporaryDirectory() as base:
            base = Path(base)
            parent = base / "parent"
            child = parent / "module space;literal"
            for scope, label in ((parent, "parent-review"), (child, "child-review")):
                for name in ("one", "two"):
                    path = scope / ".claude/skills" / name / "SKILL.md"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("---\nname: " + label + "\n---\nPRIVATE_BODY\n")
            def state():
                return [(str(x.relative_to(base)), hashlib.sha256(x.read_bytes()).hexdigest())
                        for x in sorted(base.rglob("*")) if x.is_file()]
            before = state()
            env = dict(os.environ, PATH=str(CLI.parent) + os.pathsep + os.environ["PATH"],
                       SKILLTRACE_PLUGIN="1", SKILLS_AUDITOR_SKILL_TRACE="0",
                       SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(base/"capture.json"))
            event = {"hook_event_name": "UserPromptSubmit", "cwd": str(child),
                     "prompt": "看看这个项目里有没有同名技能"}
            result = subprocess.run(command, input=json.dumps(event), cwd=parent,
                                    env=env, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertNotIn(str(child), context)
            self.assertNotIn(event["prompt"], context)
            audit_command = shlex.split(context.splitlines()[1])
            self.assertEqual(Path(audit_command[0]).parent.resolve(), CLI.parent.resolve())
            audited = subprocess.run(audit_command, cwd=parent, env=env, text=True,
                                     capture_output=True, timeout=30)
            self.assertEqual(audited.returncode, 0, audited.stderr)
            payload = json.loads(audited.stdout)
            self.assertEqual(payload["project"], str(child.resolve()))
            self.assertEqual(payload["scanned_roots"], [".claude/skills"])
            self.assertEqual(payload["skill_count"], 2)
            self.assertEqual(payload["duplicates"], {"child-review": [".claude/skills/one/SKILL.md", ".claude/skills/two/SKILL.md"]})
            self.assertNotIn("parent-review", audited.stdout)
            self.assertNotIn("PRIVATE_BODY", audited.stdout)
            # Explicit native Skill manual's command is the same read-only scope.
            direct = subprocess.run([audit_command[0], "-I", "-B", "-m", "skills_auditor.claude_project_prompt",
                                     "--audit-project", "."], cwd=child, env=env, text=True,
                                    capture_output=True, timeout=30)
            self.assertEqual((direct.returncode, json.loads(direct.stdout)), (0, payload))
            for prompt, product in (("刚才读取了哪些技能？", "1"), (event["prompt"], "0")):
                with self.subTest(prompt=prompt, product=product):
                    negative = subprocess.run(command, input=json.dumps(dict(event, prompt=prompt)),
                        cwd=parent, env=dict(env, SKILLTRACE_PLUGIN=product),
                        text=True, capture_output=True, timeout=30)
                    self.assertEqual((negative.returncode, negative.stdout, negative.stderr), (0, "", ""))
            self.assertEqual(state(), before)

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

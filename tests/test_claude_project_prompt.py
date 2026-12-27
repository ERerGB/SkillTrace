"""Deterministic scope/route controls for the Claude #63 candidate."""
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor import claude_project_prompt as route


def skill(root, name, text):
    p = root / name / "SKILL.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("---\nname: " + text + "\ndescription: fixture\n---\nPRIVATE_BODY\n", encoding="utf-8")
    return p


class ClaudeProjectPromptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name) / "parent"
        self.child = self.parent / "module space;literal"
        self.child.mkdir(parents=True)
        for scope, duplicate in [(self.parent, "parent-review"), (self.child, "child-review")]:
            for name in ("one", "two"):
                skill(scope / ".claude/skills", name, duplicate)

    def event(self, prompt):
        return {"hook_event_name": "UserPromptSubmit", "cwd": str(self.child), "prompt": prompt}

    def test_hook_bound_exact_directory_and_only_standalone_questions(self):
        with patch.dict(os.environ, {"SKILLTRACE_PLUGIN":"1"}):
            for text in ("看看这个项目里有没有同名技能", "那这个项目里有没有同名技能？",
                         "帮我查查当前目录下有没有名字重复的技能。",
                         "帮我看看项目里的技能有没有重名的。",
                         "Does this project have duplicate skill names?",
                         "Are there any duplicate skill names in the current directory?"):
                with self.subTest(prompt=text):
                    output = route.prompt_context(self.event(text))
                    context = output["hookSpecificOutput"]["additionalContext"]
                    self.assertNotIn(str(self.child), context)
                    self.assertNotIn(text, context)
                    self.assertIn("sole source for the final answer", context)
                    self.assertIn("Never name excluded Skills", context)
                    command = context.splitlines()[1]
                    parts = shlex.split(command)
                    self.assertEqual(parts[-2], "--audit-project-token")
                    self.assertEqual(route._decode_project_token(parts[-1]), self.child.resolve())
            for text in ("刚才读取了哪些技能？", "看看父项目里有没有同名技能", "2+10",
                         "解释一下“看看这个项目里有没有同名技能”是什么意思",
                         "看看这个项目里有没有同名技能，然后修改它们",
                         "/skill-trace:skill-trace 看看这个项目里有没有同名技能", None):
                with self.subTest(prompt=text):
                    self.assertIsNone(route.prompt_context(self.event(text)))
            self.assertIsNone(route.prompt_context(dict(self.event("看看这个项目里有没有同名技能"), hook_event_name="SessionStart")))

    def test_invalid_scope_and_feature_disabled(self):
        for value in ("0", "unknown"):
            with patch.dict(os.environ, {"SKILLTRACE_PLUGIN": value}):
                self.assertIsNone(route.prompt_context(self.event("看看这个项目里有没有同名技能")))
                self.assertEqual(route.main([]), 0)
        with patch.dict(os.environ, {"SKILLTRACE_PLUGIN":"1"}):
            for cwd in (None, "relative", str(self.child / "nonexistent")):
                context = route.prompt_context(dict(self.event("看看这个项目里有没有同名技能"), cwd=cwd))["hookSpecificOutput"]["additionalContext"]
                self.assertIn("incomplete", context)
                self.assertNotIn("--audit-project-token", context)
            for invalid in ("!!!", route._project_token(Path("relative"))):
                with self.assertRaises(ValueError):
                    route._decode_project_token(invalid)

    def test_current_scope_distinct_and_empty_inventory(self):
        root = self.child / ".claude/skills"
        skill(self.child / ".cursor/skills", "other", "cursor-only")
        skill(self.child / ".claude/skills/.hidden", "other", "ignored")
        result = route.project_audit(self.child)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["project"], str(self.child.resolve()))
        self.assertEqual(result["scanned_roots"], [".claude/skills"])
        self.assertEqual(result["skill_count"], 2)
        self.assertEqual(result["duplicates"], {"child-review": [".claude/skills/one/SKILL.md", ".claude/skills/two/SKILL.md"]})
        self.assertNotIn("parent-review", json.dumps(result))
        self.assertNotIn("PRIVATE_BODY", json.dumps(result))
        empty = self.child / "empty"
        empty.mkdir()
        result = route.project_audit(empty)
        self.assertEqual((result["status"], result["scanned_roots"], result["skill_count"]), ("ok", [], 0))
        skill(empty / ".claude/skills", "unique", "unique")
        result = route.project_audit(empty)
        self.assertEqual((result["status"], result["duplicates"], result["skill_count"]), ("ok", {}, 1))

    def test_escaped_links_are_incomplete_and_not_counted(self):
        root = self.child / ".claude/skills"
        try:
            (root / "parent-route").symlink_to(self.parent / ".claude/skills", target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unsupported")
        result = route.project_audit(self.child)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["skill_count"], 2)
        self.assertEqual(result["errors"], [{"path": ".claude/skills/parent-route", "code": "invalid_or_out_of_scope_entry"}])
        self.assertNotIn("parent-review", json.dumps(result))
        other = self.child / "other"
        other.mkdir()
        (other / ".claude").symlink_to(self.parent / ".claude", target_is_directory=True)
        result = route.project_audit(other)
        self.assertEqual((result["status"], result["skill_count"], result["scanned_roots"]), ("incomplete", 0, []))

    def test_project_own_alias_deduplicates_resolved_file(self):
        root = self.child / ".claude/skills"
        try:
            (root / "alias").symlink_to(root / "one", target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unsupported")
        result = route.project_audit(self.child)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["skill_count"], 2)

    def test_project_or_install_root_alias_does_not_broaden_scope(self):
        root = self.child / ".claude/skills"
        try:
            (root / "whole-project").symlink_to(self.child, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unsupported")
        result = route.project_audit(self.child)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["skill_count"], 2)
        self.assertEqual(result["errors"][0]["path"], ".claude/skills/whole-project")
        other = self.child / "other"
        (other / ".claude").mkdir(parents=True)
        (other / ".claude/skills").symlink_to(other, target_is_directory=True)
        result = route.project_audit(other)
        self.assertEqual((result["status"], result["scanned_roots"], result["skill_count"]),
                         ("incomplete", [], 0))

    def test_invalid_frontmatter_does_not_fall_back_to_body_or_directory(self):
        root = self.child / ".claude/skills"
        invalid = root / "bad" / "SKILL.md"
        invalid.parent.mkdir()
        invalid.write_text("body name: child-review\n", encoding="utf-8")
        result = route.project_audit(self.child)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["skill_count"], 2)

    def test_explicit_cli_and_fail_closed_invalid_token(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(route.main(["--audit-project", str(self.child)]), 0)
        self.assertEqual(json.loads(out.getvalue())["skill_count"], 2)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(route.main(["--audit-project-token", "!"]), 2)
        self.assertEqual(json.loads(out.getvalue())["status"], "incomplete")

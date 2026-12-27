"""Regression for issue #4: root directory aliases remain usable."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import os
import json
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.cli import (
    DedupAction, apply_route, main, print_audit, print_route_plan, route_pipeline, scan_skills,
)
from skills_auditor.route_links import RouteLinkError


def skill(path, name, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\n---\n{text}\n", encoding="utf-8")


class RouteRootLinksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "skills"
        self.selected = self.root / "pack/.agents/skills/review/SKILL.md"
        self.legacy = self.root / "pack/legacy/SKILL.md"
        skill(self.selected, "review", "selected codex version")
        skill(self.legacy, "review", "legacy version")
        self.alias = self.root / "root-legacy"
        self.alias.symlink_to("pack/legacy", target_is_directory=True)
        self.extra = self.root / "unrelated"
        self.extra.symlink_to("pack/other", target_is_directory=True)
        skill(self.root / "pack/other/SKILL.md", "other", "untouched")
        self.unrelated_inode = self.extra.lstat().st_ino

    def plan(self, strategy="archive"):
        return route_pipeline(self.root, "codex", strategy, self.base / "traces")

    def test_dry_run_then_archive_pins_exact_selected_entry(self):
        trace, actions = self.plan()
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]._root_link_plan.links[0].path, self.alias)
        self.assertIs(type(actions[0]), DedupAction)
        self.assertNotIn("_root_link_plan", json.loads(json.dumps(asdict(actions[0]))))
        self.assertTrue(self.legacy.is_file())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")
        out = StringIO()
        with redirect_stdout(out):
            print_route_plan(trace, actions, False)
        self.assertIn("root Skill symlink:", out.getvalue())
        self.assertIn(str(self.selected.parent), out.getvalue())
        self.assertEqual(apply_route(actions, self.root), 1)
        self.assertEqual((self.alias / "SKILL.md").read_bytes(), self.selected.read_bytes())
        self.assertFalse(self.legacy.exists())
        backups = list(self.legacy.parent.glob("SKILL.md.archived-*"))
        self.assertEqual(len(backups), 1)
        self.assertIn("legacy version", backups[0].read_text())
        self.assertEqual(os.readlink(self.extra), "pack/other")
        self.assertEqual(self.extra.lstat().st_ino, self.unrelated_inode)
        self.assertTrue(next(s for s in scan_skills(self.root) if s.name == self.alias.name).has_skill_md)
        self.assertFalse(self.plan()[1])

    def test_delete_preserves_root_alias_and_unrelated(self):
        _, actions = self.plan("delete")
        self.assertEqual(apply_route(actions, self.root), 1)
        self.assertTrue((self.alias / "SKILL.md").is_file())
        self.assertEqual(self.alias.resolve(), self.selected.parent.resolve())
        self.assertFalse(self.legacy.exists())
        self.assertEqual(self.extra.lstat().st_ino, self.unrelated_inode)

    def test_keep_does_not_repoint(self):
        _, actions = self.plan("keep")
        self.assertEqual(apply_route(actions, self.root), 0)
        self.assertEqual(os.readlink(self.alias), "pack/legacy")
        self.assertTrue(self.legacy.is_file())

    def test_added_alias_or_selected_byte_change_refuses_without_writes(self):
        _, actions = self.plan()
        second = self.root / "second-alias"
        second.symlink_to("pack/legacy", target_is_directory=True)
        with self.assertRaises(RouteLinkError):
            apply_route(actions, self.root)
        self.assertTrue(self.legacy.is_file())
        second.unlink()
        self.selected.write_text("changed")
        with self.assertRaises(RouteLinkError):
            apply_route(actions, self.root)
        self.assertTrue(self.legacy.is_file())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")

    def test_legacy_direct_action_must_not_bypass_alias_review(self):
        action = DedupAction("pack", "review", str(self.selected), str(self.legacy), "archive", "legacy caller")
        with self.assertRaises(RouteLinkError):
            apply_route([action], self.root)
        self.assertTrue(self.legacy.is_file())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")

    def test_archive_failure_restores_old_alias(self):
        _, actions = self.plan()
        with patch("pathlib.Path.rename", side_effect=OSError("fixture archive failed")):
            with self.assertRaises(OSError):
                apply_route(actions, self.root)
        self.assertEqual(os.readlink(self.alias), "pack/legacy")
        self.assertTrue((self.alias / "SKILL.md").is_file())
        self.assertFalse(list(self.root.glob(".route-link-*")))

    def test_multiple_direct_aliases_and_chain(self):
        another = self.root / "root-second"
        another.symlink_to("root-legacy", target_is_directory=True)
        third = self.root / "root-third"
        third.symlink_to(self.legacy.parent, target_is_directory=True)
        _, actions = self.plan()
        self.assertEqual(len(actions[0]._root_link_plan.links), 3)
        self.assertEqual(apply_route(actions, self.root), 1)
        for link in (self.alias, another, third):
            self.assertEqual((link / "SKILL.md").read_bytes(), self.selected.read_bytes())

    def test_lexical_duplicate_path_does_not_archive_selected(self):
        from skills_auditor.route_links import root_link_plan
        action = DedupAction("pack", "review", str(self.selected), str(self.alias / "SKILL.md"), "archive", "fixture")
        action._root_link_plan = root_link_plan(action, self.root)
        self.assertEqual(apply_route([action], self.root), 1)
        self.assertEqual((self.alias / "SKILL.md").read_bytes(), self.selected.read_bytes())
        self.assertFalse(self.legacy.exists())

    def test_existing_inactive_alias_is_reported_without_mutation(self):
        self.legacy.rename(self.legacy.with_name("SKILL.md.archived-fixture"))
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            print_audit(scan_skills(self.root))
        self.assertIn("ROOT LINK: root-legacy has no direct active SKILL.md", err.getvalue())
        self.assertIn('"has_skill_md": false', out.getvalue())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")

    def test_other_explicit_root_refuses_before_archive(self):
        other = self.base / "other-root"
        other.mkdir()
        (other / "alias").symlink_to(self.legacy.parent, target_is_directory=True)
        argv = ["skills-audit", "route", "--platform", "codex", "--skills-dir", str(self.root),
                "--skills-dir", str(other), "--strategy", "archive", "--trace-dir",
                str(self.base / "traces"), "--apply"]
        err = StringIO()
        with patch("sys.argv", argv), redirect_stdout(StringIO()), redirect_stderr(err):
            self.assertEqual(main(), 3)
        self.assertIn("another supplied root", err.getvalue())
        self.assertTrue(self.legacy.is_file())
        self.assertTrue((other / "alias/SKILL.md").is_file())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")

    def test_cross_pack_refuses_instead_of_destructive_repoint(self):
        selected = self.root / "separate-pack/.agents/skills/review/SKILL.md"
        skill(selected, "review", "other pack")
        self.selected.unlink()
        from skills_auditor.route_links import root_link_plan
        action = DedupAction("pack", "review", str(selected), str(self.legacy), "archive", "fixture")
        action._root_link_plan = root_link_plan(action, self.root)
        self.assertIsNotNone(action._root_link_plan.blocker)
        with self.assertRaises(RouteLinkError):
            apply_route([action], self.root)
        self.assertTrue(self.legacy.is_file())
        self.assertEqual(os.readlink(self.alias), "pack/legacy")


if __name__ == "__main__":
    unittest.main()

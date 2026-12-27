"""Issue #4 against the installed wheel's actual public console entry."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI = os.environ["SKILLS_AUDITOR_CLI"]


class InstalledRouteRootLinksTest(unittest.TestCase):
    def test_archive_preserves_root_install_entry_and_unrelated_skill(self):
        with tempfile.TemporaryDirectory(prefix="skilltrace-route-root-") as temp:
            root = Path(temp).resolve()
            home = root / "home"
            home.mkdir()
            skills = root / "skills"
            selected = skills / "pack/.agents/skills/review/SKILL.md"
            legacy = skills / "pack/legacy/SKILL.md"
            unrelated = skills / "other/SKILL.md"
            for file, name, content in (
                (selected, "review", "selected codex content"),
                (legacy, "review", "original legacy content"),
                (unrelated, "other", "preserved"),
            ):
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(f"---\nname: {name}\ndescription: route fixture\n---\n{content}\n")
            alias = skills / "root-legacy"
            alias.symlink_to("pack/legacy", target_is_directory=True)
            env = dict(os.environ, HOME=str(home))
            env["SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES"] = "1"
            route = ["route", "--platform", "codex", "--skills-dir", str(skills),
                     "--trace-dir", str(root / "traces"), "--strategy", "archive"]
            def cli(*args):
                result = subprocess.run([CLI, *args], cwd=root, env=env, text=True,
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout
            preview = cli(*route)
            self.assertIn("root Skill symlink:", preview)
            self.assertEqual(os.readlink(alias), "pack/legacy")
            self.assertIn("original legacy", legacy.read_text())
            applied = cli(*route, "--apply")
            self.assertIn("Applied: 1 action(s)", applied)
            self.assertFalse(legacy.exists())
            self.assertEqual((alias / "SKILL.md").read_bytes(), selected.read_bytes())
            backups = list(legacy.parent.glob("SKILL.md.archived-*"))
            self.assertEqual(len(backups), 1)
            self.assertIn("original legacy", backups[0].read_text())
            self.assertIn("preserved", unrelated.read_text())
            self.assertIn("root-legacy\tsymlink\tok\ttrue", cli("audit", "--skills-dir", str(skills)))
            self.assertIn("no duplicate names found", cli(*route))


if __name__ == "__main__":
    unittest.main()

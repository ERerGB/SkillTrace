import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from released import check, check_metadata, sample


class ReleasedBenchmarkTests(unittest.TestCase):
    def test_sampling_covers_small_strata_before_repeating_common_ones(self):
        entries = {"a/SKILL.md": set(), "b/SKILL.md": set(), "c/SKILL.md": {"scripts"},
                   ".agents/skills/d/SKILL.md": set()}
        self.assertEqual(sample(entries, 3), [".agents/skills/d/SKILL.md", "c/SKILL.md", "a/SKILL.md"])
        self.assertEqual(sample(entries), sample(dict(reversed(list(entries.items())))))

    @patch("released.subprocess.run")
    def test_expected_frontmatter_rejection_is_separate_from_a_crash(self, run):
        run.return_value = subprocess.CompletedProcess([], 2, "", "Cannot inspect protocol document: invalid")
        self.assertEqual(check("cli", Path("SKILL.md"), "skill", ""), {"status": "rejected_input"})
        run.return_value = subprocess.CompletedProcess([], 1, "", "Traceback")
        with self.assertRaises(subprocess.CalledProcessError):
            check("cli", Path("SKILL.md"), "skill", "")

    @patch("released.subprocess.run")
    def test_metadata_exit_status_must_match_reported_findings(self, run):
        doc = Path("/sample/SKILL.md")
        report = {"platform": "codex", "skills_dir": "/sample",
                  "findings": [{"code": "missing_name", "skill_md_path": str(doc)}]}
        output = "metadata check\njson:\n" + json.dumps(report)
        run.return_value = subprocess.CompletedProcess([], 5, output, "")
        self.assertEqual(check_metadata("cli", doc), {
            "status": "metadata_findings", "findings": {"missing_name": 1}})
        run.return_value = subprocess.CompletedProcess([], 0, output, "")
        with self.assertRaisesRegex(ValueError, "metadata audit"):
            check_metadata("cli", doc)

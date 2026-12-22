import json
import unittest
from copy import deepcopy
from datetime import datetime, timedelta

from collect import HERE, LICENSES, load_pins
from rubric import inventory, rank


class RubricTests(unittest.TestCase):
    def setUp(self):
        snapshot = json.loads((HERE / "initial-ranking.json").read_text())
        self.now = datetime.fromisoformat(snapshot["observed_at"])
        self.rows = snapshot["rows"]

    def test_replay_all_scores_and_five_reviewed_pins(self):
        rows = rank(deepcopy(self.rows), self.now, LICENSES)
        self.assertEqual(rows, self.rows)
        eligible = [r for r in rows if not r["excluded"]]
        self.assertEqual(len(eligible), 8)
        self.assertEqual([(r["repository"], r["commit"]) for r in eligible[:5]],
                         [(r["repository"], r["commit"]) for r in load_pins()])

    def test_hard_gates_override_a_high_score_and_accept_boundaries(self):
        row = deepcopy(self.rows[0])
        facts = row["evidence"]
        facts.update(stars=1000, committed=(self.now - timedelta(days=90)).isoformat())
        self.assertFalse(rank([row], self.now, LICENSES)[0]["excluded"])
        facts.update(stars=999, committed=(self.now - timedelta(days=91)).isoformat())
        self.assertEqual(rank([row], self.now, LICENSES)[0]["excluded"], ["stars", "activity"])

    def test_inventory_ignores_copies_examples_empty_files_and_symlinks(self):
        paths = [("tests/fixtures/a", "a"), ("examples/b", "b"), (".cursor/skills/c", "c"),
                 ("skills/c", "c"), ("empty", "e"), ("alias", "s")]
        files = [dict(type="blob", mode="120000" if name == "alias" else "100644",
                      sha=sha, size=0 if name == "empty" else 1, path=name + "/SKILL.md")
                 for name, sha in paths]
        files.append(dict(type="blob", mode="100755", path="skills/c/scripts/run"))
        _, entries = inventory({"tree": files, "truncated": False})
        self.assertEqual(entries, {"skills/c/SKILL.md": {"scripts"}})

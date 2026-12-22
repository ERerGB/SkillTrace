import unittest

from collect import structure


class CollectionShapeTests(unittest.TestCase):
    def test_counts_entries_and_only_their_own_resources(self):
        paths = [("SKILL.md", "100644"), ("assets/example.png", "100644"),
                 ("family/tool/SKILL.md", "100644"), ("family/tool/scripts/run", "100755"),
                 ("family/guide/SKILL.md", "100644"), ("family/scripts/helper", "100755"),
                 ("alias/SKILL.md", "120000"), (".claude-plugin/marketplace.json", "100644")]
        tree = [{"path": path, "mode": mode, "type": "blob"} for path, mode in paths]
        self.assertEqual(structure({"tree": tree, "truncated": False}), {
            "skill_entries": 3, "entries_with_resources": 2,
            "descriptor_paths": [".claude-plugin/marketplace.json"]})

    def test_truncated_tree_cannot_supply_a_baseline(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            structure({"truncated": True, "tree": []})

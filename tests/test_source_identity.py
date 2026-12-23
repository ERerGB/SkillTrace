"""Source identity candidates never authorize a native installation."""
import io
import json
import subprocess
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path

from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace.cli import main
from skills_auditor.workspace.common import PREFIX, declaration
from skills_auditor.workspace.source_identity import source_index


class SourceIdentityTests(unittest.TestCase):
    repository = "https://github.com/Example/Skills"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        self.canon = "skills/learn/hint"
        self.modular = "plugins/edu/skills/hint"
        self.complete = "plugins/all/skills/hint"
        self.unrelated = "other/hint"
        for path in (self.canon, self.modular, self.complete, self.unrelated):
            self.write(path + "/SKILL.md", "---\nname: hint\ndescription: Teach\n---\nBody")
        self.write(self.modular + "/references/example.md", "Generated reference")
        self.write("plugins/edu/.claude-plugin/plugin.json", "{}")
        self.write("plugins/all/.codex-plugin/plugin.json", "{}")
        self.write("scripts/build.py", "# evidence, never run")
        self.write("plugins/suite/skills/router/SKILL.md", "---\nname: router\n---\nReference")
        self.write("plugins/suite/.claude-plugin/plugin.json", "{}")
        self.write("plugins/suite/skills/router/references/hint.md", "Materialized hint")
        self.write("plugins/suite/skills/router/references/hint/example.md", "Companion resource")
        self.write("dist/ignored/SKILL.md", "---\nname: ignored\n---")
        self.write("broken/SKILL.md", "no frontmatter")
        self.write("dup/SKILL.md", "---\nname: first\nname: second\n---")
        self.write("case/SKILL.md", "---\nname: Hint\n---")
        (self.repo / "link").mkdir()
        (self.repo / "link/SKILL.md").symlink_to("../" + self.canon + "/SKILL.md")
        self.commit = self.save()
        self.existing = str(uuid.uuid4())
        self.review = {"schema_version": PREFIX + "source-identity-review/v1",
                       "repository": self.repository, "commit": self.commit,
                       "relations": {p: {"canonical_path": self.canon, "evidence_path": "scripts/build.py",
                                         "reason": "Reviewed generator"} for p in (self.modular, self.complete)},
                       "skill_ids": {self.canon: self.existing}}

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def write(self, path, text):
        p = self.repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def save(self):
        self.git("add", ".")
        self.git("commit", "-qm", "source")
        return self.git("rev-parse", "HEAD")

    def index(self, review=None, select=(), commit=None, repo=None):
        value = source_index(self.repo, repo or self.repository, commit or self.commit, review, select)
        return value, {e["path"]: e for e in value["entries"]}

    def test_names_and_bytes_do_not_merge_without_review(self):
        value, rows = self.index()
        self.assertEqual(value["repository"], self.repository.lower())
        self.assertEqual(rows[self.canon]["git_tree_oid"], rows[self.complete]["git_tree_oid"])
        self.assertNotEqual(rows[self.canon]["skill_id"], rows[self.complete]["skill_id"])
        self.assertNotEqual(rows[self.canon]["skill_id"], rows[self.unrelated]["skill_id"])
        self.assertEqual(rows[self.modular]["plugin_root"], "plugins/edu")
        self.assertIsNone(rows[self.canon]["plugin_root"])
        self.assertNotIn("dist/ignored", rows)
        self.assertEqual(value["summary"]["unresolved_manifests"], 3)
        self.assertEqual(rows["broken"]["manifest_issue"], "missing_frontmatter")
        self.assertEqual(rows["dup"]["manifest_issue"], "duplicate_frontmatter_key")
        self.assertEqual(rows["link"]["manifest_issue"], "non_regular_manifest")
        self.assertIsNone(rows["broken"]["skill_id"])
        self.assertEqual(value["summary"]["entries"], len(rows))
        self.assertEqual(next(c for c in value["alias_collisions"] if c["alias"] == "hint")["distinct_skill_ids"], 4)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.index()[0], value)

    def test_reviewed_identity_retains_package_shapes_and_existing_uuid(self):
        value, rows = self.index(self.review, [self.canon])
        for path in (self.canon, self.modular, self.complete):
            self.assertEqual(rows[path]["skill_id"], self.existing)
        self.assertEqual(rows[self.modular]["identity_status"], "reviewed_relation")
        self.assertTrue(rows[self.modular]["relation"]["evidence_blob_oid"])
        self.assertNotEqual(rows[self.modular]["artifact_id"], rows[self.complete]["artifact_id"])
        self.assertNotEqual(rows[self.modular]["git_tree_oid"], rows[self.canon]["git_tree_oid"])
        self.assertNotEqual(rows[self.unrelated]["skill_id"], self.existing)
        ids = value["declaration_skill_ids"]
        self.assertEqual(ids, {"hint": self.existing})
        declaration({"schema_version": PREFIX + "declaration/v1", "baseline": ["source"], "skill_ids": ids})
        self.assertEqual(self.index(self.review, [self.modular])[0]["selected_entries"]["hint"]["plugin_root"], "plugins/edu")

    def test_router_reference_links_to_same_identity_without_becoming_an_installable_skill(self):
        edge = {"router_path": "plugins/suite/skills/router", "canonical_path": self.canon,
                "reference_path": "plugins/suite/skills/router/references/hint.md",
                "resources_path": "plugins/suite/skills/router/references/hint",
                "evidence_path": "scripts/build.py", "reason": "Reviewed generated reference"}
        review = {**self.review, "references": [edge]}
        value, rows = self.index(review)
        link = value["reference_edges"][0]
        self.assertEqual(link["skill_id"], self.existing)
        self.assertEqual(link["router_skill_id"], rows[edge["router_path"]]["skill_id"])
        self.assertNotEqual(link["router_skill_id"], link["skill_id"])
        self.assertFalse(link["installable_entry"])
        self.assertTrue(link["resources_tree_oid"])
        for bad in ({**edge, "reference_path": self.canon + "/SKILL.md"},
                    {**edge, "resources_path": self.canon},
                    {**edge, "canonical_path": self.modular}):
            with self.assertRaises(LifecycleError):
                self.index({**review, "references": [bad]})
        with self.assertRaises(LifecycleError):
            self.index(review, [edge["reference_path"]])

    def test_update_changes_only_the_changed_artifact_revision(self):
        _, old = self.index(self.review)
        self.write(self.modular + "/references/example.md", "Changed")
        revision = self.save()
        new_review = {**self.review, "commit": revision}
        _, new = self.index(new_review, commit=revision)
        self.assertEqual(old[self.modular]["skill_id"], new[self.modular]["skill_id"])
        self.assertEqual(old[self.modular]["artifact_id"], new[self.modular]["artifact_id"])
        self.assertNotEqual(old[self.modular]["artifact_revision"], new[self.modular]["artifact_revision"])
        self.assertEqual(old[self.canon], new[self.canon])
        self.assertEqual(self.index(self.review)[1], old)
        # A checkout-only edit cannot alter the pinned index.
        self.write(self.canon + "/SKILL.md", "local edit")
        self.assertEqual(self.index(self.review)[1], old)

    def test_invalid_review_and_conflicting_selection_fail_closed(self):
        bad_reviews = [
            {**self.review, "commit": "0" * 40},
            {**self.review, "repository": "https://github.com/Other/Skills"},
            {**self.review, "relations": []},
            {**self.review, "relations": {self.modular: {"canonical_path": self.complete, "evidence_path": "scripts/build.py", "reason": "chain"},
                                           self.complete: self.review["relations"][self.complete]}},
            {**self.review, "relations": {self.modular: {"canonical_path": self.canon, "evidence_path": "missing", "reason": "bad"}}},
            {**self.review, "skill_ids": {self.modular: self.existing}},
            {**self.review, "skill_ids": {self.canon: self.existing, self.unrelated: self.existing}},
        ]
        for review in bad_reviews:
            with self.subTest(review=review), self.assertRaises(LifecycleError):
                self.index(review)
        for selected in ([self.canon, self.modular], [self.canon, self.unrelated],
                         [self.canon, "case"], ["hint"], ["broken"], ["link"]):
            with self.subTest(selection=selected), self.assertRaises(LifecycleError):
                self.index(self.review, selected)
        for repo in ("https://user@github.com/Example/Skills", "https://github.com/Example/Skills.git",
                     "https://github.com/../Skills"):
            with self.assertRaises(LifecycleError):
                self.index(repo=repo)
        for commit in ("HEAD", "0" * 40):
            with self.assertRaises(LifecycleError):
                self.index(commit=commit)

    def test_cli_is_read_only_and_emits_existing_declaration_mapping(self):
        review = self.root / "review.json"
        review.write_text(json.dumps(self.review))
        registry = self.root / "registry"
        args = ["--registry-root", str(registry), "identity", "index",
                "--root", str(self.repo), "--repository", self.repository, "--commit",
                self.commit, "--review", str(review), "--select", self.canon]
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(main(args), 0)
        self.assertEqual(json.loads(stream.getvalue())["declaration_skill_ids"], {"hint": self.existing})
        self.assertFalse(registry.exists())
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(main(args + ["--select", self.unrelated]), 3)
        self.assertEqual(json.loads(stream.getvalue())["code"], "source_identity_selection")
        self.assertFalse(registry.exists())

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.collection_detection import CollectionInputError
from skills_auditor.collection_graph import preview_git_graph
from skills_auditor.collection_handoff import prepare_git_handoff, preview_native_handoff
from skills_auditor.features import FeatureDisabledError
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace.service import WorkspaceService


class CollectionHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        for name in ("alpha", "beta", "optional"):
            folder = self.repo / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: fixture\n---\nRead task.\n")
            (folder / "reference.txt").write_text(name)
            (folder / "script.sh").write_text("#!/bin/sh\nexit 0\n")
            (folder / "script.sh").chmod(0o755)
        self.commit()
        env = patch.dict(os.environ, {"SKILLTRACE_COLLECTION": "1"})
        env.start()
        self.addCleanup(env.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args]).decode().strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        pin = self.git("rev-parse", "HEAD")
        self.manifest = {"schema_version": "skilltrace-collection-graph-input/v1", "sources": [
            {"repository": "https://github.com/example/skills", "local_repo": str(self.repo),
             "commit": pin, "entry": f"skills/{n}/SKILL.md"} for n in ("alpha", "beta", "optional")]}

    def review(self):
        report = preview_git_graph(self.manifest)
        keys = {v["pin"]["entry"].split("/")[1]: k for k, v in report["nodes"].items()}
        def edge(n, role, active):
            return {"source": keys["alpha"], "target": keys[n], "role": role, "active": active,
                    "evidence_path": "SKILL.md",
                    "evidence_sha256": report["nodes"][keys["alpha"]]["detection"]["documents"]["SKILL.md"]}
        return {"observation_sha256": report["observation_sha256"], "roots": [keys["alpha"]],
                "complete": list(report["nodes"]), "scopes": {
                    k: {"detection_sha256": r["detection"]["detection_sha256"], "decisions": {}}
                    for k, r in report["nodes"].items()},
                "relations": [edge("beta", "required", True), edge("optional", "optional", False)]}

    def managed(self, review=None):
        return prepare_git_handoff(self.manifest, review or self.review(), platforms=["codex", "claude-code"])

    def test_release_is_deterministic_and_uses_existing_delivery(self):
        review = self.review()
        handoff = self.managed(review)
        self.assertEqual(handoff, self.managed(review))
        self.assertNotIn(str(self.repo), json.dumps(handoff))
        self.assertEqual(handoff["receipt"]["authorization"], "separate_workspace_plan_required")
        self.assertEqual(len(handoff["release"]["sources"]), 1)
        package = next(iter(handoff["release"]["sources"].values()))
        self.assertEqual(set(package["entries"]), {"alpha", "beta"})
        self.assertEqual(len(package["files"]), 6)
        project = self.root / "project"
        project.mkdir()
        declaration = project / "skills-auditor.workspace.json"
        declaration.write_text(json.dumps(handoff["declaration"]))
        home = self.root / "home"
        home.mkdir()
        with patch("pathlib.Path.home", return_value=home):
            service = WorkspaceService(self.root / "controller")
            service.registry.put("environments", "local", {"provider": "local", "generation": "one",
                                                           "state_dir": str(self.root / "node")})
            service.register("project", "local", project, declaration)
            plan = service.plan(["project"], release=handoff["release"])
            self.assertEqual(plan["status"], "planned", plan)
            self.assertEqual(plan["release_id"], handoff["receipt"]["release_id"])
            self.assertFalse((project / ".agents/skills/alpha").exists())
            with self.assertRaises(LifecycleError):
                service.apply(plan, approve_plan_id="wrong")
            self.assertFalse((project / ".agents/skills/alpha").exists())
            self.assertEqual(service.apply(plan, approve_plan_id=plan["plan_id"])["status"], "completed")
            for host in (".agents", ".claude"):
                for alias in ("alpha", "beta"):
                    target = project / host / "skills" / alias
                    self.assertEqual((target / "reference.txt").read_bytes(), alias.encode())
                    self.assertTrue((target / "script.sh").stat().st_mode & 0o111)
                self.assertFalse((project / host / "skills/optional").exists())
            self.assertTrue(service.verify(["project"])["valid"])
            reverse = service.rollback(plan)
            self.assertEqual(service.apply(reverse, approve_plan_id=reverse["plan_id"])["status"], "completed")
            self.assertFalse((project / ".agents/skills/alpha").exists())
            self.assertFalse((project / ".claude/skills/beta").exists())

    def test_stale_incomplete_duplicate_and_off_fail_closed(self):
        review = self.review()
        bad = copy.deepcopy(review)
        bad["complete"].remove(bad["relations"][0]["target"])
        with self.assertRaises(CollectionInputError):
            self.managed(bad)
        with patch.dict(os.environ, {"SKILLTRACE_COLLECTION": "0"}):
            with self.assertRaises(FeatureDisabledError):
                self.managed(review)
            with self.assertRaises(FeatureDisabledError):
                preview_native_handoff(self.manifest, review, platform="codex")
        (self.repo / "skills/beta/SKILL.md").write_text("---\nname: alpha\ndescription: fixture\n---\nBody.\n")
        self.commit()
        with self.assertRaises(CollectionInputError):
            self.managed(review)
        with self.assertRaises(CollectionInputError):
            self.managed()

    def test_plugin_is_not_converted_and_native_copy_is_read_only(self):
        marker = self.repo / ".claude-plugin"
        marker.mkdir()
        (marker / "marketplace.json").write_text("{}")
        self.commit()
        review = self.review()
        with self.assertRaises(CollectionInputError):
            self.managed(review)
        initial = preview_native_handoff(self.manifest, review, platform="codex")
        self.assertEqual(initial["status"], "native_selection_prepared")
        self.assertEqual(set(initial["packages"]), {"alpha","beta"})
        project = self.root / "native"
        target = project / ".agents/skills"
        target.mkdir(parents=True)
        for name in ("alpha", "beta"):
            shutil.copytree(self.repo / "skills" / name, target / name)
        self.assertEqual(preview_native_handoff(self.manifest, review, platform="codex",
                                               project=project)["status"], "native_copy_verified")
        (target / "alpha/reference.txt").write_text("other")
        self.assertEqual(preview_native_handoff(self.manifest, review, platform="codex",
                                               project=project)["status"], "native_copy_mismatch")
        self.assertEqual((target / "alpha/reference.txt").read_text(), "other")
        (target / "alpha/reference.txt").write_text("alpha")
        (target / "alpha/unexpected.txt").write_text("extra")
        self.assertEqual(preview_native_handoff(self.manifest, review, platform="codex",
                                               project=project)["verification"]["alpha"], "file_inventory_mismatch")
        (target / "alpha/unexpected.txt").unlink()
        (target / "alpha/script.sh").chmod(0o644)
        self.assertEqual(preview_native_handoff(self.manifest, review, platform="codex",
                                               project=project)["verification"]["alpha"], "bytes_or_mode_mismatch")

    def test_unknown_payloads_and_extra_members_are_rejected(self):
        (self.repo / "skills/alpha/reference.txt").write_text("version https://git-lfs.github.com/spec/v1\n")
        self.commit()
        with self.assertRaises(CollectionInputError):
            self.managed()
        with self.assertRaises(CollectionInputError):
            preview_native_handoff(self.manifest, self.review(), platform="codex")

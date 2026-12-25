"""Exercise real migrations, additions and native conflicts without planning an exit."""
import hashlib
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

from skills_auditor.integration import IntegrationSpec, IntegrationTarget, apply_integration_plan, build_integration_plan
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.workspace import handoff
from tests.test_workspace_service import WorkspaceFixture


def image(root):
    """Include SQLite, receipts, user files, link identities and directory metadata."""
    def item(path):
        info = path.lstat()
        content = (os.readlink(path) if path.is_symlink() else
                   hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
        return info.st_ino, info.st_mode, info.st_ctime_ns, content
    return {str(p.relative_to(root)): item(p) for p in root.rglob("*")}


class ExitEligibility(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        self.project = self.repo / "project"
        self.project.mkdir(parents=True)
        (self.repo / ".git").mkdir()
        self.native = self.project / ".agents/skills"
        self.alpha = self.native / "alpha"
        self.beta = self.native / "beta"
        self.write_declaration(self.project, platforms=["codex"])
        self.service.register("mixed", "local", self.project, self.project / "skills-auditor.workspace.json")
        spec = IntegrationSpec(project_root=self.project, sources=(self.source / "skills",),
                               targets=(IntegrationTarget("codex", root=self.native),))
        self.proof, _ = apply_integration_plan(build_integration_plan(spec))
        first = self.service.plan(["mixed"], legacy_receipts={"local": [self.proof]})
        self.assertEqual(first["targets"][0]["plan"]["actions"][0]["action"], "migrate")
        self.assertEqual(self.apply(first)["status"], "completed")
        self.v1 = first["targets"][0]["plan"]["children"][0]["plan"]["version"]["version_id"]
        self.updated = self.root / "updated"
        shutil.copytree(self.source, self.updated)
        (self.updated / "helper").write_text("H2")
        self.registry.put("sources", "shared", dict(self.binding, root=str(self.updated)))
        self.write_declaration(self.two, platforms=["codex"])
        self.assertEqual(self.apply(self.service.plan(["mixed", "two"]))["status"], "completed")
        self.assertEqual(self.alpha.resolve(), (self.two / ".agents/skills/alpha").resolve())
        self.assertEqual((self.alpha / "../../helper").read_text(), "H2")
        (self.home / "trace-consent").write_text("keep")
        self.personal = self.native / "personal"
        self.personal.mkdir()
        (self.personal / "SKILL.md").write_text("---\nname: personal\ndescription: Mine\n---\nMy edit")

    def add_beta(self, *, manifest=False):
        source = self.root / "independent"
        (source / "skills/beta").mkdir(parents=True)
        (source / "skills/beta/SKILL.md").write_text("---\nname: beta\ndescription: Added\n---\n")
        (source / "helper").write_text("B")
        if manifest:
            dependency = ({"kind": "skill", "target": manifest} if isinstance(manifest, str)
                          else {"kind": "file", "target": "SKILL.md"})
            (source / "skills/beta/skills-auditor.dependencies.json").write_text(json.dumps({
                "schema_version": "skills-auditor-dependencies/v1", "dependencies": [
                    {"step": "Read", "required": True, **dependency}]}))
        self.registry.put("sources", "independent", dict(self.binding, root=str(source), entries={"beta": "skills/beta"}))
        self.write_declaration(self.project, baseline=["shared", "independent"], platforms=["codex"])
        addition = self.service.plan(["mixed"])
        self.assertEqual(self.apply(addition)["status"], "completed")
        self.assertEqual((self.beta / "../../helper").read_text(), "B")

    def inspect(self):
        before = image(self.root)
        with patch.object(Manager, "_build_plan", side_effect=AssertionError("Unexpected plan")), \
                patch.object(Manager, "verify", side_effect=AssertionError("Unexpected verification write")):
            report = self.service.leave_eligibility("mixed")
        self.assertEqual(image(self.root), before)
        self.assertFalse(report["executable"])
        self.assertFalse(report["combination"]["supported"])
        self.assertTrue(report["read_only"])
        self.assertFalse(any('"' + name + '"' in json.dumps(report)
                             for name in ("plan_id", "grant_id", "approved_plan_id", "steps", "child")))
        self.report = report
        return {r["name"]: r for r in report["entries"] if r["scope"] == "project"}

    def test_mixed_project_distinguishes_verified_choices_from_ownership(self):
        self.add_beta()
        (self.updated / "helper").write_text("H3")
        entries = self.inspect()
        self.assertEqual(set(entries), {"alpha", "beta", "personal"})
        a, b, c = (entries[k] for k in ("alpha", "beta", "personal"))
        self.assertEqual(a["kind"], "migrated")
        self.assertEqual(a["choices"], ["keep-current", "restore-original"])
        self.assertEqual(a["original"]["version_id"], self.v1)
        self.assertNotEqual(a["version_id"], self.v1)
        self.assertEqual(a["original"]["entry"], str(self.source / "skills/alpha"))
        self.assertEqual(a["original"]["status"], "verified")
        self.assertEqual(a["integration_receipt_id"], self.proof["receipt_id"])
        self.assertEqual(b["choices"], ["keep-current"])
        self.assertEqual(b["kind"], "standalone")
        self.assertNotIn("original", b)
        self.assertNotEqual(a["skill_id"], b["skill_id"])
        for row, path in ((a, self.alpha), (b, self.beta)):
            self.assertEqual(row["owner"], "managed")
            self.assertEqual(row["native_path"], str(path))
            self.assertEqual(row["resolved_entry"], str(path.resolve()))
            self.assertTrue(row["installation_id"] and row["version_id"] and row["receipt_id"])
        self.assertEqual(c["owner"], "unmanaged")
        self.assertEqual(c["choices"], ["leave-untouched"])
        self.assertNotIn("skill_id", c)
        self.assertEqual(a["shared_with"][0]["workspace"], "two")
        self.assertIn("shared_artifact", self.report["combination"]["constraints"])
        self.assertIn("mixed_writer_unsupported", self.report["combination"]["constraints"])
        before = image(self.root)
        with self.assertRaises(LifecycleError):
            self.service.apply(self.report, approve_plan_id="unrelated")
        with self.assertRaises(LifecycleError):
            self.service.handoff("mixed", "leave", choice="keep-current")
        self.assertEqual(before, image(self.root))

    def test_changed_or_missing_original_blocks_both_choices_for_only_that_entry(self):
        self.add_beta()
        (self.source / "helper").write_text("owner edit")
        for reason in ("changed", "missing"):
            entries = self.inspect()
            self.assertEqual(entries["alpha"]["original"]["status"], reason)
            self.assertEqual(entries["alpha"]["choices"], [])
            self.assertIn("original_" + reason, entries["alpha"]["reasons"])
            self.assertEqual(entries["beta"]["choices"], ["keep-current"])
            if reason == "changed":
                self.source.rename(self.root / "saved")

    def test_parent_shadow_is_a_conflict_outside_the_selection(self):
        self.add_beta()
        shadow = self.repo / ".agents/skills/other"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("---\nname: alpha\ndescription: Parent\n---\n")
        (self.repo / ".agents/skills/unrelated").mkdir()
        (self.repo / ".agents/skills/unrelated/SKILL.md").write_text("Personal")
        entries = self.inspect()
        self.assertIn("same_name", entries["alpha"]["reasons"])
        self.assertEqual(entries["alpha"]["choices"], [])
        self.assertEqual(entries["beta"]["choices"], ["keep-current"])
        external, = [e for e in self.report["entries"] if e["scope"] == "ancestor"]
        self.assertEqual(external["native_path"], str(shadow))
        self.assertEqual(external["choices"], ["leave-untouched"])

    def test_an_unrecognized_link_is_never_adopted_or_followed(self):
        self.add_beta()
        foreign = self.native / "foreign"
        foreign.symlink_to(self.source)
        self.beta.rename(self.root / "saved")
        self.beta.symlink_to(self.alpha.resolve())
        entries = self.inspect()
        self.assertEqual(entries["foreign"]["owner"], "unknown")
        self.assertEqual(entries["foreign"]["choices"], ["leave-untouched"])
        self.assertNotIn("resolved_entry", entries["foreign"])
        self.assertEqual(entries["beta"]["owner"], "unknown")
        self.assertIn("pointer_changed", entries["beta"]["reasons"])
        self.assertEqual(entries["beta"]["choices"], [])
        self.assertIn("same_path", self.report["combination"]["constraints"])

    def test_dependency_and_occupied_copy_destination_are_distinct(self):
        self.add_beta(manifest=True)
        rows = self.inspect()
        self.assertIn("dependency_review", rows["beta"]["reasons"])
        self.assertEqual(rows["beta"]["choices"], [])
        destination = self.project / ".agents" / ("native-" + rows["alpha"]["installation_id"])
        destination.mkdir()
        (destination / "owner").write_text("mine")
        a = self.inspect()["alpha"]
        self.assertEqual(a["choices"], ["restore-original"])
        self.assertIn("destination_occupied", a["reasons"])

    def test_pending_handoff_keeps_the_original_recovery_route(self):
        plan = self.service.handoff("mixed", "leave", choice="restore-original")

        def stop(label, tx):
            if label == "step:0:staged":
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            handoff.run(self.service, "mixed", "leave", plan=plan, approval=plan["plan_id"], checkpoint=stop)
        entries = self.inspect()
        self.assertEqual(entries["alpha"]["choices"], [])
        self.assertIn("handoff_incomplete", self.report["combination"]["constraints"])
        self.assertEqual(self.report["status"], "incomplete")
        self.assertTrue(self.service.recover(plan)["recovery"]["can_resume"])
        self.assertEqual(self.service.recover(plan, mode="resume", approve_plan_id=plan["plan_id"])["status"], "completed")
        self.assertEqual(self.inspect()["alpha"]["choices"], [])

    def test_local_alias_and_plugin_boundary_remain_outside_management(self):
        self.add_beta()
        alias = self.project / ".codex/skills/another"
        alias.mkdir(parents=True)
        (alias / "SKILL.md").write_text("---\nname: beta\ndescription: Local\n---\n")
        plugin = self.native / "plugin"
        (plugin / ".codex-plugin").mkdir(parents=True)
        (plugin / "skills/alpha").mkdir(parents=True)
        (plugin / "skills/alpha/SKILL.md").write_text("Not a separate project Skill")
        self.inspect()
        same = [r for r in self.report["entries"] if r["name"] == "beta"]
        self.assertEqual(len(same), 2)
        self.assertEqual([r["choices"] for r in same], [[], ["leave-untouched"]])
        boundary, = [r for r in self.report["entries"] if r["kind"] == "plugin"]
        self.assertEqual(boundary["choices"], ["leave-untouched"])
        self.assertEqual(len([r for r in self.report["entries"] if r["name"] == "alpha"]), 1)

    def test_shared_package_and_selection_drift_do_not_produce_individual_plans(self):
        beta = self.updated / "skills/beta"
        beta.mkdir()
        (beta / "SKILL.md").write_text("---\nname: beta\ndescription: Shared\n---\n")
        self.registry.put("sources", "shared", dict(self.binding, root=str(self.updated),
                          entries={"alpha": "skills/alpha", "beta": "skills/beta"}))
        self.assertEqual(self.apply(self.service.plan(["mixed"]))["status"], "completed")
        rows = self.inspect()
        for name in ("alpha", "beta"):
            self.assertIn("multi_entry_package", rows[name]["reasons"])
            self.assertEqual(rows[name]["choices"], [])
            self.assertTrue(rows[name]["shared_with"])
        self.registry.put("sources", "shared", dict(self.binding, root=str(self.updated)))
        self.inspect()
        self.assertIn("selection_unverified", self.report["combination"]["constraints"])

    def test_overlapping_registered_project_blocks_combined_ownership(self):
        self.add_beta()
        parent = self.repo
        self.write_declaration(parent, platforms=["codex"])
        self.service.register("parent", "local", parent, parent / "skills-auditor.workspace.json")
        entries = self.inspect()
        self.assertIn("overlapping_workspace", self.report["combination"]["constraints"])
        self.assertEqual(entries["alpha"]["choices"], [])
        self.assertEqual(entries["beta"]["choices"], [])

    def test_unknown_native_metadata_and_redirected_original_stay_unverified(self):
        self.add_beta()
        bad = self.native / "uncertain"
        bad.mkdir()
        (bad / "SKILL.md").symlink_to(self.source / "skills/alpha/SKILL.md")
        self.source.rename(self.root / "saved")
        self.source.symlink_to(self.root / "saved")
        entries = self.inspect()
        self.assertIn("original_redirected", entries["alpha"]["reasons"])
        self.assertEqual(entries["uncertain"]["owner"], "unknown")
        self.assertNotIn("skill_id", entries["uncertain"])
        self.assertEqual(entries["beta"]["choices"], ["keep-current"])

    def test_remote_binding_rejected_before_provider_or_plan(self):
        self.registry.put("environments", "local", dict(self.environment, provider="ssh", connection="offline"))
        before = image(self.root)
        with patch("skills_auditor.workspace.service.provider", side_effect=AssertionError("Unexpected transport")):
            with self.assertRaises(LifecycleError):
                self.service.leave_eligibility("mixed")
        self.assertEqual(image(self.root), before)

    def test_cli_review_cannot_write_a_plan_or_become_a_resume(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from skills_auditor.workspace.cli import main
        self.add_beta()
        before = image(self.root)
        command = ["--registry-root", str(self.registry.root), "--format", "text", "leave", "mixed", "--eligibility"]
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(command), 0)
        self.assertIn('project | "alpha" | managed | migrated | keep-current, restore-original', output.getvalue())
        self.assertIn('project | "personal" | unmanaged | native | leave-untouched', output.getvalue())
        for extra in (["--plan-out", str(self.root / "absent")], ["--keep-current"]):
            with redirect_stdout(StringIO()):
                self.assertNotEqual(main(command + extra), 0)
        report = self.service.leave_eligibility("mixed")
        with self.assertRaises(LifecycleError):
            self.service.recover(report, mode="resume", approve_plan_id="unknown")
        self.assertEqual(image(self.root), before)

    def test_a_declared_dependency_holds_both_entries(self):
        skill = self.inspect()["alpha"]["skill_id"]
        self.add_beta(manifest=skill)
        rows = self.inspect()
        edge, = self.report["combination"]["dependencies"]
        self.assertEqual(edge, {"from": "beta", "to": "alpha", "skill_id": skill, "required": True})
        for name in ("alpha", "beta"):
            self.assertEqual(rows[name]["choices"], [])
            self.assertIn("dependency_review", rows[name]["reasons"])

    def test_a_redirected_discovery_root_blocks_choices_without_following_it(self):
        (self.project / ".codex").symlink_to(self.source)
        self.assertIn("redirected_discovery_root", self.inspect()["alpha"]["reasons"])
        self.assertNotIn(str(self.source / "skills/alpha/SKILL.md"), json.dumps(self.report))

    def test_registry_change_during_inspection_is_rejected(self):
        original = self.registry.read()
        with patch.object(self.registry, "read", side_effect=[original, dict(original, revision=999)]):
            with self.assertRaises(LifecycleError) as changed:
                self.service.leave_eligibility("mixed")
        self.assertEqual(changed.exception.code, "workspace_stale")

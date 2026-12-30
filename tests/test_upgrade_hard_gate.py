"""Real upgrade boundaries: unrelated retained version/approval and duplicate owners."""
import json
import os
from unittest.mock import patch
from pathlib import Path

from skills_auditor.lifecycle.engine import Manager
from skills_auditor.lifecycle.common import LifecycleError
from tests.test_workspace_service import WorkspaceFixture
from tests import test_workspace_nested_packs


class FocusedUpgradeGate(WorkspaceFixture):
    def install_two(self):
        beta = self.source / "skills/beta"
        beta.mkdir()
        (beta / "SKILL.md").write_text("---\nname: beta\ndescription: fixture\n---\nB1\n")
        self.registry.put("sources", "shared", dict(self.binding, entries={"alpha": "skills/alpha", "beta": "skills/beta"}))
        self.write_declaration(self.one, platforms=["codex"])
        initial = self.service.plan(["one"])
        self.assertEqual(self.apply(initial)["status"], "completed")
        return initial

    def current(self, name):
        manager = Manager(self.root / "node/managed", create=False)
        try:
            return next(row["data"] for row in manager.repository.list("installation") if row["data"]["name"] == name)
        finally:
            manager.repository.close()

    def local_edit_beta(self):
        candidate = self.root / "beta-personal"
        candidate.mkdir()
        (candidate / "SKILL.md").write_text("---\nname: beta\ndescription: fixture\n---\nlocal user preference\n")
        manager = Manager(self.root / "node/managed")
        try:
            before = self.current("beta")
            change = manager.plan("update", installation_id=before["installation_id"], source=candidate, entrypoint=".")
            manager.apply(change, approve_plan_id=change["plan_id"])
        finally:
            manager.repository.close()
        return self.current("beta")

    def test_focused_update_preserves_independent_local_version_grant_and_inverse(self):
        self.install_two()
        beta = self.local_edit_beta()
        alpha = self.current("alpha")
        (self.source / "helper").write_text("H2")
        normal = self.service.plan(["one"])
        self.assertEqual(normal["summary"]["changes"], 2)
        focused = self.service.plan(["one"], focus_skills=["alpha"])
        self.assertEqual(focused["summary"], {"workspaces": 1, "changes": 1, "unchanged": 1, "blocked": 0, "preserved": 1})
        node = focused["targets"][0]["plan"]
        preserved = next(a for a in node["actions"] if a["name"] == "beta")
        self.assertEqual(preserved["action"], "preserve")
        self.assertEqual(preserved["declaration_alignment"], "differs")
        self.assertEqual(preserved["version_id"], beta["version_id"])
        self.assertEqual(self.apply(focused)["status"], "completed")
        self.assertEqual(self.current("beta"), beta)
        self.assertEqual(self.current("alpha")["installation_id"], alpha["installation_id"])
        self.assertNotEqual(self.current("alpha")["version_id"], alpha["version_id"])
        self.assertTrue(self.service.verify(["one"])["valid"])
        self.assertEqual(self.apply(focused)["status"], "completed")
        inverse = self.service.rollback(focused)
        self.assertEqual(inverse["summary"]["preserved"], 1)
        self.assertEqual(self.apply(inverse)["status"], "completed")
        self.assertEqual(self.current("beta"), beta)
        self.assertEqual(self.current("alpha")["version_id"], alpha["version_id"])
        self.assertTrue(self.service.verify(["one"])["valid"])

    def test_mixed_version_focused_plan_cannot_export_as_portable_recovery(self):
        self.install_two()
        preserved = self.local_edit_beta()
        (self.source / "helper").write_text("H2")
        focused = self.service.plan(["one"], focus_skills=["alpha"])
        self.assertEqual(self.apply(focused)["status"], "completed")
        self.assertEqual(self.current("beta"), preserved)
        destination = self.root / "misleading.release.json"
        with self.assertRaises(LifecycleError) as caught:
            self.service.export_release(focused, destination)
        self.assertEqual(caught.exception.code, "workspace_release_selection")
        self.assertFalse(destination.exists())
        self.assertEqual(self.current("beta"), preserved)
        self.assertTrue(self.service.verify(["one"])["valid"])

        # The operator explicitly selects the exact approved local beta source.
        # A complete reviewed source release must not change either installation.
        beta_source = self.root / "beta-personal"
        self.registry.put("sources", "accepted-beta", {
            "root": str(beta_source), "kind": "local", "include":["SKILL.md"],
            "entries":{"beta":"."}, "platforms":["codex"]})
        self.write_declaration(self.one, platforms=["codex"],
                               overrides={"beta":{"source":"accepted-beta","entry":"."}})
        whole = self.service.plan(["one"])
        self.assertEqual(whole["summary"]["changes"], 0)
        self.assertEqual(self.apply(whole)["status"], "completed")
        self.assertEqual(self.current("beta"), preserved)
        exact = self.root / "reviewed.release.json"
        self.service.export_release(whole, exact)
        # New workspace approval is required; source paths may be unavailable.
        self.write_declaration(self.two, platforms=["codex"],
                               overrides={"beta":{"source":"accepted-beta","entry":"."}})
        fresh = self.service.plan(["two"], release=json.loads(exact.read_text()))
        self.assertEqual(self.apply(fresh)["status"], "completed")
        for name in ("alpha", "beta"):
            self.assertEqual((self.one/".agents/skills"/name/"SKILL.md").read_bytes(),
                             (self.two/".agents/skills"/name/"SKILL.md").read_bytes())
        self.assertIn("local user preference", (self.two/".agents/skills/beta/SKILL.md").read_text())
        self.assertTrue(self.service.verify(["one","two"])["valid"])

    def test_aligned_focused_plan_exports_exact_source_release(self):
        self.install_two()
        # Each alias has the same source packet: use separate source bindings
        # so the other accepted alias remains byte-aligned when alpha changes.
        beta = self.root / "beta-source"
        beta.mkdir()
        (beta / "SKILL.md").write_text("---\nname: beta\ndescription: fixture\n---\nB1\n")
        self.registry.put("sources", "beta-independent", {
            "root": str(beta), "kind": "local", "include": ["SKILL.md"],
            "entries": {"beta": "."}, "platforms": ["codex"]})
        # Re-establish a fully reviewed declaration before the focused update.
        self.write_declaration(self.one, platforms=["codex"],
                               overrides={"beta":{"source":"beta-independent","entry":"."}})
        self.assertEqual(self.apply(self.service.plan(["one"]))["status"], "completed")
        (self.source / "helper").write_text("H2")
        focused = self.service.plan(["one"], focus_skills=["alpha"])
        row = next(a for a in focused["targets"][0]["plan"]["actions"] if a["name"]=="beta")
        self.assertEqual(row["declaration_alignment"], "aligned")
        self.assertEqual(self.apply(focused)["status"], "completed")
        destination = self.root / "aligned.release.json"
        receipt = self.service.export_release(focused, destination)
        self.assertFalse(receipt["contains_approvals"])
        self.assertTrue(destination.is_file())
        self.write_declaration(self.two, platforms=["codex"],
                               overrides={"beta":{"source":"beta-independent","entry":"."}})
        fresh = self.service.plan(["two"], release=json.loads(destination.read_text()))
        self.assertEqual(self.apply(fresh)["status"], "completed")
        for name in ("alpha", "beta"):
            self.assertEqual((self.one/".agents/skills"/name/"SKILL.md").read_bytes(),
                             (self.two/".agents/skills"/name/"SKILL.md").read_bytes())
        self.assertTrue(self.service.verify(["one","two"])["valid"])

    def test_focused_admission_off_preserves_reviewed_plan_rollback_and_verify(self):
        from skills_auditor.features import FOCUSED_UPGRADE_ADMISSION
        from skills_auditor.workspace.node import Node
        self.install_two()
        original = self.current("alpha")
        (self.source / "helper").write_text("new upstream")
        reviewed = self.service.plan(["one"], focus_skills=["alpha"])
        def snapshot():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                    if p.is_file() and not p.is_symlink() and p.suffix == ".json"}
        before = snapshot()
        for value in ("0", "invalid"):
            with patch.dict(os.environ,{FOCUSED_UPGRADE_ADMISSION.environment:value}):
                with self.assertRaises(LifecycleError) as error:
                    self.service.plan(["one"], focus_skills=["alpha"])
                self.assertEqual(error.exception.code,"feature_disabled")
                with self.assertRaises(LifecycleError) as error:
                    Node(self.root/"node").plan({"focus_skills":["alpha"]})
                self.assertEqual(error.exception.code,"feature_disabled")
                self.assertEqual(snapshot(),before)
                self.assertTrue(self.service.verify(["one"])["valid"])
        with patch.dict(os.environ,{FOCUSED_UPGRADE_ADMISSION.environment:"0"}):
            # Already reviewed authorization is not revoked by an admission flag.
            self.assertEqual(self.apply(reviewed)["status"],"completed")
            self.assertEqual(self.apply(self.service.rollback(reviewed))["status"],"completed")
            self.assertEqual(self.current("alpha")["version_id"],original["version_id"])
            self.assertTrue(self.service.verify(["one"])["valid"])
        with patch.dict(os.environ,{FOCUSED_UPGRADE_ADMISSION.environment:"1"}):
            self.assertEqual(self.service.plan(["one"],focus_skills=["alpha"])["status"],"planned")

    def test_focused_upgrade_refuses_same_name_global_shadow(self):
        self.install_two()
        global_beta = self.home / ".agents/skills/beta"
        global_beta.parent.mkdir(parents=True)
        global_beta.symlink_to((self.one / ".agents/skills/beta").resolve())
        before = self.current("alpha")
        (self.source / "helper").write_text("H2")
        focused = self.service.plan(["one"], focus_skills=["alpha"])
        self.assertEqual(focused["status"], "blocked")
        self.assertTrue(any(f["code"] == "workspace_shadow_conflict" for f in focused["targets"][0]["plan"]["findings"]))
        with self.assertRaises(LifecycleError):
            self.apply(focused)
        self.assertEqual(self.current("alpha"), before)
        self.assertTrue(global_beta.is_symlink())

    def test_changed_preserved_grant_stales_review_and_prevents_selected_effect(self):
        self.install_two()
        (self.source / "helper").write_text("H2")
        before = self.current("alpha")
        reviewed = self.service.plan(["one"], focus_skills=["alpha"])
        beta = self.local_edit_beta()
        self.assertNotEqual(self.apply(reviewed)["status"], "completed")
        self.assertEqual(self.current("alpha"), before)
        self.assertEqual(self.current("beta"), beta)

    def test_missing_or_duplicate_focus_is_not_a_full_deployment(self):
        self.install_two()
        for names in ([], ["alpha", "alpha"]):
            with self.assertRaises(LifecycleError):
                self.service.plan(["one"], focus_skills=names)
        p = self.service.plan(["one"], focus_skills=["other"])
        self.assertEqual(p["status"], "blocked")
        self.assertEqual(p["targets"][0]["error"]["code"], "workspace_upgrade_scope")


class NestedScopeGate(WorkspaceFixture):
    package = test_workspace_nested_packs.NestedManagedPackRegression.package
    def test_partial_pack_selection_is_blocked_before_pointer_effects(self):
        test_workspace_nested_packs.NestedManagedPackRegression.named_package(self)
        self.assertEqual(self.apply(self.service.plan(["one"]))["status"], "completed")
        (self.source / "helper").write_text("H2")
        target = self.one / ".agents/skills/a-pack"
        old = target.resolve()
        p = self.service.plan(["one"], focus_skills=["a-pack"])
        self.assertEqual(p["status"], "blocked")
        self.assertTrue(any(f["code"] == "workspace_upgrade_nested_scope" for f in p["targets"][0]["plan"]["findings"]))
        self.assertEqual(target.resolve(), old)
        p = self.service.plan(["one"], focus_skills=["a-pack", "z-nested"])
        self.assertEqual(p["status"], "planned", p)
        self.assertEqual(self.apply(p)["status"], "completed")
        self.assertTrue(self.service.verify(["one"])["valid"])


class InventoryGate(WorkspaceFixture):
    def test_static_stale_wrapper_and_same_version_plugin_bytes_are_distinct(self):
        import shutil
        from unittest.mock import patch
        from skills_auditor.upgrade import inspect
        root = Path(__file__).resolve().parents[1]
        plugin = self.root / "plugin"
        shutil.copytree(root / "plugins/skill-trace", plugin)
        hook = plugin / "hooks/hooks.json"
        hook.write_text(hook.read_text() + "\n")
        legacy = self.root / "legacy"
        module = legacy / "skills_auditor"
        module.mkdir(parents=True)
        (module / "_version.py").write_text('__version__ = "0.10.1"')
        wrapper = self.root / "skills-audit"
        wrapper.write_text('#!/bin/sh\nexec env PYTHONPATH="' + str(legacy) + '" python3 -B -m skills_auditor "$@"\n')
        marker = self.root / "must-not-run"
        unknown = self.root / "unknown"
        unknown.write_text("#!/bin/sh\ntouch " + str(marker) + "\n")
        before = wrapper.read_bytes(), hook.read_bytes()
        with patch("skills_auditor.upgrade._path_entrypoints", return_value=[]):
            report = inspect(root, entrypoints=[wrapper, unknown], skill_entries=[root], plugin_roots=[plugin])
        rows = {r["path"]:r for r in report["rows"]}
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(rows[str(wrapper)]["observed_version"], "0.10.1")
        self.assertEqual(rows[str(wrapper)]["status"], "mismatch")
        self.assertEqual(rows[str(unknown)]["status"], "unverified")
        self.assertEqual(rows[str(plugin)]["status"], "mismatch")
        self.assertIn("hooks/hooks.json", rows[str(plugin)]["differences"])
        self.assertEqual(rows[str(root)]["status"], "aligned")
        self.assertEqual(before, (wrapper.read_bytes(), hook.read_bytes()))
        self.assertFalse(marker.exists())

    def test_wrapper_with_expected_import_or_suffix_can_still_be_unverified(self):
        from skills_auditor.upgrade import _distlib_console_wrapper, entrypoint_version
        from skills_auditor.upgrade import runtime_digest
        from skills_auditor._version import __version__
        import shutil
        from pathlib import Path
        pkg = self.root / "venv/lib/python3.12/site-packages/skills_auditor"
        shutil.copytree(Path(__file__).resolve().parents[1] / "skills_auditor", pkg,
                        ignore=shutil.ignore_patterns("__pycache__"))
        bindir = self.root / "venv/bin"
        bindir.mkdir(parents=True)
        python = bindir / "python"
        python.write_text("")
        route = bindir / "skilltrace"
        lines = [
            "# -*- coding: utf-8 -*-", "import re", "import sys",
            "from skills_auditor.entrypoints import skilltrace_main",
            "if __name__ == '__main__':",
            r"    sys.argv[0] = re.sub(r'(-script\.pyw|\.exe)?$', '', sys.argv[0])",
            "    sys.exit(skilltrace_main())",
        ]
        self.assertTrue(_distlib_console_wrapper(lines))
        route.write_text("#!" + str(python) + "\n" + "\n".join(lines) + "\n")
        self.assertEqual(entrypoint_version(route), (__version__, runtime_digest(pkg)))
        route.write_text("#!" + str(python) + "\n" + "\n".join(lines + ["print('unexpected')"]) + "\n")
        self.assertIsNone(entrypoint_version(route))
        fake = bindir / "legacy"
        fake.write_text('#!/bin/sh\nexec env PYTHONPATH="' + str(pkg.parent) + '" /bin/echo -B -m skills_auditor "$@"\n')
        self.assertIsNone(entrypoint_version(fake))

    def test_branded_cli_and_structured_alignment_exit_are_shared(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from skills_auditor.entrypoints import skilltrace_main
        from skills_auditor.upgrade import main
        from skills_auditor.lifecycle.common import LifecycleError
        root = self.root / "release"
        args = ["inspect", "--release-root", str(root)]
        with patch("skills_auditor.cli.main", return_value=7) as api:
            self.assertEqual(skilltrace_main(), 7)
            api.assert_called_once_with(prog="skilltrace")
        for payload, expected in (({"status": "aligned"}, 0), ({"status": "blocked"}, 3)):
            with patch("skills_auditor.upgrade.inspect", return_value=payload), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(args), expected)
                self.assertEqual(json.loads(out.getvalue()), payload)
        with patch("skills_auditor.upgrade.inspect", side_effect=LifecycleError("test_blocked", "bounded error")), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(args), 3)
            self.assertEqual(json.loads(out.getvalue())["code"], "test_blocked")

    def test_discovery_only_observes_named_entrypoint_files(self):
        from unittest.mock import patch
        from skills_auditor.upgrade import _path_entrypoints, entrypoint_version
        binpath = self.root / "bin"
        binpath.mkdir()
        candidate = binpath / "skilltrace"
        candidate.write_text("#!/bin/sh\nnope\n")
        unknown = binpath / "unrelated"
        unknown.write_text("private")
        with patch("skills_auditor.upgrade.os.get_exec_path", return_value=[str(binpath), str(binpath)]), patch("skills_auditor.upgrade.Path.home", return_value=self.root):
            self.assertEqual(_path_entrypoints(), [str(candidate)])
        self.assertIsNone(entrypoint_version(candidate))

    def test_old_worker_without_digest_not_claimed_aligned_and_reports_managed_owner(self):
        from unittest.mock import patch, Mock
        from skills_auditor.upgrade import inspect
        from skills_auditor._version import __version__
        root = Path(__file__).resolve().parents[1]
        worker = Mock()
        worker.call.return_value = {
            "runtime_version": __version__,
            "installations": [{"workspace": "one", "name": "skills-auditor", "state": "active"}],
            "legacy_installations": {"one": [{"name": "skills-auditor"}]},
        }
        before = self.registry.path.read_bytes()
        with patch("skills_auditor.upgrade.provider", return_value=worker), patch("skills_auditor.upgrade._path_entrypoints", return_value=[]):
            report = inspect(root, environments=["local"], registry_root=self.registry.root)
        self.assertEqual(report["status"], "blocked")
        rows = {r["kind"]:r for r in report["rows"]}
        self.assertEqual(rows["workspace_runtime"]["status"], "unverified")
        self.assertEqual(rows["managed_skill_owner"]["global_installation"], "skip")
        self.assertEqual(rows["native_shadow"]["status"], "mismatch")
        self.assertEqual(before, self.registry.path.read_bytes())
        worker.call.assert_called_once_with("inspect")

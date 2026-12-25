"""Synthetic dependency decisions over real, CLI-installed, frozen packages only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import skills_auditor
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.lifecycle.engine import Manager
from skills_auditor.lifecycle.snapshots import inspect_source, verify_snapshot
from skills_auditor.workspace.common import digest
from skills_auditor.workspace.dependencies import MANIFEST, SelectedEntry, inspect
from tests.test_workspace_exit_eligibility import image


IDS = {"alpha": "d11cf5d9-9775-48ad-afcb-c895de9bf200", "beta": "c7c614fe-1a7b-43d5-943e-fbcff71ee429",
       "independent": "ba97b31d-10d6-43ca-9a8f-cf59c31ff086"}
KEEP, RESTORE, REMOVE = "keep-current", "restore-original", "remove"


class ExitSelection(unittest.TestCase):
    def command(self, *args, workspace=True):
        prefix = ["workspace", "--registry-root", self.root / "registry"] if workspace else []
        cli = [sys.executable, "-B", "-m", "skills_auditor"]
        env = dict(HOME=str(self.root / "home"), PATH=os.environ["PATH"],
                   PYTHONPATH=str(Path(skills_auditor.__file__).resolve().parents[1]),
                   SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(self.root / "consent.json"))
        p = subprocess.run([*cli, *map(str, [*prefix, *args])], cwd=self.project,
                           env=env, text=True, capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 0, (args, p.stdout[:1000], p.stderr))
        return json.loads(p.stdout)

    def register_source(self, name, path):
        self.command("source", "add", name, "--kind", "local", "--root", path, "--include", "skills",
                     "--include", "helper", "--entry", f"{name}=skills/{name}", "--platform", "codex")

    def activate(self, project, label, *proofs):
        plan = self.root / (label + ".json")
        result = self.command("plan", project, "--plan-out", plan, *proofs)
        applied = self.command("apply", plan, "--approve-plan-id", result["plan_id"])
        self.assertEqual(applied["status"], "completed")

    def package(self, name, label, edges):
        root = self.root / label
        entry = root / "skills" / name
        entry.mkdir(parents=True)
        (entry / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Fixture\n---\nRead ../../helper\n")
        helper = root / "helper"
        helper.write_text(json.dumps({"fixture": label, "edges": edges}))
        helper.chmod(0o640 if label.endswith("1") else 0o750)
        tree = inspect_source(root)["snapshot_tree_sha256"]
        self.inventory[tree] = (name, helper.read_bytes())
        self.register_source(name, root)
        return tree

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "main"
        self.project.mkdir()
        (self.root / ".git").mkdir()
        (self.root / "home").mkdir()
        (self.root / "consent.json").write_text('{"schema_version":1,"enabled":false,"updated_at":"2026-12-25T00:00:00+00:00"}')
        history = self.project / ".skills-auditor-local/trace/observations.jsonl"
        history.parent.mkdir(parents=True)
        history.write_text('{"synthetic":"historical"}\n')
        self.command("environment", "add", "local", "--provider", "local", "--generation", "one",
                     "--state-dir", self.root / "node")
        self.inventory = {}
        b1 = self.package("beta", "B1", [])
        self.package("alpha", "A1", [self.edge(b1)])
        self.package("independent", "C1", [])
        for project, names in (("main", list(IDS)), ("sibling", ["beta"])):
            folder = self.root / project
            folder.mkdir(exist_ok=True)
            declaration = folder / "skills-auditor.workspace.json"
            declaration.write_text(json.dumps({"schema_version": "skills-auditor-workspace-declaration/v1",
                                               "platforms": ["codex"], "baseline": names,
                                               "skill_ids": {n: IDS[n] for n in names}}))
            self.command("register", project, "--environment", "local", "--path", folder, "--declaration", declaration)
        proofs = []
        for label in ("A1", "B1"):
            plan, receipt = self.root / (label + ".plan"), self.root / (label + ".proof")
            self.command("integrate", "--source", self.root / label / "skills", "--target", "codex",
                         "--plan-out", plan, "--format", "json", workspace=False)
            self.command("apply", plan, "--receipt-out", receipt, "--format", "json", workspace=False)
            proofs.extend(["--legacy-receipt", "local=" + str(receipt)])
        self.activate("main", "migration", *proofs)
        self.activate("sibling", "protected")
        b2 = self.package("beta", "B2", [])
        self.package("alpha", "A2", [self.edge(b2), self.edge(b1, required=False), self.edge(b1, active=False)])
        self.activate("main", "upgrade")
        self.native = self.project / ".agents/skills"

    @staticmethod
    def edge(tree, required=True, active=True):
        return {"target": IDS["beta"], "artifact": tree, "required": required, "active": active}

    def report(self):
        return self.command("leave", "main", "--eligibility")

    def evaluate(self, report, a, b):
        """Closed fixture only. No interpretation of arbitrary packages or user manifests."""
        result = {"synthetic": True, "executable": False, "status": "review", "choices": [a, b]}
        group = report["combination"]
        if (report["workspace"] != "main" or report["project"] != str(self.project)
                or report["status"] != "review" or not report["read_only"] or report["executable"]
                or group["pending_transactions"] or group["supported"] or group["dependencies"]
                or set(group["constraints"]) != {"mixed_writer_unsupported", "shared_artifact"}):
            return dict(result, reason="project_evidence")
        rows = {r["name"]: r for r in report["entries"]}
        if len(report["entries"]) != len(IDS) or set(rows) != set(IDS):
            return dict(result, reason="membership")
        selected, edges, protected = {}, {}, []
        manager = Manager(self.root / "node/managed", create=False)
        try:
            for name, choice in (("alpha", a), ("beta", b), ("independent", KEEP)):
                row = rows[name]
                if (row["owner"] != "managed" or row["scope"] != "project" or row["skill_id"] != IDS[name]
                        or row["native_path"] != str(self.native / name) or row["reasons"]
                        or not (choice in row["choices"] or (name == "beta" and choice == REMOVE))):
                    return dict(result, reason="identity_or_choice")
                for ref in row["shared_with"]:
                    other = manager.get_installation(ref["installation_id"])
                    path = self.root / "sibling/.agents/skills/beta"
                    shared = manager._version(other["version_id"])
                    retained = verify_snapshot(shared["snapshot"])
                    if (name != "beta" or ref["package"] != "original" or ref["workspace"] != "sibling"
                            or other["target"] != ref["native_path"] or other["target"] != str(path)
                            or other["state"] != "active" or other["skill_id"] != IDS["beta"]
                            or other["version_id"] != row["original"]["version_id"]
                            or path.resolve(strict=True) != Path(retained["path"]) / "skills/beta"):
                        return dict(result, reason="protected_reference")
                    protected.append(ref)
                if choice == REMOVE:
                    continue
                candidate = row["original"] if choice == RESTORE else row
                version = manager._version(candidate["version_id"])
                snapshot = verify_snapshot(version["snapshot"])
                tree = snapshot["snapshot_tree_sha256"]
                helper = (Path(snapshot["path"]) / "helper").read_bytes()
                if (version["skill_id"] != IDS[name] or tree != candidate["artifact_sha256"]
                        or self.inventory.get(tree) != (name, helper)):
                    return dict(result, reason="unverified_inventory")
                fixture = json.loads(helper)
                selected[IDS[name]] = {"fixture": fixture["fixture"], "id": IDS[name],
                                       "version": version["version_id"], "artifact": tree}
                edges[IDS[name]] = fixture["edges"]
        except (LifecycleError, OSError, KeyError):
            return dict(result, reason="unavailable")
        finally:
            manager.repository.close()
        if len(protected) != 1:
            return dict(result, reason="protected_reference")
        # Resolve the expected version even when the proposed selection omits B.
        targets = {item["artifact_sha256"]: item["version_id"]
                   for item in (rows["beta"], rows["beta"]["original"])}
        checks, basis = [], {}
        for owner, declarations in edges.items():
            outgoing = []
            for edge in declarations:
                if edge["target"] != IDS["beta"] or edge["artifact"] not in targets:
                    return dict(result, reason="unverified_target")
                target = selected.get(edge["target"])
                status = ("inactive" if not edge["active"] else "optional" if not edge["required"] else
                          "missing" if not target else "mismatch" if target["artifact"] != edge["artifact"] else "ready")
                outgoing.append(dict(edge, source=selected[owner], expected_version=targets[edge["artifact"]],
                                     actual=target, status=status))
            checks.extend(outgoing)
            basis[owner] = digest([selected[owner], outgoing])
        blocked = any(c["status"] in {"missing", "mismatch"} for c in checks)
        return dict(result, status="blocked" if blocked else "coherent", checks=checks, basis=basis,
                    selected=selected, protected=protected)

    def review(self, a, b):
        before = image(self.root)
        result = self.evaluate(self.report(), a, b)
        self.assertEqual(image(self.root), before)
        self.assertFalse(result["executable"])
        return result

    def test_selected_artifacts_and_both_intermediate_states(self):
        # Identical entry files cannot distinguish the target versions.
        self.assertEqual((self.root / "B1/skills/beta/SKILL.md").read_bytes(),
                         (self.root / "B2/skills/beta/SKILL.md").read_bytes())
        (self.root / "A2/helper").write_text("mutable source after activation")
        current = self.review(KEEP, KEEP)
        changed_b = self.review(KEEP, RESTORE)
        removed = self.review(KEEP, REMOVE)
        original = self.review(RESTORE, RESTORE)
        changed_a = self.review(RESTORE, KEEP)
        self.assertEqual([r["status"] for r in (current, changed_b, removed, original, changed_a)],
                         ["coherent", "blocked", "blocked", "coherent", "blocked"])
        self.assertEqual([c["status"] for c in current["checks"]], ["ready", "optional", "inactive"])
        self.assertEqual(len(original["checks"]), 1)
        for result, source, expected, actual in ((changed_b, current, current, original),
                                                 (removed, current, current, None),
                                                 (changed_a, original, original, current)):
            edge = result["checks"][0]
            self.assertTrue(edge["required"] and edge["active"])
            self.assertEqual(edge["source"], source["selected"][IDS["alpha"]])
            self.assertEqual(edge["target"], IDS["beta"])
            self.assertEqual(edge["artifact"], expected["selected"][IDS["beta"]]["artifact"])
            self.assertEqual(edge["expected_version"], expected["selected"][IDS["beta"]]["version"])
            self.assertEqual(edge["actual"], actual and actual["selected"][IDS["beta"]])
            self.assertEqual(edge["status"], "mismatch" if actual else "missing")
        for name, count in (("alpha", 5), ("beta", 3), ("independent", 1)):
            self.assertEqual(len({r["basis"].get(IDS[name]) for r in
                                  (current, changed_b, removed, original, changed_a)}), count)
        self.assertEqual(current, self.review(KEEP, KEEP))
        self.assertEqual(removed["protected"], original["protected"])

    def test_review_when_evidence_changes(self):
        before = image(self.root)
        report = self.report()
        # Mutate only report inputs for ambiguity and pending-state controls.
        for key, value in (("scope", "unknown"), ("owner", "unknown")):
            row = report["entries"][0]
            altered = dict(report, entries=[dict(row, **{key: value}), *report["entries"][1:]])
            self.assertEqual(self.evaluate(altered, KEEP, KEEP)["status"], "review")
        for changes in ({"pending_transactions": ["synthetic"]}, {"constraints": ["unknown"]}):
            altered = dict(report, combination=dict(report["combination"], **changes))
            self.assertEqual(self.evaluate(altered, KEEP, KEEP)["status"], "review")
        self.assertEqual(image(self.root), before)
        self.assertEqual(self.review("guess", KEEP)["status"], "review")
        held = self.inventory.pop(report["entries"][0]["artifact_sha256"])
        self.assertEqual(self.review(KEEP, KEEP)["reason"], "unverified_inventory")
        self.inventory[report["entries"][0]["artifact_sha256"]] = held
        alias = self.native / "alias"
        alias.symlink_to((self.native / "beta").resolve())
        self.assertIn("same_path", self.report()["combination"]["constraints"])
        self.assertEqual(self.review(KEEP, KEEP)["reason"], "project_evidence")
        alias.unlink()
        sibling = self.root / "sibling/.agents/skills/beta"
        sibling.unlink()
        sibling.symlink_to((self.native / "beta").resolve())
        self.assertEqual(self.review(KEEP, KEEP)["reason"], "protected_reference")
        duplicate = self.root / ".agents/skills/alpha"
        duplicate.mkdir(parents=True)
        (duplicate / "SKILL.md").write_bytes((self.native / "alpha/SKILL.md").read_bytes())
        self.assertIn("same_name", self.report()["combination"]["constraints"])
        self.assertEqual(self.review(RESTORE, RESTORE)["reason"], "project_evidence")

    def test_v1_holds_both_ends_without_version_support(self):
        entry = self.root / "A2/skills/alpha"
        manifest = entry / MANIFEST
        item = dict(kind="skill", step="Read B", target=IDS["beta"], required=True)
        document = {"schema_version": "skills-auditor-dependencies/v1", "dependencies": [item]}
        manifest.write_text(json.dumps(document))
        self.activate("main", "declared")
        before = image(self.root)
        report = self.report()
        self.assertEqual(self.evaluate(report, KEEP, KEEP)["status"], "review")
        self.assertEqual(report["combination"]["dependencies"], [
            {"from": "alpha", "to": "beta", "required": True, "skill_id": IDS["beta"]}])
        for row in report["entries"]:
            if row["name"] in {"alpha", "beta"}:
                self.assertEqual(row["choices"], [])
                self.assertIn("dependency_review", row["reasons"])
        self.assertEqual(image(self.root), before)

        def selected(name, folder):
            root = self.root / folder
            return SelectedEntry(IDS[name], root, "skills/" + name, inspect_source(root)["source_tree_sha256"])

        for label in ("B1", "B2"):
            rows = inspect({"alpha": selected("alpha", "A2"), "beta": selected("beta", label)}, self.project, {})
            self.assertEqual(rows[0]["status"], "ready")
        for extra in ({"version": "B2"}, {"active": False}):
            manifest.write_text(json.dumps(dict(document, dependencies=[dict(item, **extra)])))
            with self.assertRaises(LifecycleError) as raised:
                inspect({"alpha": selected("alpha", "A2")}, self.project, {})
            self.assertEqual(raised.exception.code, "workspace_dependencies")

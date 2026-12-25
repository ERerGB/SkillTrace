"""Non-destructive domain seam: one implementation and identical old results."""
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path

from skills_auditor.domains import collection, identity, package
from skills_auditor.lifecycle import snapshots
from skills_auditor.lifecycle.common import LifecycleError
from skills_auditor.workspace import dependencies, source_identity, sources
from skills_auditor.workspace.cli import main
from skills_auditor.workspace.service import WorkspaceService


def inventory(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode)
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class DomainReadContractTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source"
        self.project = self.root / "project"
        self.project.mkdir()
        self.entry = self.source / "alpha"
        self.entry.mkdir(parents=True)
        (self.entry / "SKILL.md").write_text("---\nname: alpha\ndescription: fixture\n---\n")
        (self.entry / "required.txt").write_text("retained personal context")
        self.binding = {"root": str(self.source), "kind": "local", "include": ["alpha"],
                        "entries": {"alpha": "alpha"}, "platforms": ["codex"]}
        self.registry = self.root / "registry"
        self.service = WorkspaceService(self.registry)

    def test_one_implementation_and_legacy_import_paths_remain(self):
        for new, old in (
            (identity.observe_source_index, source_identity.source_index),
            (package.capture_source_packet, sources.capture),
            (package.inspect_artifact, snapshots.inspect_source),
            (package.verify_artifact, snapshots.verify_snapshot),
            (collection.SelectedEntry, dependencies.SelectedEntry),
            (collection.inspect_declared_dependencies, dependencies.inspect),
            (collection.required_blockers, dependencies.blockers),
        ):
            self.assertIs(new, old)
        self.assertEqual(set(package.__all__), {"capture_source_packet", "inspect_artifact", "verify_artifact",
                                                "inspect_retained_protocol"})
        self.assertFalse(hasattr(package, "apply"))
        self.assertFalse(hasattr(collection, "apply"))

    def git(self,*args):
        return subprocess.check_output(["git","-c","core.hooksPath=/dev/null","-c","commit.gpgsign=false",
                                       "-C",str(self.source),*args], text=True).strip()

    def test_identity_cli_and_domain_same_exact_observation_no_registry_creation(self):
        # Distinct owner also contains byte-identical manifest: do not merge IDs.
        other = self.source / "plugin" / "skills" / "alpha"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_bytes((self.entry/"SKILL.md").read_bytes())
        (self.source/"plugin"/".claude-plugin").mkdir()
        (self.source/"plugin"/".claude-plugin"/"plugin.json").write_text("{}")
        self.git("init","-q");self.git("add",".")
        self.git("-c","user.name=fixture","-c","user.email=fixture@localhost","commit","-qm","fixture")
        commit=self.git("rev-parse","HEAD");repo="https://github.com/example/skills"
        observed=source_identity.source_index(self.source,repo,commit,selected=["alpha"])
        self.assertEqual(identity.observe_source_index(self.source,repo,commit,selected=["alpha"]),observed)
        out=io.StringIO()
        with redirect_stdout(out):
            code=main(["--registry-root",str(self.registry),"identity","index","--root",str(self.source),
                       "--repository",repo,"--commit",commit,"--select","alpha"])
        self.assertEqual(code,0)
        self.assertEqual(json.loads(out.getvalue()),observed)
        rows={r["path"]:r for r in observed["entries"]}
        self.assertNotEqual(rows["alpha"]["skill_id"],rows["plugin/skills/alpha"]["skill_id"])
        self.assertEqual(rows["plugin/skills/alpha"]["plugin_root"],"plugin")
        self.assertFalse(self.registry.exists())

    def test_capture_and_artifact_inspection_preserve_source_and_packet_bytes(self):
        before = inventory(self.source)
        legacy = sources.capture(self.binding)
        self.assertEqual(package.capture_source_packet(self.binding), legacy)
        self.assertEqual(self.service._capture(self.binding, {}), legacy)
        self.assertEqual(package.inspect_artifact(self.source), snapshots.inspect_source(self.source))
        self.assertEqual(inventory(self.source),before)
        self.assertFalse(self.registry.exists())
        # Inspect and verify an artifact distinct from target installation.
        inspected=snapshots.inspect_source(self.source)
        descriptor=snapshots.materialize(self.source,self.root/"store",
                                          inspected["source_tree_sha256"],inspected["snapshot_tree_sha256"])
        self.assertEqual(package.verify_artifact(descriptor),snapshots.verify_snapshot(descriptor))
        self.assertEqual(inventory(self.source),before)
        self.assertFalse(self.registry.exists())

    def test_package_old_blocker_codes_and_no_managed_write(self):
        def rejected(binding, expected):
            for reader in (sources.capture, package.capture_source_packet):
                with self.assertRaises(LifecycleError) as caught:
                    reader(binding)
                self.assertEqual(caught.exception.code, expected)
        rejected(dict(self.binding,required_files=["alpha/absent"]),"workspace_dependency_missing")
        rejected(dict(self.binding,environment="qa"),"workspace_source_environment")
        (self.source/".claude-plugin").mkdir()
        rejected(self.binding,"workspace_plugin_excluded")
        self.assertFalse(self.registry.exists())
        self.assertEqual((self.entry/"required.txt").read_text(),"retained personal context")

    def test_collection_declared_only_and_missing_required_fails_closed(self):
        other = self.source/"beta";other.mkdir()
        (other/"SKILL.md").write_text("---\nname: beta\ndescription: fixture\n---\n")
        id_a,id_b=str(uuid.uuid4()),str(uuid.uuid4())
        manifest={"schema_version":"skills-auditor-dependencies/v1","dependencies":[
            {"step":"selected skill","required":True,"kind":"skill","target":id_b},
            {"step":"required file","required":True,"kind":"file","target":"required.txt"},
            {"step":"optional file","required":False,"kind":"file","target":"absent.txt"},
            {"step":"project input","required":True,"kind":"project-file","target":"input"},
        ]}
        (self.entry/dependencies.MANIFEST).write_text(json.dumps(manifest))
        (self.project/"input.txt").write_text("project data")
        entries={"alpha":collection.SelectedEntry(id_a,self.source,"alpha","a"*64),
                 "beta":collection.SelectedEntry(id_b,self.source,"beta","b"*64)}
        args=(entries,self.project,{"input":"input.txt"})
        before=inventory(self.source),inventory(self.project)
        actual=collection.inspect_declared_dependencies(*args)
        self.assertEqual(actual,dependencies.inspect(*args))
        self.assertEqual(collection.required_blockers(actual),[])
        self.assertEqual({r["step"]:r["status"] for r in actual},
                         {"selected skill":"ready","required file":"ready","optional file":"missing","project input":"ready"})
        self.assertEqual(before,(inventory(self.source),inventory(self.project)))
        (self.project/"input.txt").unlink()
        missing=collection.inspect_declared_dependencies(*args)
        self.assertEqual(collection.required_blockers(missing),dependencies.blockers(dependencies.inspect(*args)))
        self.assertEqual([r["step"] for r in collection.required_blockers(missing)],["project input"])
        self.assertFalse(self.registry.exists())

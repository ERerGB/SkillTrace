import copy
import json
import os
import random
import subprocess
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from skills_auditor.collection_graph import _order, preview_git_graph
from skills_auditor.collection_detection import CollectionInputError
from skills_auditor.features import FeatureDisabledError


class CollectionGraphTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        for name in ("a", "b", "c"):
            folder = self.repo / name
            folder.mkdir()
            (folder / "SKILL.md").write_text("---\nname: same\n---\nUse reviewed dependencies.\n")
            (folder / "unused.txt").write_text(name)
        self.pin = self.commit()
        self.manifest = {"schema_version": "skilltrace-collection-graph-input/v1", "sources": [
            {"repository": "https://github.com/example/project", "local_repo": str(self.repo),
             "commit": self.pin, "entry": name + "/SKILL.md"} for name in ("a", "b", "c")]}
        env = patch.dict(os.environ, {"SKILLTRACE_COLLECTION": "1"})
        env.start()
        self.addCleanup(env.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.DEVNULL).decode().strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def observe(self):
        report = preview_git_graph(self.manifest)
        keys = {r["pin"]["entry"].split("/")[0]: k for k, r in report["nodes"].items()}
        return report, keys

    def review(self, report, root):
        return {"observation_sha256": report["observation_sha256"], "roots": [root],
                "complete": list(report["nodes"]), "relations": [], "scopes": {
                    k: {"detection_sha256": r["detection"]["detection_sha256"], "decisions": {}}
                    for k, r in report["nodes"].items() if r["status"] == "observed"}}

    def edge(self, report, source, target, role="required", active=True):
        return {"source": source, "target": target, "role": role, "active": active,
                "evidence_path": "SKILL.md",
                "evidence_sha256": report["nodes"][source]["detection"]["documents"]["SKILL.md"]}

    def test_required_precedes_parent_advisory_does_not_activate(self):
        report, k = self.observe()
        self.assertEqual(report, preview_git_graph(self.manifest))
        self.assertNotIn(str(self.repo), json.dumps(report))
        review = self.review(report, k["a"])
        review["relations"] = [self.edge(report, k["a"], k["b"]),
                               self.edge(report, k["a"], k["c"], "advisory", False)]
        result = preview_git_graph(self.manifest, review)
        self.assertEqual(result["status"], "reviewed_source_graph_available")
        self.assertEqual(result["verification_order"], [k["b"], k["a"]])
        self.assertNotIn(k["c"], result["active_nodes"])
        self.assertFalse(result["graph_sealed"])
        self.assertEqual(result["runtime_readiness"], "not_established")
        self.assertIn("unused.txt", result["nodes"][k["a"]]["physical_readback"]["files"])
        self.assertNotIn("unused.txt", result["scopes"][k["a"]]["selected_paths"])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_unknown_and_conditional_and_missing_target(self):
        report, k = self.observe()
        rev = self.review(report, k["a"])
        rev["relations"] = [self.edge(report, k["a"], "f"*64, "conditional", None)]
        self.assertEqual(preview_git_graph(self.manifest, rev)["status"], "review_required")
        rev["relations"][0]["active"] = False
        self.assertEqual(preview_git_graph(self.manifest, rev)["status"], "reviewed_source_graph_available")
        rev["relations"][0]["active"] = True
        self.assertEqual(preview_git_graph(self.manifest, rev)["status"], "blocked")

    def test_cycle_and_incomplete_review_never_release_parent(self):
        report, k = self.observe()
        rev = self.review(report, k["a"])
        rev["relations"] = [self.edge(report, k["a"], k["b"]), self.edge(report, k["b"], k["a"])]
        result = preview_git_graph(self.manifest, rev)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["verification_order"], [])
        self.assertEqual(set(result["cycle_or_cycle_dependent"]), {k["a"], k["b"]})
        rev["relations"].pop()
        rev["complete"].remove(k["b"])
        self.assertEqual(preview_git_graph(self.manifest, rev)["verification_order"], [])

    def test_stale_review_duplicate_conflicting_and_evidence(self):
        report, k = self.observe()
        rev = self.review(report, k["a"])
        bad = copy.deepcopy(rev)
        bad["observation_sha256"] = "0"*64
        with self.assertRaises(CollectionInputError):
            preview_git_graph(self.manifest, bad)
        edge = self.edge(report, k["a"], k["b"])
        rev["relations"] = [edge, edge]
        with self.assertRaises(CollectionInputError):
            preview_git_graph(self.manifest, rev)
        rev["relations"] = [{**edge, "evidence_sha256": "0"*64}]
        with self.assertRaises(CollectionInputError):
            preview_git_graph(self.manifest, rev)
        dup = copy.deepcopy(self.manifest)
        dup["sources"].append(dup["sources"][0])
        with self.assertRaises(CollectionInputError):
            preview_git_graph(dup)

    def test_two_versions_same_proposed_identity(self):
        (self.repo / "a/unused.txt").write_text("new")
        new = self.commit()
        self.manifest["sources"].append({**self.manifest["sources"][0], "commit": new})
        report = preview_git_graph(self.manifest)
        roots = [k for k, r in report["nodes"].items() if r["pin"]["entry"] == "a/SKILL.md"]
        rev = self.review(report, roots[0])
        rev["roots"] = roots
        result = preview_git_graph(self.manifest, rev)
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["verification_order"], [])

    def test_missing_regular_bytes_never_ready_but_optional_not_active(self):
        (self.repo / "b/unsafe").symlink_to("../a/unused.txt")
        self.manifest["sources"][1]["commit"] = self.commit()
        report, k = self.observe()
        self.assertEqual(report["nodes"][k["b"]]["physical_readback"]["problems"]["unsafe"],
                         "unsupported_package_member")
        rev = self.review(report, k["a"])
        rev["relations"] = [self.edge(report, k["a"], k["b"])]
        self.assertEqual(preview_git_graph(self.manifest, rev)["status"], "blocked")
        rev["relations"] = [self.edge(report, k["a"], k["b"], "optional", False)]
        self.assertEqual(preview_git_graph(self.manifest, rev)["status"], "reviewed_source_graph_available")

    def test_unresolved_manifest_and_unavailable_pin(self):
        (self.repo / "a/SKILL.md").write_text("---\ndescription: missing name\n---\n")
        self.manifest["sources"][0]["commit"] = self.commit()
        self.manifest["sources"][1]["commit"] = "0"*40
        report,k = self.observe()
        self.assertIsNone(report["nodes"][k["a"]]["proposed_identity"])
        self.assertEqual(report["nodes"][k["b"]]["status"],"source_unavailable_or_unsupported")
        rev = self.review(report,k["a"])
        result = preview_git_graph(self.manifest,rev)
        self.assertEqual(result["status"],"review_required")
        self.assertEqual(result["verification_order"],[])
        rev["roots"]=[k["c"]]
        rev["relations"]=[self.edge(report,k["c"],k["b"],"required",True)]
        self.assertEqual(preview_git_graph(self.manifest,rev)["status"],"blocked")
        rev["relations"][0]={**rev["relations"][0],"role":"advisory","active":False}
        self.assertEqual(preview_git_graph(self.manifest,rev)["status"],"reviewed_source_graph_available")

    def test_local_scope_unresolved_and_evidence_outside_scope(self):
        path=self.repo/"a/references";path.mkdir()
        (path/"other.md").write_text("Reviewed relation.\n")
        (self.repo/"a/SKILL.md").write_text("---\nname: same\n---\n[doc](references/other.md)\n")
        self.manifest["sources"][0]["commit"]=self.commit()
        report,k=self.observe()
        rev=self.review(report,k["a"])
        d=report["nodes"][k["a"]]["detection"]
        rev["relations"]=[{**self.edge(report,k["a"],k["b"]),
                           "evidence_path":"references/other.md",
                           "evidence_sha256":d["documents"]["references/other.md"]}]
        rev["scopes"][k["a"]]["decisions"]={p["id"]:{"role":"advisory"} for p in d["proposals"]}
        result=preview_git_graph(self.manifest,rev)
        self.assertEqual(result["status"],"review_required")
        self.assertEqual(result["verification_order"],[k["b"]])
        self.assertIn("active_relation_evidence_outside_scope",result["reasons"][k["a"]]["review"])
        rev["scopes"][k["a"]]["decisions"]={p["id"]:{"role":"required"} for p in d["proposals"]}
        self.assertEqual(preview_git_graph(self.manifest,rev)["verification_order"],[k["b"],k["a"]])

    def test_invalid_manifest_and_review_shapes(self):
        for m in (None, {}, {**self.manifest,"schema_version":"old"},
                  {**self.manifest,"sources":[]}, {**self.manifest,"sources":[{**self.manifest["sources"][0],"commit":"main"}]},
                  {**self.manifest,"sources":[{**self.manifest["sources"][0],"local_repo":42}]},
                  {**self.manifest,"sources":[{**self.manifest["sources"][0],"entry":"../SKILL.md"}]}):
            with self.subTest(m=m), self.assertRaises(CollectionInputError):
                preview_git_graph(m)
        report,k=self.observe()
        rev=self.review(report,k["a"])
        edge=self.edge(report,k["a"],k["b"])
        for r in ({}, {**rev,"roots":[]}, {**rev,"roots":[k["a"],k["a"]]},
                  {**rev,"scopes":{"not_a_pin":{}}}, {**rev,"complete":[k["a"],k["a"]]},
                  {**rev,"relations":[{**edge,"role":"fake"}]},
                  {**rev,"relations":[{**edge,"role":"required","active":False}]},
                  {**rev,"relations":[{**edge,"active":1}]}):
            with self.subTest(r=r), self.assertRaises(CollectionInputError):
                preview_git_graph(self.manifest,r)

    def test_physical_capacity_and_nested_members_remain_unverified(self):
        report,k=self.observe()
        with patch("skills_auditor.collection_graph.MAX_PACKAGE_BYTES",1):
            limited,_=self.observe()
        self.assertEqual(limited["nodes"][k["a"]]["physical_readback"]["status"],"incomplete")
        self.assertIsNone(limited["nodes"][k["a"]]["proposed_identity"])
        nested=self.repo/"a"/"nested";nested.mkdir()
        (nested/"SKILL.md").write_text("---\nname: nested\n---\n")
        (nested/"private.txt").write_text("unselected nested member")
        self.manifest["sources"][0]["commit"]=self.commit()
        report,k=self.observe()
        readback=report["nodes"][k["a"]]["physical_readback"]
        self.assertNotIn("nested/private.txt",readback["files"])
        self.assertEqual(readback["problems"]["nested/private.txt"],"unsupported_package_member")

    def test_alternative_remains_review_and_blocked_scope(self):
        report,k=self.observe()
        rev=self.review(report,k["a"])
        rev["relations"]=[self.edge(report,k["a"],k["b"],"alternative",None)]
        self.assertEqual(preview_git_graph(self.manifest,rev)["verification_order"],[])
        (self.repo/"a/SKILL.md").write_text("---\nname: same\n---\n[missing](references/missing.md)\n")
        self.manifest["sources"][0]["commit"]=self.commit()
        report,k=self.observe()
        rev=self.review(report,k["a"]);d=report["nodes"][k["a"]]["detection"]
        rev["scopes"][k["a"]]["decisions"]={p["id"]:{"role":"required"} for p in d["proposals"]}
        self.assertEqual(preview_git_graph(self.manifest,rev)["status"],"blocked")

    def test_queue_against_independent_cold_scan(self):
        randomizer=random.Random(4027)
        for _ in range(150):
            nodes=set(range(12))
            deps={node:{child for child in nodes if child!=node and randomizer.random()<0.07}
                  for node in nodes}
            checks={node:"verified" if randomizer.random()<0.85 else "review" for node in nodes}
            remaining=set(nodes);order=[]
            while True:
                ready=sorted(node for node in remaining if checks[node]=="verified" and deps[node]<=set(order))
                if not ready:
                    break
                order.append(ready[0]);remaining.remove(ready[0])
            self.assertEqual(_order(nodes,deps,checks),(order,sorted(remaining)))

    def test_default_off(self):
        with patch.dict(os.environ, {"SKILLTRACE_COLLECTION": "0"}):
            with self.assertRaises(FeatureDisabledError):
                preview_git_graph(self.manifest)

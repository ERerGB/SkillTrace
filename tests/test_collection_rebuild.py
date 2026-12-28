import copy
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.collection_detection import CollectionInputError
from skills_auditor.collection_graph import preview_git_graph
from skills_auditor.collection_rebuild import CollectionVerificationSession, rebuild_git_collection, _derive, _dirty
from skills_auditor.features import FeatureDisabledError


class CollectionRebuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        for name in ("a", "b", "c", "x", "i", "j", "k"):
            folder = self.repo / name
            folder.mkdir()
            (folder / "SKILL.md").write_text("---\nname: "+name+"\n---\nReviewed relation.\n")
            (folder / "unused.txt").write_text(name)
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        commit = self.git("rev-parse", "HEAD")
        self.manifest = {"schema_version":"skilltrace-collection-graph-input/v1","sources":[
            {"repository":"https://github.com/example/project","local_repo":str(self.repo),
             "commit":commit,"entry":name+"/SKILL.md"} for name in ("a","b","c","x","i","j","k")]}
        env = patch.dict(os.environ, {"SKILLTRACE_COLLECTION":"1"})
        env.start()
        self.addCleanup(env.stop)
        self.session = CollectionVerificationSession()

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.repo),*args],stderr=subprocess.DEVNULL,text=True).strip()

    def review(self, target="b"):
        observed=preview_git_graph(self.manifest)
        self.keys={n["pin"]["entry"].split("/")[0]:k for k,n in observed["nodes"].items()}
        roots=[self.keys[n] for n in ("x","i","j","k")]
        scopes={k:{"detection_sha256":r["detection"]["detection_sha256"],"decisions":{}}
                for k,r in observed["nodes"].items() if r["status"]=="observed"}
        relations=[]
        for a,b in (("x","a"),("a",target)):
            src,dst=self.keys[a],self.keys[b]
            relations.append({"source":src,"target":dst,"role":"required","active":True,"evidence_path":"SKILL.md",
                              "evidence_sha256":observed["nodes"][src]["detection"]["documents"]["SKILL.md"]})
        return {"observation_sha256":observed["observation_sha256"],"roots":roots,
                "scopes":scopes,"complete":list(observed["nodes"]),"relations":relations}

    def run_review(self,review,generation="test",force=False):
        return self.session.rebuild(self.manifest,review,generation=generation,force_full=force)

    def assert_cold_match(self, result, review,generation="test"):
        cold=CollectionVerificationSession().rebuild(self.manifest,review,generation=generation,force_full=True)
        self.assertEqual(result["graph"],cold["graph"])
        self.assertEqual(result["transition"]["logical_receipts"],cold["transition"]["logical_receipts"])
        self.assertFalse(result["transition"]["source_readback_skipped"])

    def test_binding_change_old_and_new_edges_and_independent_roots(self):
        before=self.review("b")
        first=self.run_review(before)
        self.assertEqual(first["transition"]["mode"],"initial_cold")
        self.assertEqual(len(first["transition"]["recomputed_receipts"]),6)
        after=self.review("c")
        result=self.run_review(after)
        self.assert_cold_match(result,after)
        t=result["transition"];k=self.keys
        self.assertEqual(t["mode"],"reverse_incremental")
        self.assertEqual(set(t["dirty_nodes"]),{k[n] for n in ("a","b","c","x")})
        self.assertEqual(set(t["removed_nodes"]),{k["b"]})
        self.assertEqual(set(t["recomputed_receipts"]),{k[n] for n in ("a","c","x")})
        self.assertEqual(set(t["reused_receipts"]),{k[n] for n in ("i","j","k")})
        self.assertNotIn(k["b"],t["logical_receipts"])
        self.assertNotEqual(first["transition"]["logical_receipts"][k["x"]],t["logical_receipts"][k["x"]])
        self.assertEqual(self.git("status","--porcelain"),"")

    def test_noop_current_source_observation_generation_and_return_value_mutation(self):
        rev=self.review()
        one=self.run_review(rev)
        digest=copy.deepcopy(one["transition"]["logical_receipts"])
        one["transition"]["logical_receipts"][self.keys["a"]]="not a receipt"
        two=self.run_review(rev)
        self.assertEqual(two["transition"]["logical_receipts"],digest)
        self.assertEqual(two["transition"]["recomputed_receipts"],[])
        self.assertEqual(len(two["transition"]["reused_receipts"]),6)
        self.assert_cold_match(two,rev)
        three=self.run_review(rev,"other")
        self.assertEqual(three["transition"]["mode"],"generation_changed")
        self.assertEqual(len(three["transition"]["recomputed_receipts"]),6)
        self.assertNotEqual(digest,three["transition"]["logical_receipts"])
        self.assert_cold_match(three,rev,"other")
        four=self.run_review(rev,"other",True)
        self.assertEqual(four["transition"]["mode"],"forced_cold")

    def test_stale_review_and_missing_blob_never_reuse(self):
        rev=self.review()
        first=self.run_review(rev)
        pin=self.manifest["sources"][1]["commit"]
        oid=self.git("rev-parse",pin+":b/unused.txt")
        object_path=self.repo/".git"/"objects"/oid[:2]/oid[2:]
        saved=object_path.read_bytes()
        object_path.unlink()
        try:
            with self.assertRaises(CollectionInputError):
                self.run_review(rev)
            current=self.review()
            result=self.run_review(current)
            self.assertEqual(result["graph"]["status"],"blocked")
            for name in ("b","a","x"):
                self.assertNotIn(self.keys[name],result["transition"]["logical_receipts"])
            self.assertEqual(result["transition"]["reused_receipts"],[])
            self.assert_cold_match(result,current)
        finally:
            object_path.write_bytes(saved)
        restored=self.review()
        result=self.run_review(restored)
        self.assertEqual(result["transition"]["mode"],"incomplete_graph_cold")
        self.assertEqual(result["transition"]["logical_receipts"],first["transition"]["logical_receipts"])
        self.assert_cold_match(result,restored)

    def test_required_to_unknown_review_falls_back_cold(self):
        rev=self.review()
        self.run_review(rev)
        unknown=copy.deepcopy(rev)
        unknown["relations"][1]["role"]="conditional"
        unknown["relations"][1]["active"]=None
        result=self.run_review(unknown)
        self.assertEqual(result["graph"]["status"],"review_required")
        self.assertEqual(result["transition"]["mode"],"incomplete_graph_cold")
        self.assertEqual(result["transition"]["reused_receipts"],[])
        self.assertNotIn(self.keys["x"],result["transition"]["logical_receipts"])
        self.assert_cold_match(result,unknown)

    def test_wrapper_and_flag_and_invalid_generation(self):
        rev=self.review()
        result=rebuild_git_collection(self.manifest,rev,generation="same",
                                      previous_manifest=self.manifest,previous_review=rev)
        self.assertEqual(result["transition"]["recomputed_receipts"],[])
        self.assertIsNotNone(result["previous_transition"])
        changed=rebuild_git_collection(self.manifest,rev,generation="current",previous_manifest=self.manifest,previous_review=rev,previous_generation="previous")
        self.assertEqual(changed["transition"]["mode"],"generation_changed")
        with self.assertRaises(CollectionInputError):
            rebuild_git_collection(self.manifest,rev,generation="same",previous_manifest=self.manifest)
        with self.assertRaises(CollectionInputError):
            rebuild_git_collection(self.manifest,rev,generation="same",previous_generation="prior")
        for invalid in ("", "bad\n", 5, "x"*129):
            with self.assertRaises(CollectionInputError):
                self.run_review(rev,invalid)
        with self.assertRaises(CollectionInputError):
            self.run_review(None)
        with self.assertRaises(CollectionInputError):
            self.run_review(rev,force=1)
        with patch.dict(os.environ,{"SKILLTRACE_COLLECTION":"0"}):
            with self.assertRaises(FeatureDisabledError):
                self.run_review(rev)

    def test_pure_dirty_and_invalid_order_fail_closed(self):
        old={"a":("one",("b",)),"b":("b",()),"i":("i",())}
        new={"a":("two",("c",)),"c":("c",()),"i":("i",())}
        self.assertEqual(_dirty(old,new),{"a","b","c"})
        result,memo=_derive(old,["b","a","i"],"one",{}, {},None,True,False)
        self.assertEqual(result["mode"],"initial_cold")
        dense,_=_derive(new,["c","a","i"],"one",old,memo,"one",True,True)
        self.assertEqual(dense["mode"],"dense_change_cold")
        for order in (["a","b","i"],["b","b","a","i"],["z"]):
            with self.assertRaises(CollectionInputError):
                _derive(old,order,"one",{}, {},None,True,False)
        # Guard against an incorrectly matched in-process input tuple.
        wrong=dict(memo);wrong["i"]=(("invalid",),"not a receipt")
        guard,_=_derive(old,["b","a","i"],"one",old,wrong,"one",True,True)
        self.assertEqual(guard["recomputed_receipts"],["i"])
        self.assertEqual(guard["logical_receipts"],result["logical_receipts"])

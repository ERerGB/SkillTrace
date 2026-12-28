import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from skills_auditor.collection_detection import CollectionInputError, detect_git, preview_git_scope, read_review
from skills_auditor.features import FeatureDisabledError
from skills_auditor.domains import collection


class CollectionDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.entry = "skills/entry/SKILL.md"
        self.write(self.entry, "---\nname: entry\n---\n[read](references/a.md)\n`scripts/tool.py`\n")
        self.write("skills/entry/references/a.md", "`references/b.md`\n")
        self.write("skills/entry/references/b.md", "leaf\n")
        self.write("skills/entry/scripts/tool.py", "raise RuntimeError('never execute')\n")
        self.write("skills/entry/unused.md", "not selected\n")
        self.commit = self.pin()
        self.env = patch.dict(os.environ, {"SKILLTRACE_COLLECTION": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def git(self, *cmd):
        return subprocess.check_output(["git", "-C", str(self.repo), *cmd], stderr=subprocess.DEVNULL).decode().strip()

    def write(self, name, text):
        p = self.repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def pin(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def detect(self, commit=None, entry=None):
        return detect_git(self.repo, commit or self.commit, entry or self.entry)

    def scope(self, report, decisions):
        return preview_git_scope(self.repo, report["commit"], report["entry"],
                                 {"detection_sha256":report["detection_sha256"],"decisions":decisions})

    def test_facade_and_deterministic_detection_no_source_mutation(self):
        self.assertIs(collection.detect_git, detect_git)
        self.assertIs(collection.preview_git_scope, preview_git_scope)
        before=self.git("status","--porcelain")
        d=self.detect()
        self.assertEqual(d,self.detect())
        self.assertEqual(before,self.git("status","--porcelain"))
        self.assertEqual(d["status"],"review_required")
        self.assertEqual(d["semantic_completeness"],"unknown")
        self.assertEqual(set(d["documents"]),{"SKILL.md","references/a.md","references/b.md"})
        self.assertEqual(len(d["inventory"]),5)
        self.assertEqual({tuple(p["targets"]) for p in d["proposals"]},
                         {("references/a.md",),("references/b.md",),("scripts/tool.py",)})

    def test_scope_required_advisory_and_pending(self):
        d=self.detect()
        by_target={p["targets"][0]:p["id"] for p in d["proposals"]}
        a,b,t=(by_target[x] for x in ("references/a.md","references/b.md","scripts/tool.py"))
        result=self.scope(d,{a:{"role":"required"},b:{"role":"required"},t:{"role":"advisory"}})
        self.assertEqual(result["status"],"selected_scope_available")
        self.assertEqual(result["selected_paths"],["SKILL.md","references/a.md","references/b.md"])
        self.assertFalse(result["graph_sealed"])
        self.assertEqual(self.scope(d,{a:{"role":"required"},t:{"role":"optional"}})["status"],"review_required")
        no_parent=self.scope(d,{a:{"role":"excluded"},t:{"role":"optional"},b:{"role":"required"}})
        self.assertEqual(no_parent["selected_paths"],["SKILL.md"])
        self.assertEqual(no_parent["status"],"selected_scope_available")

    def test_pinned_old_commit_and_stale_review(self):
        d=self.detect()
        self.write(self.entry,"---\nname: entry\n---\nchanged\n")
        new=self.pin()
        self.assertEqual(self.detect(),d)
        self.assertNotEqual(self.detect(new)["detection_sha256"],d["detection_sha256"])
        with self.assertRaises(CollectionInputError):
            preview_git_scope(self.repo,new,self.entry,{"detection_sha256":d["detection_sha256"],"decisions":{}})

    def test_no_unselected_owner_escape_or_symlink(self):
        self.write(self.entry,"---\nname: entry\n---\n[other](../other/SKILL.md) [link](scripts/link.md) [nested](nested/SKILL.md) [web](https://example.invalid/?secret=private)\n")
        self.write("skills/other/SKILL.md","private should not read\n")
        self.write("skills/entry/nested/SKILL.md","nested should not read\n")
        (self.repo/"skills/entry/scripts/link.md").symlink_to("../../other/SKILL.md")
        d=self.detect(self.pin())
        self.assertEqual(set(d["documents"]),{"SKILL.md"})
        self.assertEqual({p["status"] for p in d["proposals"]},{"outside_package","unsupported","nested_skill"})
        self.assertNotIn("private",json.dumps(d))
        result=self.scope(d,{p["id"]:{"role":"required"} for p in d["proposals"]})
        self.assertEqual(result["status"],"blocked")

    def test_missing_resource_blocked_only_when_active(self):
        self.write(self.entry,"---\nname: entry\n---\n[missing](references/missing.md)\n")
        d=self.detect(self.pin());p=d["proposals"][0]
        self.assertEqual(p["status"],"missing")
        self.assertEqual(self.scope(d,{p["id"]:{"role":"conditional","active":True}})["status"],"blocked")
        self.assertEqual(self.scope(d,{p["id"]:{"role":"conditional","active":False}})["status"],"selected_scope_available")
        self.assertEqual(self.scope(d,{p["id"]:{"role":"conditional","active":None}})["status"],"review_required")

    def test_ambiguous_root_origin_stays_review(self):
        self.write("skills/entry/references/references/b.md","ambiguous\n")
        d=self.detect(self.pin())
        p=next(p for p in d["proposals"] if p["source"]=="references/a.md")
        self.assertEqual(p["status"],"ambiguous")
        self.assertEqual(set(p["targets"]),{"references/b.md","references/references/b.md"})

    def test_base_dir_inline_is_root_anchored_review_only(self):
        self.write(self.entry,"---\nname: entry\n---\n[read](references/a.md)\n"
                        "Run `uv run --no-project {baseDir}/scripts/tool.py --fenced` on a draft.\n")
        self.write("skills/entry/references/a.md","Inspect `{baseDir}/scripts/tool.py` first.\n")
        self.write("skills/entry/references/scripts/tool.py","not the root tool")
        d=self.detect(self.pin())
        rows=[p for p in d["proposals"] if p["relation"]=="base-dir-path"]
        self.assertEqual(len(rows),2)
        self.assertEqual({p["source"] for p in rows},{"SKILL.md","references/a.md"})
        for p in rows:
            self.assertEqual(p["targets"],["scripts/tool.py"])
            self.assertEqual(p["reference_sha256"],hashlib.sha256(b"{baseDir}/scripts/tool.py").hexdigest())
            self.assertIsNone(p["condition_hint"])
        self.assertEqual(self.scope(d,{})["status"],"review_required")
        result=self.scope(d,{p["id"]:{"role":"required"} for p in d["proposals"]})
        self.assertEqual(result["status"],"selected_scope_available")
        self.assertEqual(result["selected_paths"],["SKILL.md","references/a.md","scripts/tool.py"])
        self.assertNotIn("references/scripts/tool.py",result["selected_paths"])
        self.assertEqual(self.git("status","--porcelain"),"")

    def test_base_dir_unsupported_syntax_or_outside_scope_never_traversed(self):
        self.write(self.entry,"---\nname: entry\n---\n"
                   "`{baseDir}/scripts/../references/a.md` `{baseDir}/scripts/link.py` "
                   "`{baseDir}/scripts/nested/SKILL.md` `{baseDir}/scripts/missing.py`\n"
                   "`https://example.invalid/{baseDir}/scripts/tool.py` "
                   "`$baseDir/scripts/tool.py` `{baseDir}/scripts/tool.py?secret=abc` "
                   "`'{baseDir}/scripts/tool.py'`\n\n"
                   "```sh\nuv run {baseDir}/scripts/tool.py\n```\n")
        self.write("skills/entry/scripts/nested/SKILL.md","never read nested Skill")
        (self.repo/"skills/entry/scripts/link.py").symlink_to("tool.py")
        d=self.detect(self.pin())
        rows=[p for p in d["proposals"] if p["relation"]=="base-dir-path"]
        self.assertEqual(len(rows),4)
        self.assertEqual(sorted(p["status"] for p in rows),["missing","nested_skill","unsupported","unsupported"])
        self.assertEqual(set(d["documents"]),{"SKILL.md"})
        self.assertNotIn("secret",json.dumps(d))
        self.assertEqual(self.scope(d,{p["id"]:{"role":"required"} for p in rows})["status"],"blocked")
        self.assertEqual(self.scope(d,{p["id"]:{"role":"advisory"} for p in rows})["status"],"selected_scope_available")

    def _manual_relation(self, source, target, decision=None):
        raw = (self.repo / "skills/entry" / source).read_bytes()
        return {"source":source,"source_sha256":hashlib.sha256(raw).hexdigest(),
                "target":target,"decision":decision or {"role":"required"}}

    def _manual_scope(self, report, relations, decisions=None):
        return preview_git_scope(self.repo,report["commit"],report["entry"],{
            "detection_sha256":report["detection_sha256"],"decisions":decisions or {},
            "reviewed_relations":relations})

    def test_reviewed_local_relation_closure_from_fenced_command_and_script(self):
        self.write(self.entry,"---\nname: entry\n---\n```sh\nrun scripts/tool.py\n```\n")
        self.write("skills/entry/scripts/tool.py","TEMPLATE = 'template.html'\nraise RuntimeError('never execute')\n")
        self.write("skills/entry/template.html","template")
        d=self.detect(self.pin())
        self.assertEqual(d["proposals"],[])
        a=self._manual_relation("SKILL.md","scripts/tool.py")
        b=self._manual_relation("scripts/tool.py","template.html")
        result=self._manual_scope(d,[a,b])
        self.assertEqual(result["status"],"selected_scope_available")
        self.assertEqual(result["selected_paths"],["SKILL.md","scripts/tool.py","template.html"])
        self.assertFalse(result["graph_sealed"])
        self.assertEqual({r["relation"] for r in result["decisions"]},{"reviewed-explicit-path"})
        self.assertEqual(result,self._manual_scope(d,[b,a]))
        self.assertEqual(self._manual_scope(d,[b])["selected_paths"],["SKILL.md"])
        self.assertEqual(self.git("status","--porcelain"),"")

    def test_reviewed_manual_missing_only_blocks_active_and_cycle_blocks(self):
        self.write(self.entry,"---\nname: entry\n---\nFenced workflow.\n")
        d=self.detect(self.pin())
        a=self._manual_relation("SKILL.md","scripts/tool.py")
        m=self._manual_relation("scripts/tool.py","template.html")
        self.assertEqual(self._manual_scope(d,[a,m])["status"],"blocked")
        self.assertEqual(self._manual_scope(d,[m])["status"],"selected_scope_available")
        m["decision"]={"role":"conditional","active":False}
        self.assertEqual(self._manual_scope(d,[a,m])["selected_paths"],["SKILL.md","scripts/tool.py"])
        m["decision"]={"role":"conditional","active":None}
        self.assertEqual(self._manual_scope(d,[a,m])["status"],"review_required")
        back=self._manual_relation("scripts/tool.py","SKILL.md")
        cycle=self._manual_scope(d,[a,back])
        self.assertEqual(cycle["status"],"blocked")
        self.assertEqual(cycle["cycle_or_cycle_dependent"],["SKILL.md","scripts/tool.py"])

    def test_reviewed_relation_exact_evidence_and_input_bounds(self):
        self.write(self.entry,"---\nname: entry\n---\nNo source candidates.\n")
        d=self.detect(self.pin())
        a=self._manual_relation("SKILL.md","scripts/tool.py")
        for supplied in (None, {}, [a]*129, [a,a],
                         [{**a,"source_sha256":"0"*64}], [{**a,"source_sha256":"bad"}],
                         [{**a,"source":"../outside"}], [{**a,"target":"scripts/../SKILL.md"}],
                         [{**a,"decision":{"role":"conditional","active":1}}],
                         [{**a,"unknown":True}], [{**a,"source":"not-present.md"}]):
            with self.subTest(supplied=type(supplied)), self.assertRaises(CollectionInputError):
                self._manual_scope(d,supplied)
        with patch("skills_auditor.collection_detection.MAX_REVIEWED_EVIDENCE_BYTES",1):
            with self.assertRaises(CollectionInputError):
                self._manual_scope(d,[a])
        # No supplied external cache or unused evidence is needed for legacy review.
        self.assertEqual(self.scope(d,{}),self._manual_scope(d,[]))

    def test_reviewed_relation_nested_or_symlink_boundaries_and_duplicate_proposal(self):
        self.write(self.entry,"---\nname: entry\n---\n[read](references/a.md)\n")
        self.write("skills/entry/scripts/nested/SKILL.md","nested")
        (self.repo/"skills/entry/scripts/bad").symlink_to("tool.py")
        d=self.detect(self.pin())
        with self.assertRaises(CollectionInputError):
            self._manual_scope(d,[self._manual_relation("SKILL.md","references/a.md")])
        for source in ("scripts/bad","scripts/nested/SKILL.md"):
            with self.assertRaises(CollectionInputError):
                self._manual_scope(d,[self._manual_relation(source,"scripts/tool.py")])
        for target in ("scripts/bad","scripts/nested/SKILL.md"):
            result=self._manual_scope(d,[self._manual_relation("SKILL.md",target)])
            self.assertEqual(result["status"],"blocked")

    def test_reviewed_missing_current_evidence_blob_rejected(self):
        self.write(self.entry,"---\nname: entry\n---\nFenced workflow.\n")
        d=self.detect(self.pin())
        a=self._manual_relation("SKILL.md","scripts/tool.py")
        b=self._manual_relation("scripts/tool.py","template.html")
        oid=d["inventory"]["scripts/tool.py"]["oid"]
        obj=self.repo/".git"/"objects"/oid[:2]/oid[2:]
        saved=obj.read_bytes()
        obj.unlink()
        try:
            self.assertEqual(self.detect(d["commit"]),d)
            with self.assertRaises(CollectionInputError):
                self._manual_scope(d,[a,b])
        finally:
            obj.write_bytes(saved)

    def test_dependency_cycle_is_not_available(self):
        self.write("skills/entry/references/b.md","[back](a.md)\n")
        d=self.detect(self.pin())
        result=self.scope(d,{p["id"]:{"role":"required"} for p in d["proposals"]})
        self.assertEqual(result["status"],"blocked")
        self.assertIn("SKILL.md",result["cycle_or_cycle_dependent"])
        self.assertNotIn("scripts/tool.py",result["cycle_or_cycle_dependent"])

    def test_condition_is_only_hint_and_fenced_examples_not_read(self):
        self.write(self.entry,"---\nname: entry\n---\nWhen a check fails, open the named section of `references/a.md`.\n\n```\n[tool](scripts/tool.py)\n```\n")
        d=self.detect(self.pin())
        p=[p for p in d["proposals"] if p["source"]=="SKILL.md"]
        self.assertEqual(len(p),1)
        self.assertEqual(p[0]["condition_hint"],"check_failed")
        self.assertEqual(self.scope(d,{})["status"],"review_required")

    def test_invalid_root_malformed_source_and_commit(self):
        for commit in ("HEAD","a"*40,"a"*64):
            with self.assertRaises(CollectionInputError): self.detect(commit)
        for entry in ("../SKILL.md","/SKILL.md","skills/entry/references/a.md","skills/entry/../entry/SKILL.md"):
            with self.assertRaises(CollectionInputError): self.detect(entry=entry)
        self.write(self.entry,"no frontmatter\n")
        d=self.detect(self.pin())
        self.assertEqual(d["problems"],[{"source":"SKILL.md","reason":"unparsed_document"}])
        self.assertEqual(self.scope(d,{})["status"],"review_required")

    def test_partial_clone_missing_reference_keeps_other_source_evidence(self):
        oid=self.git("rev-parse",self.commit+":skills/entry/references/b.md")
        # Disposable local object removal models an incomplete object store;
        # the pinned tree still references the blob. No lazy fetch.
        (self.repo/".git/objects"/oid[:2]/oid[2:]).unlink()
        d=self.detect()
        self.assertEqual(d["problems"],[{"source":"references/b.md","reason":"referenced_blob_unavailable"}])
        self.assertIn("references/a.md",d["documents"])
        self.assertNotIn("references/b.md",d["documents"])
        active={p["id"]:{"role":"required"} for p in d["proposals"]}
        result=self.scope(d,active)
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["unreadable_selected_paths"],["references/b.md"])
        inactive={p["id"]:{"role":"advisory" if p["targets"]==["references/b.md"] else "required"} for p in d["proposals"]}
        self.assertEqual(self.scope(d,inactive)["status"],"selected_scope_available")

    def test_repository_boundary(self):
        with self.assertRaises(CollectionInputError):
            detect_git(self.repo/"skills",self.commit,self.entry)
        bare=self.root/"bare"
        subprocess.run(["git","clone","--bare",str(self.repo),str(bare)],check=True,capture_output=True)
        self.assertEqual(detect_git(bare,self.commit,self.entry),self.detect())

    def test_limits_and_unsupported_git_entry_fail_closed(self):
        for key,value in (("MAX_OBJECT",1),("MAX_DOCUMENTS",1),("MAX_REFERENCES",1),("MAX_ENTRIES",1),("MAX_DEPTH",1)):
            with patch("skills_auditor.collection_detection."+key,value):
                with self.assertRaises(CollectionInputError):
                    self.detect()
        (self.repo/"skills/entry/SKILL.md").unlink()
        (self.repo/"skills/entry/SKILL.md").symlink_to("unused.md")
        with self.assertRaises(CollectionInputError): self.detect(self.pin())

    def test_current_blob_integrity_and_git_object_type(self):
        from skills_auditor.collection_detection import _Git
        g=_Git(self.repo,self.commit)
        with self.assertRaises(CollectionInputError):g.object("not-an-oid","blob")
        with self.assertRaises(CollectionInputError):g.object(self.commit,"blob")
        with self.assertRaises(CollectionInputError):detect_git(self.root,self.commit,self.entry)
        with patch.object(g,"_git",return_value=b"invalid-size"):
            with self.assertRaises(CollectionInputError):g.object(self.commit,"commit")

    def test_unsupported_and_empty_uri(self):
        from skills_auditor.collection_detection import _target
        for ref in ("http://[bad","x%00.md","x%5c.md"):
            self.assertEqual(_target(ref,"SKILL.md",{})[0],"unsupported")
        self.assertEqual(_target("../outside.md","SKILL.md",{})[0],"outside_package")

    def test_feature_off_and_invalid(self):
        for raw in ("0","garbage"):
            with patch.dict(os.environ,{"SKILLTRACE_COLLECTION":raw}):
                with self.assertRaises(FeatureDisabledError): detect_git("/no-such","HEAD","SKILL.md")

    def test_invalid_review_decisions(self):
        d=self.detect();p=d["proposals"][0]["id"]
        for review in ([],{},{"detection_sha256":d["detection_sha256"],"decisions":[]},{"detection_sha256":d["detection_sha256"],"decisions":{"unknown":{"role":"required"}}}):
            with self.assertRaises(CollectionInputError): preview_git_scope(self.repo,self.commit,self.entry,review)
        for decision in ([],{"role":"new"},{"role":"required","active":True},{"role":"conditional"},{"role":"conditional","active":1}):
            with self.assertRaises(CollectionInputError): self.scope(d,{p:decision})

    def test_review_file_no_symlink_and_regular_only(self):
        review=self.root/"review.json"
        review.write_text("{}")
        self.assertEqual(read_review(review),{})
        link=self.root/"link";link.symlink_to(review)
        with self.assertRaises(OSError): read_review(link)
        review.write_bytes(b"x"*(1024*1024+1))
        with self.assertRaises(CollectionInputError): read_review(review)

    def test_cli_default_off_json_output_and_no_checkout(self):
        env=dict(os.environ,SKILLTRACE_COLLECTION="0")
        args=[sys.executable,"-m","skills_auditor","collection","detect","--repo",str(self.repo),"--commit",self.commit,"--entry",self.entry]
        p=subprocess.run(args,env=env,capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("feature_disabled",p.stderr)
        env["SKILLTRACE_COLLECTION"]="1"
        p=subprocess.run(args,env=env,capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(p.stdout),self.detect())
        self.assertEqual(self.git("status","--porcelain"),"")


if __name__ == "__main__":
    unittest.main()

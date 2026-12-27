"""Independent payload, provenance and tampering tests (no network/signing)."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_artifact_provenance as p


class ReleaseArtifactProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ctx = dict(repository="ERerGB/SkillTrace", workflow=p.WORKFLOW,
                        commit="a" * 40, ref="refs/heads/main", event="push",
                        run_id=123, run_attempt=2)
        self.version = "1.2.3"
        distribution = self.root / "evidence/release-docs-and-distribution-evidence"
        (distribution / "candidate").mkdir(parents=True)
        (distribution / "docs").mkdir()
        self.support = self.root / "support"
        self.support.mkdir()
        wheel = "skills_auditor-1.2.3-py3-none-any.whl"
        sdist = "skills_auditor-1.2.3.tar.gz"
        (distribution / "candidate" / wheel).write_bytes(b"tested wheel")
        (distribution / "candidate" / sdist).write_bytes(b"tested sdist")
        (distribution / "docs/skilltrace-docs-1.2.3.zip").write_bytes(b"rendered docs")
        identity = dict(commit=self.ctx["commit"], version=self.version,
                        wheel_sha256=p.digest(distribution / "candidate" / wheel))
        summary = dict(identity, status="PASS", verified_log_receipts=35,
                       sdist_sha256=p.digest(distribution / "candidate" / sdist))
        self.summary = self.root / "summary.json"
        self.save(self.summary, summary)
        self.save(distribution / "docs/release-docs-manifest.json", summary)
        self.save(self.support / "release-support-matrix.json", {"candidate": identity})
        for lang in ("en", "zh-CN"):
            (self.support / f"release-support-matrix-{lang}.md").write_text(lang)
        self.security = self.root / "security.json"
        self.save(self.security, {"schema": "skilltrace-release-dependencies/v1", "candidate": identity,
                                  "sdist_sha256": summary["sdist_sha256"], "release_security_status": "BLOCKED"})
        self.regression = self.root / "regression.json"
        self.save(self.regression, {"schema": "skilltrace-regression-review/v1", "candidate": identity,
                                    "status": "PASS_BOUNDED", "open_blockers": []})
        self.bundle = self.root / "payload"
        self.manifest = p.build(self.root / "evidence", self.summary, self.support,
                                self.bundle, self.ctx, self.security, self.regression)

    def save(self, path, value):
        path.write_text(json.dumps(value), encoding="utf8")

    def verify(self, **kwargs):
        return p.verify(self.bundle, self.ctx["repository"], self.ctx["commit"],
                        self.version, **kwargs)

    def rewrite_hash(self, name):
        self.manifest["assets"][name] = dict(size=(self.bundle / name).stat().st_size,
                                             sha256=p.digest(self.bundle / name))
        self.save(self.bundle / p.MANIFEST, self.manifest)

    def test_exact_candidate(self):
        self.assertEqual(len(self.verify(main=True)["assets"]), 11)
        self.assertIn("CI eligibility only", (self.bundle / "release-readiness.md").read_text())

    def test_each_asset_tamper(self):
        for name in sorted(self.manifest["assets"]):
            with self.subTest(name=name):
                path = self.bundle / name
                original = path.read_bytes()
                path.write_bytes(original + b"tampered")
                with self.assertRaises(ValueError):
                    self.verify()
                path.write_bytes(original)

    def test_extra_missing_and_symlink(self):
        path = self.bundle / "extra"
        path.touch()
        with self.assertRaises(ValueError):
            self.verify()
        path.unlink()
        path = self.bundle / "release-support-matrix-en.md"
        data = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            self.verify()
        target = self.root / "target"
        target.write_bytes(data)
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            self.verify()

    def test_conflicting_identity_even_if_rehashed(self):
        name = "release-support-matrix.json"
        self.save(self.bundle / name, {"candidate": dict(commit="b" * 40,
                                                          version=self.version)})
        self.rewrite_hash(name)
        with self.assertRaises(ValueError):
            self.verify()

    def test_forged_readiness_even_if_rehashed(self):
        name = "release-readiness.md"
        (self.bundle / name).write_text("Owner approved")
        self.rewrite_hash(name)
        with self.assertRaises(ValueError):
            self.verify()

    def test_changed_manifest_and_payload_against_ci(self):
        retained = self.root / "retained"
        shutil.copytree(self.bundle, retained)
        name = "release-support-matrix-en.md"
        (self.bundle / name).write_text("forged support claim")
        self.rewrite_hash(name)
        # A self-consistent set alone is not provenance.
        self.verify()
        with self.assertRaises(ValueError):
            self.verify(ci_dir=retained)

    def test_wrong_tag_version_ref_and_repository(self):
        for repo, commit, version in [("other/repo", self.ctx["commit"], self.version),
                                      (self.ctx["repository"], "b" * 40, self.version),
                                      (self.ctx["repository"], self.ctx["commit"], "0.0.1")]:
            with self.assertRaises(ValueError):
                p.verify(self.bundle, repo, commit, version)
        self.manifest["ci"]["ref"] = "refs/heads/feature"
        self.save(self.bundle / p.MANIFEST, self.manifest)
        with self.assertRaises(ValueError):
            self.verify(main=True)

    def test_successful_originating_run_required(self):
        run = dict(id=123, run_attempt=2, head_sha=self.ctx["commit"], event="push",
                   head_branch="main", path=p.WORKFLOW, status="completed",
                   conclusion="success", repository={"full_name": self.ctx["repository"]})
        self.verify(main=True, run=run)
        for field, value in (("id", 122), ("run_attempt", 1), ("head_sha", "b" * 40),
                             ("event", "pull_request"), ("head_branch", "feature"),
                             ("path", ".github/workflows/other.yml"), ("status", "in_progress"),
                             ("conclusion", "failure"), ("repository", {"full_name": "other/repo"})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(main=True, run=dict(run, **{field: value}))

    def test_duplicate_json_and_path_traversal(self):
        path = self.bundle / p.MANIFEST
        path.write_text('{"schema": "bad", "schema": "forged"}')
        with self.assertRaises(ValueError):
            self.verify()
        self.manifest["assets"]["../outside"] = {"size": 0, "sha256": hashlib.sha256(b"").hexdigest()}
        self.save(path, self.manifest)
        with self.assertRaises(ValueError):
            self.verify()


if __name__ == "__main__":
    unittest.main()

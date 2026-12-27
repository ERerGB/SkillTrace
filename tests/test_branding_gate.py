import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import branding_gate as gate


class BrandingGateTests(unittest.TestCase):
    VERSION = "0.15.0"

    def html(self):
        url = gate.wheel_url(self.VERSION)
        return (f'<html><title>Audit | SkillTrace</title><meta property="og:site_name" content="SkillTrace">'
                f'<header>SkillTrace</header><a href="{gate.REPO}">GitHub</a>'
                f'<button data-copy="uvx --from {url} skills-audit audit">Copy</button>'
                f'<code>pipx install {url}</code><svg><title>old diagram</title></svg></html>').encode()

    def test_source_identifiers_and_brand(self):
        checks = gate.source_checks(ROOT, gate.runpy.run_path(str(ROOT / "skills_auditor/_version.py"))["__version__"])
        self.assertTrue(all(checks.values()), checks)
        wrong = gate.source_checks(ROOT, "0.1.0")
        self.assertFalse(wrong["docs/install.md:version"])
        self.assertTrue(wrong["package-identity"])

    def test_landing_controls(self):
        baseline = self.html()
        self.assertTrue(all(gate.page_checks(baseline, self.VERSION, True).values()))
        variants = [
            (b"<title>Audit | SkillTrace", b"<title>Audit | skills-auditor", "title"),
            (b'content="SkillTrace"', b'content="skills-auditor"', "og-brand"),
            (b"v0.15.0/skills_auditor-0.15.0", b"v0.14.0/skills_auditor-0.14.0", "all-wheel-links-pinned"),
            (b"<code>pipx install", b"<code>git+https://github.com/ERerGB/SkillTrace.git pipx install", "no-unpinned-git"),
            (gate.REPO.encode() + b'">GitHub', gate.LEGACY.encode() + b'">GitHub', "canonical-cta"),
            (b"<header>SkillTrace", b"<header>SkillTrace MIT open source", "no-current-mit-claim"),
        ]
        for old, new, check in variants:
            with self.subTest(check=check):
                mutated = baseline.replace(old, new, 1)
                self.assertNotEqual(mutated, baseline)
                self.assertFalse(gate.page_checks(mutated, self.VERSION, True)[check])
        self.assertTrue(gate.page_checks(baseline + b'<code>skills-auditor-plan/v1</code>', self.VERSION, True)["title"])

    def test_article_clone_and_llms(self):
        article = (b'<title>Read | SkillTrace</title><pre><span>git</span><span> clone</span>'
                   b'<span> --branch</span><span> v0.13.0</span><span> https://github.com/ERerGB/SkillTrace.git</span></pre>'
                   b'<p>Historical v0.13.0</p>')
        self.assertFalse(gate.onboarding_content(article,self.VERSION)["pinned-clone"])
        repaired = article.replace(b' v0.13.0</span>',b' v0.15.0</span>')
        self.assertTrue(all(gate.onboarding_content(repaired,self.VERSION).values()))
        good = ("# SkillTrace\n`pipx install " + gate.wheel_url(self.VERSION) + "`").encode()
        self.assertTrue(all(gate.onboarding_content(good,self.VERSION,False,True).values()))
        self.assertFalse(gate.onboarding_content(good.replace(b'v0.15.0',b'v0.14.0'),self.VERSION,False,True)["wheel-links"])

    def test_docs_inventory_hash_and_title(self):
        origin = "https://docs.example.test"
        paths = ("/", "/zh-cn/", "/docs/install", "/zh-cn/docs/install",
                 "/docs/releases/0.15.0", "/zh-cn/docs/releases/0.15.0",
                 "/oss/skills-auditor/install/")
        data = self.html()
        pages = {p: hashlib.sha256(data).hexdigest() for p in paths}
        def getter(url):
            path = url.removeprefix(origin)
            if path == "/docs-release.json":
                return json.dumps({"pages": pages}).encode()
            return data
        self.assertTrue(all(gate.docs_checks(origin, self.VERSION, getter).values()))
        pages["/zh-cn/docs/install"] = "0" * 64
        self.assertFalse(gate.docs_checks(origin, self.VERSION, getter)["/zh-cn/docs/install"])
        pages.pop("/zh-cn/")
        with self.assertRaises(ValueError):
            gate.docs_checks(origin, self.VERSION, getter)

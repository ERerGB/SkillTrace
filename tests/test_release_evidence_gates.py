"""Independent, deterministic negative cases for release evidence admission."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import release_log_gate as logs
import release_docs_gate as docs
import release_evidence_set as evidence
import release_upgrade_contract as upgrade
import release_backup_contract as backup

class LogGateTests(unittest.TestCase):
    def test_expected_negative_case_names_are_not_diagnostics(self):
        self.assertEqual(logs.scan(b"test_expected_error ... ok\nSkill Trace: scope decision capture unavailable.\nRan 9 tests\nOK\n"),[])
    def test_actual_diagnostics_even_when_exit_is_zero(self):
        for text,rule in [("a.py:5: ResourceWarning: unclosed file","python-warning"),("RuntimeWarning: coroutine never awaited","python-warning"),("Traceback (most recent call last):","uncaught-exception"),("Task exception was never retrieved","uncaught-exception"),("-----BEGIN "+"PRIVATE KEY-----","credential-shaped")]:
            with self.subTest(rule=rule):
                self.assertEqual(logs.scan(text.encode()),[{"rule":rule,"line":1}])
        self.assertEqual(logs.scan(b"\xff")[0]["rule"],"invalid-text")
    def test_only_exact_pip_vendor_warnings_advisory(self):
        known=b"/tmp/venv/lib/python3.12/site-packages/pip/_internal/metadata/importlib/_envs.py:111: DeprecationWarning: pkg_resources is deprecated as an API. "
        self.assertTrue(logs.scan(known)[0]["advisory"])
        local=known.replace(b"/site-packages/pip/_internal/metadata/importlib/",b"/skills_auditor/")
        self.assertFalse(logs.scan(local)[0].get("advisory",False))
        trust=b"/tmp/venv/lib/python3.12/site-packages/pip/_vendor/truststore/__init__.py:17: DeprecationWarning: check_hostname requires server_hostname"
        self.assertTrue(logs.scan(trust)[0]["advisory"])
        self.assertFalse(logs.scan(trust+b" unexpected")[0].get("advisory",False))
    def test_command_exit_and_redacted_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"receipt.json"
            for body,expected in [("print('ok')",0),("raise SystemExit(7)",1),("print('RuntimeWarning: resource')",1),("print('-----BEGIN '+'PRIVATE KEY-----')",1)]:
                result=subprocess.run([sys.executable,str(ROOT/"scripts/release_log_gate.py"),"--label","test","--out",str(out),"--",sys.executable,"-c",body],capture_output=True,text=True)
                self.assertEqual(result.returncode,expected,result.stderr)
                receipt=json.loads(out.read_text())
                self.assertEqual(receipt["status"],"PASS" if expected==0 else "BLOCKED")
                self.assertNotIn("PRIVATE KEY",out.read_text())
                self.assertNotIn("PRIVATE KEY",result.stdout)

class HistoricalFixtureTests(unittest.TestCase):
    def test_flagged_release_can_seed_then_verify_paused_handbook(self):
        import os
        helper = ROOT / "scripts/test_groups/historical_migration.py"
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, HOME=d, XDG_STATE_HOME=d, PYTHONPATH=str(ROOT),
                       SKILLTRACE_HANDBOOK_PILOT="0")
            for phase in ("seed", "verify"):
                result = subprocess.run([sys.executable, str(helper), "handbook", phase, d],
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                checks = json.loads(result.stdout)
                self.assertTrue(all(checks.values()), checks)
                if phase == "verify":
                    self.assertTrue(checks["historical-handbook-default-off"])
                    self.assertTrue(checks["historical-handbook-paused-data-byte-identical"])

class DocsGateTests(unittest.TestCase):
    def test_fenced_shell_comments_are_not_headings(self):
        self.assertEqual(docs.heading_levels(b"# Title\n```sh\n# comment\n```\n## Guide\n"),[1,2])
    def test_missing_translated_heading_is_blocking(self):
        files={}
        for name in ("getting-started","install","examples","workspace-management","managed-lifecycle","security","skill-trace","troubleshooting","alternatives","ci","vendir-integration","grok-environments","workspace-catalog","feature-flags","feedback","resource-scopes","skill-contract","integration-contract","source-identity"):
            files["docs/"+name+".md"]=b"# Title\n## Chapter"
            files["docs/zh-CN/"+name+".md"]=b"# Title\n## Chapter"
        docs.bilingual_pairs(files)
        files["docs/zh-CN/workspace-management.md"]=b"# Title"
        with self.assertRaisesRegex(ValueError,"heading mismatch"):docs.bilingual_pairs(files)

    def test_migration_notes_require_matching_version_and_nonempty_sections(self):
        def notes(lang):
            parent, *children = docs.MIGRATION_HEADINGS[lang]
            return ("# Candidate\n## " + parent + "\n" +
                    "".join("### " + child + "\nExplicit migration information.\n"
                            for child in children)).encode()
        files = {lang + "releases/next.md": notes(lang) for lang in docs.MIGRATION_HEADINGS}
        docs.migration_notes(files, "0.15.0")
        with self.assertRaisesRegex(ValueError, "missing deprecation"):
            docs.migration_notes(files, "0.16.0")
        files.update({lang + "releases/0.16.0.md": notes(lang) for lang in docs.MIGRATION_HEADINGS})
        docs.migration_notes(files, "0.16.0")
        path = "docs/zh-CN/releases/0.16.0.md"
        original = files[path]
        files[path] = original.replace(b"Explicit migration information.", b"")
        with self.assertRaisesRegex(ValueError, "empty migration subsection"):
            docs.migration_notes(files, "0.16.0")
        files[path] = b"```md\n" + original + b"```\n"
        with self.assertRaisesRegex(ValueError, "missing or duplicate migration heading"):
            docs.migration_notes(files, "0.16.0")
        del files[path]
        with self.assertRaisesRegex(ValueError, "missing deprecation"):
            docs.migration_notes(files, "0.16.0")

    def setUp(self):
        self.version="0.14.3";self.commit="a"*40
        paths=["releases/README.md","releases/0.14.3.md","install.md","getting-started.md"]
        self.manifest={"schema_version":1,"version":self.version,"commit":self.commit,"wheel_sha256":"b"*64,
                       "files":{lang+path:"c"*64 for lang in ("docs/","docs/zh-CN/") for path in paths}}
    def fetch(self,origin,path):
        html=b'<a href="/docs/releases/0.14.3">0.14.3</a> skills_auditor-0.14.3-py3-none-any.whl --branch v0.14.3'
        if path=="/docs-release.json":
            pages={lang+route:docs.sha(html) for lang in ("","/zh-cn") for route in ("/docs/releases/","/docs/releases/0.14.3","/docs/install","/docs/getting-started")}
            return json.dumps({"source":self.commit,"pages":pages}).encode()
        if path=="/release-docs-manifest.json":return json.dumps(self.manifest).encode()
        return html
    def test_exact_manifest_and_each_bilingual_page(self):
        rows=docs.site_check("https://example.test",self.manifest,self.fetch)
        self.assertEqual(len(rows),10)
        self.assertTrue(all(r["status"]=="PASS" for r in rows))
    def test_new_flags_docs_require_both_rendered_pages(self):
        self.manifest["files"]["docs/feature-flags.md"]="c"*64
        self.manifest["files"]["docs/zh-CN/feature-flags.md"]="c"*64
        rows=docs.site_check("https://example.test",self.manifest,self.fetch)
        self.assertEqual([r["path"] for r in rows if r["status"]=="BLOCKED"],
                         ["/docs/feature-flags","/zh-cn/docs/feature-flags"])
    def test_stale_native_render_or_missing_manifest_blocks(self):
        def stale(origin,path):
            if path=="/release-docs-manifest.json":raise FileNotFoundError()
            data=self.fetch(origin,path)
            if path=="/zh-cn/docs/install":return data+b" stale"
            return data
        rows=docs.site_check("https://example.test",self.manifest,stale)
        self.assertEqual([r["path"] for r in rows if r["status"]=="BLOCKED"],["/release-docs-manifest.json","/zh-cn/docs/install"])
        with self.assertRaises(ValueError):docs.site_check("http://example.test",self.manifest,self.fetch)


class EvidenceSetTests(unittest.TestCase):
    def test_exact_candidate_required_across_lanes(self):
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            commit="a"*40
            distribution=root/"release-docs-and-distribution-evidence"
            candidate=distribution/"candidate"
            candidate.mkdir(parents=True)
            wheel=candidate/"skills_auditor-0.14.4-py3-none-any.whl"
            with ZipFile(wheel,"w") as z:
                z.writestr("skills_auditor-0.14.4.dist-info/METADATA","Version: 0.14.4\n")
            sdist=candidate/"skills_auditor-0.14.4.tar.gz"
            sdist.write_bytes(b"source fixture")
            identity=evidence.record(candidate,commit)
            def save(path,value):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(value),encoding="utf-8")
            save(distribution/"docs/release-docs-manifest.json",{**identity,"sdist_sha256":evidence.digest(sdist)})
            lanes=[("release-logs-smoke",("build","smoke")),
                   ("release-logs-e2e-ubuntu-latest",("build","e2e")),
                   ("release-logs-e2e-macos-latest",("build","e2e")),
                   ("release-windows-native",("windows-native",)),
                   ("release-focused-upgrade",("upgrade-install","focused-upgrade"))]
            for lane,_ in lanes:
                save(root/lane/"candidate-wheel.json",identity)
            save(root/"release-native-transport/native-transport.json",{"status":"PASS","candidate_version":"0.14.4","wheel_sha256":identity["wheel_sha256"]})
            windows={"schema_version":"skilltrace-windows-native-gate/v1","status":"passed",
                     "wheel":{"sha256":identity["wheel_sha256"],"name":wheel.name},
                     "platform":"win32","python":"3.14.11",
                     "checks":[{"name":name,"passed":True} for name in sorted(evidence.WINDOWS_REQUIRED_CHECKS)],
                     "summary":{"passed":len(evidence.WINDOWS_REQUIRED_CHECKS),"failed":0,"total":len(evidence.WINDOWS_REQUIRED_CHECKS)}}
            save(root/"release-windows-native/windows-native.json",windows)
            stable=evidence.read(ROOT/"docs/release-migration-baselines.json")[-1]
            focused={"schema_version":"skilltrace-focused-upgrade-gate/v1","status":"passed",
                     "candidate_version":"0.14.4","candidate_wheel_sha256":identity["wheel_sha256"],
                     "old_wheel_sha256":stable["sha256"],"old_package_sha256":"a"*64,
                     "candidate_package_sha256":"b"*64,"candidate_cli_sha256":"c"*64,
                     "count":len(evidence.FOCUSED_REQUIRED_CHECKS),"checks":sorted(evidence.FOCUSED_REQUIRED_CHECKS),
                     "replay_identity":"different_package","native_agent_read":"unverified"}
            save(root/"release-focused-upgrade/focused-upgrade.json",focused)
            feedback={"schema_version":"skilltrace-feedback-workerd-gate/v1","status":"pass",
                      "wrangler_version":"4.169.1","error":None,
                      "source_sha256":{name:evidence.digest(ROOT/"services/feedback"/name) for name in evidence.FEEDBACK_SOURCE_FILES},
                      "checks":[{"id":name,"status":"pass"} for name in sorted(evidence.FEEDBACK_REQUIRED_CHECKS)]}
            save(root/"release-feedback-service/feedback-workerd.json",feedback)
            lanes.append(("release-feedback-service",("feedback-worker","feedback-workerd")))
            migration={ "status":"PASS","release_readiness":"PASS","candidate_version":"0.14.4",
                        "candidate_commit":commit,"candidate_sha256":identity["wheel_sha256"],
                        "latest_stable_tag":"v"+stable["version"],
                        "rows":[{**stable,"gate":upgrade.GATE,"status":"PASS",
                                 "checks":[{"name":name,"status":"PASS"} for name in sorted(upgrade.REQUIRED_CHECKS)]}]}
            ledger=evidence.read(ROOT/"docs/release-migration-baselines.json")
            for pin in ledger:
                checks=backup.REQUIRED | ({backup.PENDING} if pin["version"]=="0.14.2" else set())
                migration["rows"].append({**pin,"transition":"upgrade","status":"PASS",
                                          "checks":[{"name":name,"status":"PASS"} for name in sorted(checks)]})
            chain=[ledger[0]["version"]]+[b["version"] for b in ledger[1:] if tuple(map(int,b["version"].split(".")))<(0,14,4)]+["0.14.4"]
            migration["rows"].append({**ledger[0],"transition":"sequential: "+" → ".join(chain),"status":"PASS",
                                      "checks":[{"name":name,"status":"PASS"} for name in sorted(backup.REQUIRED)]})
            migration["backup_gate"]=backup.require(migration,ledger)
            for os in ("ubuntu-latest","macos-latest"):
                lane="release-migration-"+os
                save(root/lane/"migration.json",migration)
                lanes.append((lane,("build","registry","migration")))
            lanes.extend(("release-logs-unit-"+py,("unit","coverage")) for py in ("3.9","3.10","3.11","3.12","3.13","3.14"))
            lanes.extend([("release-logs-replica",("replica","turn")),
                          ("release-logs-compatibility",("contracts","install","compatibility")),
                          ("release-native-transport",("build","native-transport")),
                          ("release-docs-and-distribution-evidence",("build","distribution","markdown","docs"))])
            for lane,names in lanes:
                for name in names:
                    save(root/lane/(name+"-log.json"),{"status":"PASS","exit_code":0,"findings":[]})
            self.assertEqual(evidence.verify(root,commit)["status"],"PASS")
            win_path=root/"release-windows-native/windows-native.json"
            for variant in ({**windows,"status":"failed"}, {**windows,"wheel":{"sha256":"f"*64,"name":wheel.name}}, {**windows,"checks":[]}):
                save(win_path,variant)
                with self.assertRaisesRegex(ValueError,"native Windows candidate mismatch"):
                    evidence.verify(root,commit)
            save(win_path,windows)
            focused_path=root/"release-focused-upgrade/focused-upgrade.json"
            for variant in ({**focused,"old_wheel_sha256":"e"*64},{**focused,"checks":focused["checks"][:-1]},{**focused,"replay_identity":"same_package"}):
                save(focused_path,variant)
                with self.assertRaisesRegex(ValueError,"focused upgrade candidate mismatch"):
                    evidence.verify(root,commit)
            save(focused_path,focused)
            feedback_path=root/"release-feedback-service/feedback-workerd.json"
            for variant in ({**feedback,"source_sha256":{}},{**feedback,"status":"fail"},{**feedback,"checks":feedback["checks"][:-1]}):
                save(feedback_path,variant)
                with self.assertRaisesRegex(ValueError,"feedback Workerd source"):
                    evidence.verify(root,commit)
            save(feedback_path,feedback)
            # Even a nominal migration PASS cannot substitute for the required
            # process sentinel receipt; absence, wrong stable wheel, or a failed
            # fault/reader check must independently block the release summary.
            import copy
            path=root/"release-migration-macos-latest/migration.json"
            for variant in ("absent","missing-check","failed-check","wrong-stable","duplicate"):
                bad=copy.deepcopy(migration)
                row=bad["rows"][0]
                if variant=="absent": bad["rows"]=[]
                elif variant=="missing-check": row["checks"].pop()
                elif variant=="failed-check": row["checks"][0]["status"]="FAIL"
                elif variant=="wrong-stable": row["sha256"]="0"*64
                elif variant=="duplicate": bad["rows"].append(row)
                save(path,bad)
                with self.subTest(variant=variant), self.assertRaisesRegex(ValueError,"upgrade process-boundary"):
                    evidence.verify(root,commit)
            broken=copy.deepcopy(migration)
            broken["rows"][1]["checks"].pop()
            save(path,broken)
            with self.assertRaisesRegex(ValueError,"backup"):
                evidence.verify(root,commit)
            save(path,migration)
            save(root/"release-logs-e2e-macos-latest/candidate-wheel.json",{**identity,"wheel_sha256":"b"*64})
            with self.assertRaisesRegex(ValueError,"candidate mismatch"):
                evidence.verify(root,commit)
            save(root/"release-logs-e2e-macos-latest/candidate-wheel.json",identity)
            (root/"release-logs-compatibility/contracts-log.json").unlink()
            with self.assertRaises(FileNotFoundError):
                evidence.verify(root,commit)

import copy
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import release_dependency_inventory as d


class ReleaseDependencyInventoryTest(unittest.TestCase):
    def setUp(self):
        self.identity = {"version": "0.15.0", "commit": "a"*40, "wheel_sha256": "b"*64}
        self.receipts = []
        for os, minor in [("Linux", "3.9"), ("Linux", "3.10"), ("Linux", "3.11"),
                          ("Linux", "3.12"), ("Linux", "3.13"), ("Linux", "3.14"), ("Darwin", "3.12"), ("Windows", "3.14")]:
            for profile in ("runtime", "test"):
                n = ["markdown-it-py", "mdurl", "pyyaml"]
                if minor in ("3.9", "3.10"):
                    n.append("tomli")
                if profile == "test":
                    n.extend(["coverage", "jsonschema"])
                self.receipts.append({"candidate": self.identity, "platform": os, "python": minor+".1",
                                      "profile": profile, "components": [{"name": name, "version": "1.0"} for name in n],
                                      "edges": [{"parent": "skills-auditor", "dependency": name,
                                                 "declaration": name, "version": "1.0"} for name in n]})

    def test_exact_matrix(self):
        self.assertEqual(len(d.validate_receipts(self.receipts, self.identity)), 16)

    def test_missing_duplicate_wrong_candidate(self):
        with self.assertRaises(ValueError):
            d.validate_receipts(self.receipts[:-1], self.identity)
        with self.assertRaises(ValueError):
            d.validate_receipts(self.receipts + [self.receipts[0]], self.identity)
        changed = copy.deepcopy(self.receipts)
        changed[0]["candidate"]["wheel_sha256"] = "c"*64
        with self.assertRaises(ValueError):
            d.validate_receipts(changed, self.identity)

    def test_missing_conditional_or_transitive(self):
        for dependency in ["tomli", "mdurl"]:
            changed = copy.deepcopy(self.receipts)
            changed[0]["components"] = [c for c in changed[0]["components"] if c["name"] != dependency]
            changed[0]["edges"] = [c for c in changed[0]["edges"] if c["dependency"] != dependency]
            with self.assertRaises(ValueError):
                d.validate_receipts(changed, self.identity)

    def test_test_dependency_does_not_leak_and_version_preservation(self):
        changed = copy.deepcopy(self.receipts)
        changed[0]["components"].append({"name": "coverage", "version": "1.0"})
        with self.assertRaises(ValueError):
            d.validate_receipts(changed, self.identity)
        changed = copy.deepcopy(self.receipts)
        changed[1]["components"][0]["version"] = "2.0"
        changed[1]["edges"][0]["version"] = "2.0"
        with self.assertRaises(ValueError):
            d.validate_receipts(changed, self.identity)

    def test_security_gate_refuses_disabled_unknown_and_new_advisory(self):
        components = sorted({(c["name"], c["version"]) for p in self.receipts for c in p["components"]})
        report = {"schema": d.SCHEMA, "release_security_status": "PASS_BOUNDED",
                  "private_reporting": "VERIFIED_ENABLED", "candidate": self.identity,
                  "observed_profiles": self.receipts,
                  "observed_build": {"candidate": self.identity, "components": []},
                  "osv": {"status": "NO_KNOWN_FINDINGS", "queried": len(components),
                          "results": [{"name": n, "version": v, "advisories": []} for n, v in components]}}
        clean = lambda q: {"results": [{} for _ in q["queries"]]}
        self.assertTrue(d.require_security(report, {"enabled": True}, request=clean))
        for status in ({}, {"enabled": False}):
            with self.assertRaises(ValueError):
                d.require_security(report, status, request=clean)
        with self.assertRaises(ValueError):
            d.require_security(report, {"enabled": True}, request=lambda q: {
                "results": [{"vulns": [{"id": "GHSA-TEST"}]} for _ in q["queries"]]})
        changed = copy.deepcopy(report)
        changed["osv"]["results"].pop()
        with self.assertRaises(ValueError):
            d.require_security(changed, {"enabled": True}, request=clean)

    def test_osv_query_clean_or_findings_with_pagination(self):
        queries = []
        def query(payload):
            queries.append(payload)
            if len(queries) == 1:
                return {"results": [{"vulns": [{"id": "CVE-TEST-1"}], "next_page_token": "next"}, {}]}
            self.assertEqual(payload["queries"][0]["page_token"], "next")
            return {"results": [{"vulns": [{"id": "GHSA-TEST-2"}]}]}
        result = d.osv_query([("pyyaml", "6.0"), ("mdurl", "0.1")], request=query)
        self.assertEqual(result[0]["advisories"], ["CVE-TEST-1", "GHSA-TEST-2"])
        self.assertEqual(result[1]["advisories"], [])
        self.assertEqual(set(queries[0]["queries"][0]), {"package", "version"})

    def test_osv_incomplete_malformed_or_loop_is_not_clean(self):
        for q in (lambda _: {}, lambda _: {"results": []},
                  lambda _: {"results": [{"vulns": [{}]}]},
                  lambda _: {"results": [{"next_page_token": "loop"}]}):
            with self.assertRaises(ValueError):
                d.osv_query([("pyyaml", "6.0")], request=q)


if __name__ == "__main__":
    unittest.main()

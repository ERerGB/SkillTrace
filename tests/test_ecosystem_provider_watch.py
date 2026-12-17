import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
watch = importlib.import_module("ecosystem_provider_watch")
radar = importlib.import_module("weekly_ecosystem_radar")

NOW = "2026-12-17T19:39:00Z"
LATER = "2026-12-24T19:39:00Z"
SOURCE = watch.load_provider_sources()[0]
BODY = ("# Notion setup prompt\n\nVersion 0.0.7 includes optional reviewed setup changes.\n"
        + "\n".join(f"{i}. A stable official browser setup description carries supporting instructions." for i in range(4))).encode()


class ProviderWatchTests(unittest.TestCase):
    def test_catalog_loads_distinct_surfaces(self):
        rows = watch.load_provider_sources()
        self.assertGreaterEqual(len(rows), 11)
        self.assertIn("notion-local", {s["id"] for s in rows})
        self.assertIn("notion-api", {s["id"] for s in rows})
        self.assertTrue({"claude-org-library", "claude-code-sync", "claude-api-version-download"}
                        <= {s["id"] for s in rows})
        self.assertEqual(len(rows), len({s["id"] for s in rows}))

    def test_loader_rejects_misleading_url_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            for rows in ([SOURCE, SOURCE], [dict(SOURCE, url="https://developers.notion.com@example.net/a")]):
                path.write_text(json.dumps(rows), encoding="utf-8")
                with self.assertRaises(ValueError):
                    watch.load_provider_sources(path)

    def test_baseline_unchanged_changed_and_source_replacement(self):
        prior, messages = watch.observe_provider(NOW, None, SOURCE, lambda _: BODY)
        self.assertIn("baseline", messages[0])
        _, messages = watch.observe_provider(LATER, prior, SOURCE, lambda _: BODY)
        self.assertIn("No observed text change", messages[0])
        _, messages = watch.observe_provider(
            LATER, prior, SOURCE, lambda _: BODY + b"Review and defer a local edit.\n"
        )
        self.assertIn("Review before claiming shipped behavior", messages[0])
        self.assertIn("recipient review and recovery: 1", messages[1])
        _, messages = watch.observe_provider(
            LATER, prior, dict(SOURCE, url=SOURCE["url"] + "/new"), lambda _: BODY
        )
        self.assertIn("baseline", messages[0])

    def test_source_fetch_refuses_untrusted_hosts_and_redirects(self):
        with self.assertRaises(ValueError):
            watch.fetch_provider("http://developers.notion.com/private")
        with self.assertRaises(ValueError):
            watch.OfficialSourceRedirect().redirect_request(None, None, 302, "", {},
                                                             "https://example.net/a")

    def test_html_ignores_navigation_and_script_and_rejects_error_page(self):
        source = dict(SOURCE, format="html")
        raw = ("<nav><p>navigation noise</p></nav><script>private token</script>"
               + "<main><h1>Notion setup prompt</h1><p>Version 0.0.7.</p>"
               + "<p>" + "official documentation " * 15 + "</p></main>").encode()
        lines = watch.evidence_lines(raw, source)
        self.assertNotIn("navigation noise", lines)
        self.assertNotIn("private token", lines)
        with self.assertRaises(ValueError):
            watch.evidence_lines(b"<h1>Not found</h1>", source)

    def test_radar_uses_loader_and_retains_failed_provider_baseline(self):
        key = f"Provider watch: {SOURCE['id']}"
        second = dict(SOURCE, id="successful-test-source", url=SOURCE["url"] + "/second")
        prior, _ = watch.observe_provider(NOW, None, SOURCE, lambda _: BODY)

        def fetch(url):
            if url == second["url"]:
                return BODY
            raise TimeoutError("fixture only")

        def observed(now, _prior, *args):
            return {"at": now}, ["synthetic"]

        collectors = ("observe_catalog", "observe_features", "observe_names", "observe_activity",
                      "observe_repository", "observe_npm", "observe_playground")
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            prior_path = Path(tmp) / "previous.json"
            out = Path(tmp) / "output"
            prior_path.write_text(json.dumps({key: prior}), encoding="utf-8")
            for name in collectors:
                stack.enter_context(patch.object(radar, name, observed))
            stack.enter_context(patch.multiple(radar, PRIOR=prior_path, OUT=out, fetch_provider=fetch,
                                               load_provider_sources=lambda: [SOURCE, second]))
            radar.main()
            snapshot = json.loads((out / "snapshot.json").read_text())
            report = (out / "report.md").read_text()
            self.assertEqual(snapshot[key], prior)
            self.assertIn("previous successful baseline retained", report)
            self.assertIn("Provider watch: successful-test-source", snapshot)


if __name__ == "__main__":
    unittest.main()

"""The optional guide consumer preserves snapshot and failure boundaries."""

from __future__ import annotations

import importlib.util
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit


PATH = Path(__file__).parents[1] / "scripts" / "guide-stats-client.py"
SPEC = importlib.util.spec_from_file_location("guide_stats_client", PATH)
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)


def page(rows, cursor=None, generation="g1", status="healthy"):
    return {
        "schema_version": "skills-auditor-guide-stats/v1",
        "generated_at": "2026-11-20T02:00:00Z",
        "status": status,
        "watermark": {"generation": generation, "source_event_id": 42,
                      "source_report_id": 7,
                      "refreshed_at": "2026-11-20T02:00:00Z"},
        "from": "2026-11-19", "to": "2026-11-20",
        "rows": rows,
        "next_cursor": cursor,
    }


class Responses:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())


class GuideStatsClientTests(unittest.TestCase):
    def fetch(self, opener, **kwargs):
        options = {"start": "2026-11-19", "end": "2026-11-20", **kwargs}
        return client.fetch_statistics(
            "https://guide.example", "private-secret", "daily",
            open_url=opener, **options
        )

    def test_paginates_same_snapshot_and_preserves_stale_and_nulls(self):
        opener = Responses(page([{"count": None}], "next", status="stale"),
                           page([{"count": 0}], status="stale"))
        result = self.fetch(opener)
        self.assertEqual(result["rows"], [{"count": None}, {"count": 0}])
        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["page_count"], 2)
        self.assertEqual(result["watermark"]["generation"], "g1")
        self.assertEqual(result["export_query"], {"endpoint": "daily",
                                                "from": "2026-11-19", "to": "2026-11-20"})
        self.assertEqual(parse_qs(urlsplit(opener.requests[1].full_url).query)["cursor"], ["next"])
        self.assertEqual(opener.requests[0].get_header("Authorization"), "Bearer private-secret")
        self.assertNotIn("private-secret", opener.requests[0].full_url)

    def test_expired_snapshot_discards_partial_rows_before_bounded_restart(self):
        expired = HTTPError("https://guide.example", 409, "Conflict", {},
                            io.BytesIO(b'{"error":"snapshot_expired"}'))
        opener = Responses(page([{"count": 99}], "next"), expired,
                           page([{"count": 2}], generation="g2"))
        result = self.fetch(opener)
        self.assertEqual(result["rows"], [{"count": 2}])
        self.assertEqual(result["watermark"]["generation"], "g2")
        self.assertNotIn("cursor", parse_qs(urlsplit(opener.requests[2].full_url).query))

    def test_changed_watermark_without_expiry_response_fails(self):
        opener = Responses(page([], "next"), page([], generation="g2"))
        with self.assertRaisesRegex(client.StatsError, "snapshot changed"):
            self.fetch(opener)

    def test_repeated_expiry_stops_after_one_restart(self):
        def expired():
            return HTTPError("https://guide.example", 409, "Conflict", {},
                             io.BytesIO(b'{"error":"snapshot_expired"}'))
        opener = Responses(expired(), expired())
        with self.assertRaisesRegex(client.StatsError, "repeatedly expired"):
            self.fetch(opener)
        self.assertEqual(len(opener.requests), 2)

    def test_repeated_cursor_and_page_budget_fail_without_partial_success(self):
        with self.assertRaisesRegex(client.StatsError, "repeated cursor"):
            self.fetch(Responses(page([], "same"), page([], "same")))
        with self.assertRaisesRegex(client.StatsError, "page limit"):
            self.fetch(Responses(page([], "next")), max_pages=1)

    def test_unavailable_and_network_errors_never_become_zero(self):
        unavailable = HTTPError("https://guide.example", 503, "Unavailable", {},
                                io.BytesIO(b'{"status":"unavailable","rows":null}'))
        with self.assertRaisesRegex(client.StatsError, "HTTP 503"):
            self.fetch(Responses(unavailable))
        with self.assertRaisesRegex(client.StatsError, "request failed") as raised:
            self.fetch(Responses(URLError("private-secret")))
        self.assertNotIn("private-secret", str(raised.exception))

    def test_incompatible_schema_and_missing_rows_fail(self):
        wrong = page([])
        wrong["schema_version"] = "unexpected/v2"
        missing = page([])
        del missing["rows"]
        for payload in (wrong, missing, page(["invalid-row"]), page([{"count": float("nan")}])):
            with self.subTest(payload=payload), self.assertRaises(client.StatsError):
                self.fetch(Responses(payload))

    def test_rejects_unsafe_base_urls_and_bad_date_ranges_before_network(self):
        for base in ("http://guide.example", "https://user:secret@guide.example",
                     "https://guide.example?token=secret", "https://guide.example/#token"):
            with self.subTest(base=base), self.assertRaises(client.StatsError):
                client.fetch_statistics(base, "token", "health", open_url=Responses())
        with self.assertRaisesRegex(client.StatsError, "date"):
            self.fetch(Responses(), start="invalid")

    def test_health_is_preserved_without_inventing_counts(self):
        health = page([], status="stale")
        for key in ("rows", "next_cursor", "from", "to"):
            del health[key]
        health["latest_event_at"] = None
        result = client.fetch_statistics("https://guide.example", "token", "health",
                                         open_url=Responses(health))
        self.assertEqual(result, health)
        self.assertNotIn("rows", result)

    def test_health_503_preserves_unavailable_metadata(self):
        health = {"status": "unavailable", "watermark": None,
                  "schema_version": client.SCHEMA,
                  "generated_at": "2026-11-20T02:00:00Z",
                  "reason": "no_successful_refresh"}
        response = HTTPError("https://guide.example", 503, "Unavailable", {},
                             io.BytesIO(json.dumps(health).encode()))
        result = client.fetch_statistics("https://guide.example", "token", "health",
                                         open_url=Responses(response))
        self.assertEqual(result, health)

    def test_invalid_health_schema_and_watermarks_never_become_healthy(self):
        for health in ({"status": "healthy"},
                       {**page([]), "schema_version": "unexpected/v2"},
                       {**page([]), "watermark": {"generation": "g1"}},
                       {**page([]), "generated_at": "invalid"},
                       {**page([]), "watermark": {**page([])["watermark"], "source_event_id": True}}):
            with self.subTest(health=health), self.assertRaises(client.StatsError):
                client.fetch_statistics("https://guide.example", "token", "health",
                                         open_url=Responses(health))
        malformed = HTTPError("https://guide.example", 503, "Unavailable", {},
                              io.BytesIO(b'{"status":"unavailable"}'))
        with self.assertRaises(client.StatsError):
            client.fetch_statistics("https://guide.example", "token", "health",
                                     open_url=Responses(malformed))

    def test_missing_or_changed_response_scope_is_not_relabelled_as_requested(self):
        for wrong in ({**page([]), "from": "2026-10-01"},
                      {key: value for key, value in page([]).items() if key != "to"}):
            with self.subTest(payload=wrong), self.assertRaisesRegex(client.StatsError, "date scope"):
                self.fetch(Responses(wrong))
        with self.assertRaisesRegex(client.StatsError, "date scope"):
            self.fetch(Responses(page([], "next"), {**page([]), "to": "2026-11-21"}))

    def test_redirects_are_not_followed_with_credentials(self):
        handler = client.NoRedirect()
        with self.assertRaises(HTTPError):
            handler.redirect_request(None, None, 302, "Found", {}, "https://other.example")

    def test_cli_retains_stale_health_json_and_nonzero_status(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        health = {"status": "stale", "watermark": None}
        with patch.object(client, "fetch_statistics", return_value=health), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = client.main(["health", "--base-url", "https://guide.example"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout.getvalue()), health)
        self.assertEqual(stderr.getvalue(), "")

    def test_cli_failed_export_does_not_emit_partial_json_or_token(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(client.os, "environ", {"GUIDE_STATS_TOKEN": "private-secret"}), \
                patch.object(client, "fetch_statistics", side_effect=client.StatsError("request failed")), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = client.main(["daily", "--base-url", "https://guide.example",
                                "--from", "2026-11-19", "--to", "2026-11-20"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertNotIn("private-secret", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

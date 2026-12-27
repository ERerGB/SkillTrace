#!/usr/bin/env python3
"""Read guide statistics without installing a package or disclosing credentials."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SCHEMA = "skills-auditor-guide-stats/v1"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class StatsError(Exception):
    """A safe diagnostic that contains no response body or credentials."""


class SnapshotExpired(StatsError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        raise HTTPError(new_url, code, "redirect refused", headers, None)


def _base_url(value):
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise StatsError("base URL is invalid") from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")):
        raise StatsError("base URL must be an HTTPS origin without credentials, path, query or fragment")
    return value.rstrip("/")


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        raise StatsError("statistics timestamps must be UTC ISO timestamps") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise StatsError("statistics timestamps must be UTC ISO timestamps")
    return parsed


def _validate_envelope(payload):
    if (payload.get("schema_version") != SCHEMA
            or payload.get("status") not in ("healthy", "stale", "unavailable")):
        raise StatsError("statistics schema or status is invalid")
    generated = _timestamp(payload.get("generated_at"))
    watermark = payload.get("watermark")
    if payload["status"] == "unavailable" and watermark is None:
        if "watermark" not in payload:
            raise StatsError("statistics watermark is missing")
        return
    if (not isinstance(watermark, dict)
            or not isinstance(watermark.get("generation"), str)
            or not watermark["generation"]
            or any(type(watermark.get(key)) is not int or watermark[key] < 0
                   for key in ("source_event_id", "source_report_id"))):
        raise StatsError("statistics watermark is invalid")
    if _timestamp(watermark.get("refreshed_at")) > generated:
        raise StatsError("statistics refresh timestamp is newer than response")


def _read_json(response):
    raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise StatsError("statistics response exceeds the size limit")
    try:
        def reject_constant(_value):
            raise ValueError("non-finite JSON value")
        payload = json.loads(raw, parse_constant=reject_constant)
    except (ValueError, UnicodeDecodeError) as error:
        raise StatsError("statistics response is not valid JSON") from error
    if not isinstance(payload, dict):
        raise StatsError("statistics response must be an object")
    return payload


def _request(url, token, timeout, open_url, *, health=False):
    request = Request(url, headers={"Authorization": "Bearer " + token,
                                    "Accept": "application/json"}, method="GET")
    try:
        with open_url(request, timeout=timeout) as response:
            return _read_json(response)
    except HTTPError as error:
        if error.code == 409 or (health and error.code == 503):
            try:
                body = _read_json(error)
            except (StatsError, OSError):
                body = {}
            if body.get("error") == "snapshot_expired":
                raise SnapshotExpired("statistics snapshot expired") from None
            if health and error.code == 503 and body.get("status") in ("stale", "unavailable"):
                return body
        raise StatsError("statistics unavailable (HTTP %d); no partial export produced" % error.code) from None
    except (URLError, OSError, TimeoutError):
        raise StatsError("statistics request failed; no partial export produced") from None


def fetch_statistics(base_url, token, endpoint, *, start=None, end=None,
                     timeout=15, max_pages=100, max_restarts=1, open_url=None):
    """Return one complete snapshot, or raise rather than export partial counts.

    ``open_url`` is an injectable transport for tests. The normal transport refuses
    redirects so an API redirect cannot forward the bearer token to another host.
    """
    base = _base_url(base_url)
    if not token or any(character.isspace() for character in token):
        raise StatsError("a nonempty bearer token without whitespace is required")
    if endpoint not in ("daily", "journeys", "health"):
        raise StatsError("endpoint must be daily, journeys or health")
    if not 1 <= max_pages <= 1000 or not 0 <= max_restarts <= 3 or not 0 < timeout <= 120:
        raise StatsError("invalid request, page or restart limit")
    transport = open_url or build_opener(NoRedirect()).open
    if endpoint == "health":
        payload = _request(base + "/api/v1/health", token, timeout, transport, health=True)
        _validate_envelope(payload)
        return payload
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError):
        raise StatsError("from and to dates must use YYYY-MM-DD") from None
    if first > last:
        raise StatsError("from date must not follow to date")
    params = {"from": first.isoformat(), "to": last.isoformat(), "limit": 100}

    for attempt in range(max_restarts + 1):
        cursor = None
        seen = set()
        combined = None
        try:
            for page_number in range(1, max_pages + 1):
                query = dict(params)
                if cursor is not None:
                    query["cursor"] = cursor
                page = _request(base + "/api/v1/stats/" + endpoint + "?" + urlencode(query),
                                token, timeout, transport)
                _validate_envelope(page)
                if (page.get("status") not in ("healthy", "stale")
                        or not isinstance(page.get("rows"), list)
                        or any(not isinstance(row, dict) for row in page["rows"])
                        or "next_cursor" not in page):
                    raise StatsError("statistics schema, availability or pagination contract is invalid")
                if page.get("from") != params["from"] or page.get("to") != params["to"]:
                    raise StatsError("statistics response date scope differs from requested scope")
                if combined is None:
                    combined = dict(page)
                    combined["rows"] = list(page["rows"])
                else:
                    if page["watermark"] != combined["watermark"]:
                        raise StatsError("statistics snapshot changed between pages")
                    combined["rows"].extend(page["rows"])
                    if page["status"] == "stale":
                        combined["status"] = "stale"
                cursor = page["next_cursor"]
                if cursor is None:
                    combined["next_cursor"] = None
                    combined["page_count"] = page_number
                    combined["export_query"] = {"endpoint": endpoint,
                                                 "from": first.isoformat(),
                                                 "to": last.isoformat()}
                    return combined
                if not isinstance(cursor, str) or not cursor or len(cursor) > 4096:
                    raise StatsError("statistics next cursor is invalid")
                if cursor in seen:
                    raise StatsError("statistics returned a repeated cursor")
                seen.add(cursor)
            raise StatsError("statistics page limit reached; no partial export produced")
        except SnapshotExpired:
            if attempt == max_restarts:
                raise StatsError("statistics snapshot repeatedly expired; retry the export later") from None
    raise StatsError("statistics export did not complete")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", choices=("daily", "journeys", "health"))
    parser.add_argument("--base-url", required=True, help="HTTPS guide service origin")
    parser.add_argument("--from", dest="start", help="inclusive UTC date")
    parser.add_argument("--to", dest="end", help="inclusive UTC date")
    parser.add_argument("--token-env", default="GUIDE_STATS_TOKEN", help="environment variable containing the read-only token")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--max-pages", type=int, default=100)
    args = parser.parse_args(argv)
    try:
        result = fetch_statistics(args.base_url, os.environ.get(args.token_env, ""), args.endpoint,
                                  start=args.start, end=args.end, timeout=args.timeout,
                                  max_pages=args.max_pages)
    except StatsError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "healthy" else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Convert one complete journey API snapshot plus historical health evidence."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from feasibility import SCHEMA, count, timestamp

API_SCHEMA = "skills-auditor-guide-stats/v1"
HISTORY_SCHEMA = "skills-auditor-guide-coverage-evidence/v1"
FIELDS = {
    "eligible_journeys": "eligible_matured_journeys",
    "actual_audit_reported_journeys": "eligible_matured_actual_audit_reported_journeys",
    "actual_audit_completed_journeys": "eligible_matured_actual_audit_completed_journeys",
}


def prepare(snapshot, history, start, end, revision):
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != API_SCHEMA:
        raise ValueError("unsupported statistics schema")
    if not isinstance(history, dict) or history.get("schema_version") != HISTORY_SCHEMA:
        raise ValueError("unsupported historical coverage schema")
    if snapshot.get("next_cursor") is not None:
        raise ValueError("complete snapshot required; fetch every page using one watermark")
    if snapshot.get("status") != "healthy":
        raise ValueError("statistics snapshot must be healthy; preserve failed export as missing evidence")
    if history.get("data_kind") not in ("observed", "synthetic"):
        raise ValueError("history must declare observed or synthetic data_kind")
    if not isinstance(revision, str) or not revision:
        raise ValueError("explicit content revision required")
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    if start > end or (end - start).days >= 31:
        raise ValueError("select 1 to 31 consecutive cohort days")
    query = snapshot.get("export_query")
    if not isinstance(query, dict) or query.get("endpoint") != "journeys":
        raise ValueError("complete journey export must record its query scope")
    query_start, query_end = date.fromisoformat(query["from"]), date.fromisoformat(query["to"])
    if not query_start <= start <= end <= query_end:
        raise ValueError("export query does not cover the requested cohort window")
    if history.get("content_revision") != revision:
        raise ValueError("historical coverage must identify the selected content revision")
    watermark = snapshot.get("watermark")
    if not isinstance(watermark, dict) or not watermark.get("generation"):
        raise ValueError("snapshot watermark required")
    generated = timestamp(watermark.get("refreshed_at"), "watermark.refreshed_at")
    response_at = timestamp(snapshot.get("generated_at"), "generated_at")
    checked = timestamp(history.get("collection_checked_at"), "collection_checked_at")
    if generated > response_at or checked > response_at:
        raise ValueError("inconsistent snapshot and coverage timestamps")
    history_rows = history.get("days")
    rows = snapshot.get("rows")
    if not isinstance(history_rows, list) or not isinstance(rows, list):
        raise ValueError("history days and statistics rows must be arrays")
    history_by_day = {}
    for row in history_rows:
        day = row["cohort_date"]
        if day in history_by_day: raise ValueError("duplicate history date")
        history_by_day[day] = row
    grouped = {}
    day = start
    while day <= end:
        key = day.isoformat()
        coverage = history_by_day.get(key, {})
        healthy = coverage.get("status") == "healthy"
        grouped[key] = {"cohort_date": key, "status": coverage.get("status", "unavailable"),
                        "known_test_excluded": coverage.get("known_test_excluded") is True,
                        **{field: 0 if healthy else None for field in FIELDS}}
        day += timedelta(days=1)
    seen = set()
    for row in rows:
        if not isinstance(row, dict): raise ValueError("each statistics row must be an object")
        if row.get("traffic_scope") != "organic" or row.get("content_revision") != revision:
            continue
        key = row.get("cohort_date")
        if key not in grouped: continue
        identity = (key, row.get("first_actual_audit"), row.get("completed_stage_mask"),
                    row.get("completed_stage_path"))
        if identity in seen: raise ValueError("duplicate aggregate row; do not merge different snapshots")
        seen.add(identity)
        values = {field: count(row.get(source), source) for field, source in FIELDS.items()}
        if not values["actual_audit_completed_journeys"] <= values["actual_audit_reported_journeys"] <= values["eligible_journeys"]:
            raise ValueError("inconsistent eligible cohort counts")
        for field, value in values.items():
            if grouped[key][field] is not None: grouped[key][field] += value
    return {"schema_version": SCHEMA, "data_kind": history["data_kind"],
            "generated_at": response_at.isoformat(),
            "refreshed_at": generated.isoformat(),
            "collection_checked_at": checked.isoformat(),
            "collection_status": history.get("collection_status", "unavailable"),
            "report_window_hours": 24,
            "source": {"schema_version": API_SCHEMA, "watermark": watermark,
                       "content_revision": revision, "traffic_scope": "organic"},
            "days": list(grouped.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("history", type=Path)
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--to", dest="end", required=True)
    parser.add_argument("--content-revision", required=True)
    args = parser.parse_args()
    try:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        history = json.loads(args.history.read_text(encoding="utf-8"))
        result = prepare(snapshot, history, args.start, args.end, args.content_revision)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

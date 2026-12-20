CREATE TABLE guide_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 event_id TEXT NOT NULL UNIQUE,
 occurred_at TEXT NOT NULL,
 environment TEXT NOT NULL CHECK(environment IN ('local','staging','production')),
 traffic_scope TEXT NOT NULL CHECK(traffic_scope IN ('organic','synthetic')),
 route TEXT NOT NULL,
 stage TEXT NOT NULL,
 representation TEXT NOT NULL,
 method TEXT NOT NULL,
 response_status INTEGER NOT NULL,
 ua_hint TEXT NOT NULL,
 prefetch_hint INTEGER NOT NULL,
 content_revision TEXT NOT NULL,
 journey_id TEXT
);
CREATE INDEX guide_events_time ON guide_events(occurred_at);
CREATE TABLE guide_journeys (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 journey_id TEXT NOT NULL UNIQUE,
 request_hash TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL,
 expires_at TEXT NOT NULL,
 first_actual_audit TEXT NOT NULL CHECK(first_actual_audit IN ('yes','no','unknown')),
 traffic_scope TEXT NOT NULL CHECK(traffic_scope IN ('organic','synthetic')),
 content_revision TEXT NOT NULL
);
CREATE TABLE guide_credentials (
 token_hash TEXT PRIMARY KEY,
 journey_id TEXT NOT NULL UNIQUE,
 expires_at TEXT NOT NULL
);
CREATE TABLE guide_reports (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 report_id TEXT NOT NULL UNIQUE,
 journey_id TEXT NOT NULL,
 received_at TEXT NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('install','demo','actual_audit','repair')),
 outcome TEXT NOT NULL CHECK(outcome IN ('complete','failed','skipped','not_needed')),
 package_version TEXT NOT NULL,
 evidence TEXT NOT NULL DEFAULT 'voluntary_self_report'
);
CREATE INDEX guide_reports_journey ON guide_reports(journey_id);
CREATE TABLE guide_daily (
 key TEXT PRIMARY KEY,
 date TEXT NOT NULL,
 row_json TEXT NOT NULL
);
CREATE INDEX guide_daily_date ON guide_daily(date);
CREATE TABLE guide_cohorts (
 key TEXT PRIMARY KEY,
 date TEXT NOT NULL,
 row_json TEXT NOT NULL
);
CREATE INDEX guide_cohorts_date ON guide_cohorts(date);
CREATE TABLE guide_health (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 generation TEXT NOT NULL,
 refreshed_at TEXT NOT NULL,
 source_event_id INTEGER NOT NULL,
 source_report_id INTEGER NOT NULL,
 source_journey_id INTEGER NOT NULL,
 source_event_count INTEGER NOT NULL,
 aggregated_event_count INTEGER NOT NULL,
 latest_event_at TEXT,
 retention_at TEXT NOT NULL
);
CREATE TABLE guide_refresh_guard (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 monotonic INTEGER NOT NULL CHECK(monotonic=1)
);

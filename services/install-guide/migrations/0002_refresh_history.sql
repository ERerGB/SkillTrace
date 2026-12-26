CREATE TABLE IF NOT EXISTS guide_refresh_history (
  generation TEXT PRIMARY KEY,
  refreshed_at TEXT NOT NULL,
  content_revision TEXT NOT NULL,
  source_event_count INTEGER NOT NULL,
  aggregated_event_count INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS guide_refresh_history_time ON guide_refresh_history(refreshed_at);

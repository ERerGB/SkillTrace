// Storage contract shared by the SQLite-backed Durable Object and local SQL tests.
const GLOBAL_LIMIT = 100;
const SOURCE_LIMIT = 5;
const RETENTION_DAYS = 30;
const PAGE = 20;

export const SCHEMA = `
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY CHECK(length(report_id)=64),
  received_at TEXT NOT NULL CHECK(length(received_at)=20),
  day TEXT NOT NULL CHECK(length(day)=10),
  report_json TEXT NOT NULL CHECK(length(CAST(report_json AS BLOB))<=4096)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reports_received_at ON reports(received_at,report_id);
CREATE TABLE IF NOT EXISTS daily_limits (
  day TEXT NOT NULL CHECK(length(day)=10),
  bucket TEXT NOT NULL CHECK(length(bucket)<=64),
  used INTEGER NOT NULL CHECK(used>=0 AND used<=100),
  PRIMARY KEY(day,bucket)
) WITHOUT ROWID;
`;

const receipt = (row, status) => ({ schema_version: "skilltrace-feedback-receipt/v1",
  report_id: row.report_id, received_at: row.received_at, status });

export class InboxStore {
  constructor(storage) {
    this.storage = storage;
    this.sql = storage.sql;
    for (const statement of SCHEMA.split(";").filter(s => s.trim())) this.sql.exec(statement);
  }

  get(id) {
    return this.sql.exec("SELECT report_id,received_at FROM reports WHERE report_id=?", id).toArray()[0];
  }

  used(day, bucket) {
    return this.sql.exec("SELECT used FROM daily_limits WHERE day=? AND bucket=?", day, bucket).toArray()[0]?.used || 0;
  }

  increment(day, bucket) {
    this.sql.exec("INSERT INTO daily_limits(day,bucket,used) VALUES(?,?,1) ON CONFLICT(day,bucket) DO UPDATE SET used=used+1", day, bucket);
  }

  admit(id, received, day, sourceTag, reportJson) {
    // One inbox is the coordination atom: global admission bound and idempotency
    // must use one serialized transaction. All related storage operations are sync.
    return this.storage.transactionSync(() => {
      const existing = this.get(id);
      if (existing) return receipt(existing, "already_received");
      if (this.used(day, "all") >= GLOBAL_LIMIT || this.used(day, sourceTag) >= SOURCE_LIMIT) return null;
      this.sql.exec("INSERT INTO reports(report_id,received_at,day,report_json) VALUES(?,?,?,?)", id, received, day, reportJson);
      this.increment(day, "all");
      this.increment(day, sourceTag);
      return receipt({ report_id: id, received_at: received }, "accepted");
    });
  }

  list(before) {
    // Only the Worker’s separately authorized admin route can reach this RPC.
    // Do not include rate bucket identifiers or any internal state in the output.
    let rows;
    if (before) {
      const anchor = this.get(before);
      if (!anchor) return { status: "cursor_missing", reports: [], next_cursor: null };
      rows = this.sql.exec("SELECT report_id,received_at,report_json FROM reports WHERE (received_at,report_id)<(?,?) ORDER BY received_at DESC,report_id DESC LIMIT ?",
        anchor.received_at, anchor.report_id, PAGE + 1).toArray();
    } else {
      rows = this.sql.exec("SELECT report_id,received_at,report_json FROM reports ORDER BY received_at DESC,report_id DESC LIMIT ?", PAGE + 1).toArray();
    }
    const reports = rows.slice(0, PAGE).map(row => ({ report_id: row.report_id, received_at: row.received_at, report: JSON.parse(row.report_json) }));
    return { status: "ok", reports, next_cursor: rows.length > PAGE ? reports[PAGE - 1].report_id : null };
  }

  prune(time) {
    const cutoff = new Date(time - RETENTION_DAYS * 86400000).toISOString().slice(0, 19) + "Z";
    const rateCutoff = new Date(time - 2 * 86400000).toISOString().slice(0, 10);
    this.storage.transactionSync(() => {
      this.sql.exec("DELETE FROM reports WHERE received_at<?", cutoff);
      this.sql.exec("DELETE FROM daily_limits WHERE day<?", rateCutoff);
    });
  }
}

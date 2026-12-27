export const DAY = 86400000;
export const SCHEMA = "skills-auditor-guide-stats/v1";
export async function digest(value) {
  return [
    ...new Uint8Array(
      await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)),
    ),
  ]
    .map((x) => x.toString(16).padStart(2, "0"))
    .join("");
}
export async function secretMatches(value, expected) {
  if (!expected || !value) return false;
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)),
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(expected)),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}
export function statement(db, sql, values = []) {
  return db.prepare(sql).bind(...values);
}
export async function run(db, sql, values = []) {
  const r = await statement(db, sql, values).run();
  if (r.success !== true) throw Error("sink_rejected");
  return r;
}
export async function refresh(env, now = new Date()) {
  const at = now.toISOString(),
    cutoff = new Date(
      new Date(now - DAY * 30).setUTCHours(0, 0, 0, 0),
    ).toISOString();
  // Change month from day 1, then clamp to its last day. setUTCMonth on
  // March 31 would otherwise overflow a February target into March.
  const aggregateCutoff = new Date(now);
  const requestedDay = aggregateCutoff.getUTCDate();
  aggregateCutoff.setUTCDate(1);
  aggregateCutoff.setUTCMonth(aggregateCutoff.getUTCMonth() - 13);
  const targetLastDay = new Date(
    Date.UTC(
      aggregateCutoff.getUTCFullYear(),
      aggregateCutoff.getUTCMonth() + 1,
      0,
    ),
  ).getUTCDate();
  aggregateCutoff.setUTCDate(Math.min(requestedDay, targetLastDay));
  const bounds = await env.DB.prepare(
    "SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='guide_events'),0) AS event_id,COALESCE((SELECT seq FROM sqlite_sequence WHERE name='guide_reports'),0) AS report_id,COALESCE((SELECT seq FROM sqlite_sequence WHERE name='guide_journeys'),0) AS journey_id",
  ).first();
  const generation = crypto.randomUUID();
  const eventRows = `SELECT substr(occurred_at,1,10) date,route,stage,representation,method,response_status,ua_hint,prefetch_hint,content_revision,traffic_scope,COUNT(*) count FROM guide_events WHERE id<=? AND occurred_at>=? AND occurred_at<=? GROUP BY 1,2,3,4,5,6,7,8,9,10`;
  const cohortRows = `WITH j AS (SELECT j.*,COALESCE((SELECT group_concat(stage,'>') FROM (SELECT stage,MIN(received_at) t FROM guide_reports p WHERE p.journey_id=j.journey_id AND p.id<=${Number(bounds.report_id)} AND p.outcome='complete' GROUP BY stage ORDER BY t,stage)),'none') completed_stage_path,MIN(CASE WHEN r.stage='install' AND r.outcome='complete' THEN r.received_at END) installed_at,MIN(CASE WHEN r.stage='demo' AND r.outcome='complete' THEN r.received_at END) demo_at,MIN(CASE WHEN r.stage='actual_audit' AND r.outcome='complete' THEN r.received_at END) audit_at,MIN(CASE WHEN r.stage='repair' AND r.outcome='complete' THEN r.received_at END) repair_at,MAX(CASE WHEN r.stage='install' AND r.outcome='complete' THEN 1 ELSE 0 END) installed,MAX(CASE WHEN r.stage='demo' AND r.outcome='complete' THEN 1 ELSE 0 END) demo_completed,MAX(CASE WHEN r.stage='actual_audit' THEN 1 ELSE 0 END) audit_reported,MAX(CASE WHEN r.stage='actual_audit' AND r.outcome='complete' THEN 1 ELSE 0 END) audit_completed,MAX(CASE WHEN r.stage='repair' AND r.outcome='complete' THEN 1 ELSE 0 END) repair_completed,MAX(CASE WHEN r.stage='repair' AND r.outcome='not_needed' THEN 1 ELSE 0 END) repair_not_needed FROM guide_journeys j LEFT JOIN guide_reports r ON r.journey_id=j.journey_id AND r.id<=? WHERE j.id<=? AND j.created_at>=? AND j.created_at<=? GROUP BY j.id)
 SELECT substr(created_at,1,10) cohort_date,traffic_scope,content_revision,first_actual_audit,COUNT(*) journeys,SUM(first_actual_audit='yes') eligible_journeys,SUM(expires_at<=?) matured_journeys,SUM(first_actual_audit='yes' AND expires_at<=?) eligible_matured_journeys,SUM(installed) install_completed_journeys,SUM(demo_completed) demo_completed_journeys,SUM(audit_reported) actual_audit_reported_journeys,SUM(audit_completed) actual_audit_completed_journeys,SUM(repair_completed) repair_completed_journeys,SUM(repair_not_needed) repair_not_needed_journeys,SUM(first_actual_audit='yes' AND expires_at<=? AND audit_reported=1) eligible_matured_actual_audit_reported_journeys,SUM(first_actual_audit='yes' AND expires_at<=? AND audit_completed=1) eligible_matured_actual_audit_completed_journeys,CAST(installed AS TEXT)||CAST(demo_completed AS TEXT)||CAST(audit_completed AS TEXT)||CAST(repair_completed AS TEXT) AS completed_stage_mask,completed_stage_path,SUM(CASE WHEN installed_at IS NOT NULL THEN MAX(0,ROUND((julianday(installed_at)-julianday(created_at))*86400)) ELSE 0 END) install_completion_seconds_total,SUM(CASE WHEN demo_at IS NOT NULL THEN MAX(0,ROUND((julianday(demo_at)-julianday(created_at))*86400)) ELSE 0 END) demo_completion_seconds_total,SUM(CASE WHEN audit_at IS NOT NULL THEN MAX(0,ROUND((julianday(audit_at)-julianday(created_at))*86400)) ELSE 0 END) actual_audit_completion_seconds_total,SUM(CASE WHEN repair_at IS NOT NULL THEN MAX(0,ROUND((julianday(repair_at)-julianday(created_at))*86400)) ELSE 0 END) repair_completion_seconds_total FROM j GROUP BY 1,2,3,4,17,18`;
  const eventFields = [
    "date",
    "route",
    "stage",
    "representation",
    "method",
    "response_status",
    "ua_hint",
    "prefetch_hint",
    "content_revision",
    "traffic_scope",
    "count",
  ];
  const cohortFields = [
    "cohort_date",
    "traffic_scope",
    "content_revision",
    "first_actual_audit",
    "journeys",
    "eligible_journeys",
    "matured_journeys",
    "eligible_matured_journeys",
    "install_completed_journeys",
    "demo_completed_journeys",
    "actual_audit_reported_journeys",
    "actual_audit_completed_journeys",
    "repair_completed_journeys",
    "repair_not_needed_journeys",
    "eligible_matured_actual_audit_reported_journeys",
    "eligible_matured_actual_audit_completed_journeys",
    "completed_stage_mask",
    "completed_stage_path",
    "install_completion_seconds_total",
    "demo_completion_seconds_total",
    "actual_audit_completion_seconds_total",
    "repair_completion_seconds_total",
  ];
  const obj = (fields) =>
    `json_object(${fields.map((k) => `'${k}',${k}`).join(",")})`;
  const batch = [
    // All refresh writes form one D1 transaction. A delayed refresh may not replace
    // a newer watermark or observation time; CHECK failure rolls back this batch.
    statement(
      env.DB,
      "INSERT INTO guide_refresh_guard VALUES(1, CASE WHEN EXISTS(SELECT 1 FROM guide_health WHERE refreshed_at>? OR source_event_id>? OR source_report_id>? OR source_journey_id>?) THEN 0 ELSE 1 END)",
      [at, bounds.event_id, bounds.report_id, bounds.journey_id],
    ),
    statement(env.DB, "DELETE FROM guide_daily WHERE date>=?", [
      cutoff.slice(0, 10),
    ]),
    statement(
      env.DB,
      `INSERT INTO guide_daily(key,date,row_json) SELECT json_array('http_request',${eventFields.slice(0, -1).join(",")}),date,json_patch(${obj(eventFields)},json_object('record_type','http_request','outcome',NULL)) FROM (${eventRows})`,
      [bounds.event_id, cutoff, at],
    ),
    statement(
      env.DB,
      `INSERT INTO guide_daily(key,date,row_json) SELECT json_array('self_report',substr(r.received_at,1,10),r.stage,r.outcome,j.traffic_scope,j.content_revision),substr(r.received_at,1,10),json_object('date',substr(r.received_at,1,10),'record_type','self_report','stage',r.stage,'outcome',r.outcome,'traffic_scope',j.traffic_scope,'content_revision',j.content_revision,'count',COUNT(*),'evidence','voluntary_self_report') FROM guide_reports r JOIN guide_journeys j ON j.journey_id=r.journey_id WHERE r.id<=? AND r.received_at>=? AND r.received_at<=? GROUP BY substr(r.received_at,1,10),r.stage,r.outcome,j.traffic_scope,j.content_revision`,
      [bounds.report_id, cutoff, at],
    ),
    statement(env.DB, "DELETE FROM guide_cohorts WHERE date>=?", [
      cutoff.slice(0, 10),
    ]),
    statement(
      env.DB,
      `INSERT INTO guide_cohorts(key,date,row_json) SELECT json_array(cohort_date,traffic_scope,content_revision,first_actual_audit,completed_stage_mask,completed_stage_path),cohort_date,${obj(cohortFields)} FROM (${cohortRows})`,
      [bounds.report_id, bounds.journey_id, cutoff, at, at, at, at, at],
    ),
    statement(
      env.DB,
      `INSERT OR REPLACE INTO guide_health VALUES(1,?,?,?,?,?,(SELECT COUNT(*) FROM guide_events WHERE id<=? AND occurred_at>=? AND occurred_at<=?),(SELECT COALESCE(SUM(json_extract(row_json,'$.count')),0) FROM guide_daily WHERE date>=? AND json_extract(row_json,'$.record_type')='http_request'), (SELECT MAX(occurred_at) FROM guide_events WHERE id<=? AND occurred_at<=?),?)`,
      [
        generation,
        at,
        bounds.event_id,
        bounds.report_id,
        bounds.journey_id,
        bounds.event_id,
        cutoff,
        at,
        cutoff.slice(0, 10),
        bounds.event_id,
        at,
        at,
      ],
    ),
    statement(env.DB,
      "INSERT INTO guide_refresh_history SELECT generation,refreshed_at,?,source_event_count,aggregated_event_count FROM guide_health WHERE singleton=1",
      [env.CONTENT_REVISION || "unknown"],
    ),
    statement(env.DB, "DELETE FROM guide_refresh_history WHERE refreshed_at<?", [cutoff]),
    statement(env.DB, "DELETE FROM guide_events WHERE occurred_at<?", [cutoff]),
    statement(env.DB, "DELETE FROM guide_reports WHERE received_at<?", [
      cutoff,
    ]),
    statement(env.DB, "DELETE FROM guide_credentials WHERE expires_at<=?", [
      at,
    ]),
    statement(env.DB, "DELETE FROM guide_journeys WHERE expires_at<?", [
      cutoff,
    ]),
    statement(env.DB, "DELETE FROM guide_daily WHERE date<?", [
      aggregateCutoff.toISOString().slice(0, 10),
    ]),
    statement(env.DB, "DELETE FROM guide_cohorts WHERE date<?", [
      aggregateCutoff.toISOString().slice(0, 10),
    ]),
  ];
  batch.push(
    statement(env.DB, "DELETE FROM guide_refresh_guard WHERE singleton=1"),
  );
  const results = await env.DB.batch(batch);
  if (results.some((x) => x.success !== true)) throw Error("refresh_failed");
  const health = await getHealth(env, now);
  if (health.status !== "healthy") throw Error("refresh_not_healthy");
  return health;
}
export async function getHealth(env, now = new Date()) {
  const row = await env.DB.prepare(
    "SELECT * FROM guide_health WHERE singleton=1",
  ).first();
  const unavailable = {
    schema_version: SCHEMA,
    generated_at: now.toISOString(),
    status: "unavailable",
    watermark: null,
    latest_event_at: null,
    reason: "no_successful_refresh",
  };
  if (!row) return unavailable;
  const lag = now - Date.parse(row.refreshed_at),
    conserved = row.source_event_count === row.aggregated_event_count;
  return {
    schema_version: SCHEMA,
    generated_at: now.toISOString(),
    status:
      !conserved || lag < 0
        ? "unavailable"
        : lag >= 7200000
          ? "stale"
          : "healthy",
    watermark: {
      generation: row.generation,
      source_event_id: row.source_event_id,
      source_report_id: row.source_report_id,
      refreshed_at: row.refreshed_at,
    },
    latest_event_at: row.latest_event_at,
    source_event_count: row.source_event_count,
    aggregated_event_count: row.aggregated_event_count,
    retention_at: row.retention_at,
    reason: !conserved
      ? "count_mismatch"
      : lag < 0
        ? "future_refresh"
        : lag >= 7200000
          ? "refresh_overdue"
          : null,
    coverage:
      "Persisted requests and voluntary reports only. Missing reports are unknown; request counts are not people.",
  };
}

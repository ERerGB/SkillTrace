import {
  DAY,
  SCHEMA,
  digest,
  secretMatches,
  statement,
  run,
  refresh,
  getHealth,
} from "./store.js";
import { INSTALL_SOURCE, STAGES, SCRIPT, resource, html } from "./content.js";
export { refresh };
const COOKIE = "__Host-guide_journey";
const UUID =
  /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const TOKEN = /^[a-f0-9]{64}$/;
const routes = new Map([
  ["/", "entry"],
  ["/guide", "guide"],
  ["/guide.json", "guide_json"],
  ["/next", "next"],
  ["/assets/guide.js", "script"],
  ["/api/v1/journeys", "consent"],
  ["/api/v1/reports", "report"],
]);
class HttpError extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
  }
}
const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
function safeHeaders(response) {
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set(
    "Content-Security-Policy",
    "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
  );
  return response;
}
function coarseUA(ua = "") {
  if (!ua) return "unknown";
  if (/gptbot|chatgpt-user|claudebot|claude-user|perplexitybot/i.test(ua))
    return "ai_claimed";
  if (/bot|crawler|spider/i.test(ua)) return "bot_claimed";
  if (/curl|wget|python|node|undici/i.test(ua)) return "cli_claimed";
  if (/mozilla|chrome|safari|firefox/i.test(ua)) return "browser_claimed";
  return "unknown";
}
function credential(request) {
  const header = request.headers.get("X-Journey-Token");
  if (header) return TOKEN.test(header) ? header : null;
  const value = request.headers
    .get("Cookie")
    ?.split(";")
    .map((x) => x.trim())
    .find((x) => x.startsWith(COOKIE + "="))
    ?.slice(COOKIE.length + 1);
  return value && TOKEN.test(value) ? value : null;
}
async function resolveJourney(request, env, now) {
  const token = credential(request);
  if (!token) return null;
  return env.DB.prepare(
    "SELECT j.* FROM guide_credentials c JOIN guide_journeys j ON j.journey_id=c.journey_id WHERE c.token_hash=? AND c.expires_at>? AND j.expires_at>?",
  )
    .bind(await digest(token), now, now)
    .first();
}
function verifyOrigin(request) {
  const origin = request.headers.get("Origin");
  if (origin && origin !== new URL(request.url).origin)
    throw new HttpError(403, "cross_origin_rejected");
  if (request.headers.get("Sec-Fetch-Site") === "cross-site")
    throw new HttpError(403, "cross_origin_rejected");
  if (
    request.headers.has("Cookie") &&
    !origin &&
    !request.headers.has("X-Journey-Token")
  )
    throw new HttpError(403, "origin_required_for_cookie");
}
async function readJson(request) {
  if (
    !request.headers
      .get("Content-Type")
      ?.toLowerCase()
      .startsWith("application/json")
  )
    throw new HttpError(415, "json_required");
  if (Number(request.headers.get("Content-Length")) > 2048)
    throw new HttpError(413, "body_too_large");
  const reader = request.body?.getReader();
  if (!reader) throw new HttpError(400, "body_required");
  let size = 0;
  const chunks = [];
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 2048) {
        await reader.cancel();
        throw new HttpError(413, "body_too_large");
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.length;
  }
  try {
    const data = JSON.parse(new TextDecoder().decode(bytes));
    if (!data || Array.isArray(data) || typeof data !== "object") throw Error();
    return data;
  } catch {
    throw new HttpError(400, "invalid_json");
  }
}
function keys(data, allow) {
  if (Object.keys(data).some((x) => !allow.includes(x)))
    throw new HttpError(400, "unexpected_field");
}
function revision(env) {
  return /^[a-zA-Z0-9._-]{1,80}$/.test(env.CONTENT_REVISION || "")
    ? env.CONTENT_REVISION
    : "unversioned";
}
function environment(env) {
  if (!["local", "staging", "production"].includes(env.ENVIRONMENT))
    throw Error("invalid_environment");
  return env.ENVIRONMENT;
}
async function bounded(promise, ctx, ms = 1500) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(
          () => reject(new HttpError(503, "storage_unconfirmed_retry_same_id")),
          ms,
        );
      }),
    ]);
  } finally {
    clearTimeout(timer);
    ctx?.waitUntil(promise.catch(() => {}));
  }
}
function log(code, route, requestId) {
  console.log(
    JSON.stringify({
      component: "install-guide",
      code,
      route,
      request_id: requestId,
    }),
  );
}
async function capture(
  env,
  request,
  route,
  response,
  journey,
  scope,
  requestId,
  now,
  ctx,
) {
  const method = [
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "OPTIONS",
  ].includes(request.method)
    ? request.method
    : "OTHER";
  let stage =
    route === "guide" || route === "guide_json"
      ? method === "HEAD"
        ? "headers_prepared"
        : "resource_prepared"
      : route === "next"
        ? "next_redirect_prepared"
        : route === "entry"
          ? "entry_redirect_prepared"
          : route === "consent"
            ? "consent_request"
            : route === "report"
              ? "report_request"
              : route === "script"
                ? "script_request"
                : "unknown_route";
  if (response.status >= 400) stage = "request_rejected";
  const values = [
    requestId,
    now,
    environment(env),
    scope,
    route,
    stage,
    route === "guide" ? "html" : route === "guide_json" ? "json" : "none",
    method,
    response.status,
    coarseUA(request.headers.get("User-Agent")),
    /prefetch|prerender/i.test(
      (request.headers.get("Purpose") || "") +
        " " +
        (request.headers.get("Sec-Purpose") || ""),
    )
      ? 1
      : 0,
    revision(env),
    journey?.journey_id || null,
  ];
  const write = run(
    env.DB,
    "INSERT INTO guide_events(event_id,occurred_at,environment,traffic_scope,route,stage,representation,method,response_status,ua_hint,prefetch_hint,content_revision,journey_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING",
    values,
  );
  let timer;
  const result = await Promise.race([
    write.then(
      () => "stored",
      () => "failed",
    ),
    new Promise((resolve) => {
      timer = setTimeout(() => resolve("unknown"), 1500);
    }),
  ]);
  clearTimeout(timer);
  response.headers.set("X-Guide-Capture", result);
  log("capture_" + result, route, requestId);
  if (result === "unknown")
    ctx?.waitUntil(
      write.then(
        () => log("capture_late_stored", route, requestId),
        () => log("capture_late_failed", route, requestId),
      ),
    );
  return response;
}
async function consent(request, env, now, scope, existing) {
  verifyOrigin(request);
  const data = await readJson(request);
  keys(data, ["consent", "first_actual_audit", "request_id"]);
  if (
    data.consent !== true ||
    !UUID.test(data.request_id || "") ||
    !["yes", "no", "unknown"].includes(data.first_actual_audit ?? "unknown")
  )
    throw new HttpError(400, "explicit_consent_and_request_id_required");
  if (existing)
    return {
      response: json({
        created_at: existing.created_at,
        expires_at: existing.expires_at,
        linked: true,
        reused: true,
      }),
      journey: existing,
    };
  if (!env.JOURNEY_SECRET) throw Error("missing_journey_secret");
  const requestHash = await digest(data.request_id);
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(env.JOURNEY_SECRET),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const token = [
    ...new Uint8Array(
      await crypto.subtle.sign(
        "HMAC",
        key,
        new TextEncoder().encode(data.request_id),
      ),
    ),
  ]
    .map((x) => x.toString(16).padStart(2, "0"))
    .join("");
  const id = crypto.randomUUID(),
    expires = new Date(Date.parse(now) + DAY).toISOString();
  const results = await env.DB.batch([
    statement(
      env.DB,
      "INSERT INTO guide_journeys(journey_id,request_hash,created_at,expires_at,first_actual_audit,traffic_scope,content_revision) SELECT ?,?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM guide_journeys WHERE created_at>=?)<1000 ON CONFLICT(request_hash) DO NOTHING",
      [
        id,
        requestHash,
        now,
        expires,
        data.first_actual_audit ?? "unknown",
        scope,
        revision(env),
        now.slice(0, 10) + "T00:00:00.000Z",
      ],
    ),
    statement(
      env.DB,
      "INSERT INTO guide_credentials(token_hash,journey_id,expires_at) SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM guide_journeys WHERE journey_id=?)",
      [await digest(token), id, expires, id],
    ),
  ]);
  if (results.some((x) => x.success !== true)) throw Error("sink_rejected");
  const stored = await env.DB.prepare(
    "SELECT * FROM guide_journeys WHERE request_hash=?",
  )
    .bind(requestHash)
    .first();
  if (!stored) throw new HttpError(429, "daily_participation_limit");
  if (
    stored.first_actual_audit !== (data.first_actual_audit ?? "unknown") ||
    stored.traffic_scope !== scope
  )
    throw new HttpError(409, "consent_conflict");
  if (stored.expires_at <= now)
    throw new HttpError(410, "consent_expired_start_new_journey");
  const credential = await env.DB.prepare(
    "SELECT token_hash FROM guide_credentials WHERE journey_id=?",
  )
    .bind(stored.journey_id)
    .first();
  if (credential?.token_hash !== (await digest(token)))
    throw new HttpError(409, "consent_secret_rotated");
  const response = json(
    {
      token,
      created_at: stored.created_at,
      expires_at: stored.expires_at,
      linked: true,
      evidence: "voluntary_self_report",
    },
    results[0].meta.changes ? 201 : 200,
  );
  const remaining = Math.max(
    0,
    Math.floor((Date.parse(stored.expires_at) - Date.parse(now)) / 1000),
  );
  response.headers.set(
    "Set-Cookie",
    `${COOKIE}=${token}; Max-Age=${remaining}; Secure; HttpOnly; SameSite=Strict; Path=/`,
  );
  return { response, journey: stored };
}
async function report(request, env, now, journey) {
  verifyOrigin(request);
  const data = await readJson(request);
  keys(data, ["report_id", "stage", "outcome", "package_version"]);
  if (
    !UUID.test(data.report_id || "") ||
    !STAGES.includes(data.stage) ||
    !["complete", "failed", "skipped", "not_needed"].includes(data.outcome) ||
    (data.outcome === "not_needed" && data.stage !== "repair") ||
    typeof data.package_version !== "string" ||
    !/^[a-zA-Z0-9.+_-]{1,32}$/.test(data.package_version)
  )
    throw new HttpError(400, "invalid_report");
  if (!journey)
    throw new HttpError(401, "consent_or_unexpired_journey_required");
  const inserted = await run(
    env.DB,
    "INSERT INTO guide_reports(report_id,journey_id,received_at,stage,outcome,package_version) SELECT ?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM guide_reports WHERE journey_id=?)<64 ON CONFLICT(report_id) DO NOTHING",
    [
      data.report_id,
      journey.journey_id,
      now,
      data.stage,
      data.outcome,
      data.package_version,
      journey.journey_id,
    ],
  );
  const row = await env.DB.prepare(
    "SELECT journey_id,stage,outcome,package_version FROM guide_reports WHERE report_id=?",
  )
    .bind(data.report_id)
    .first();
  if (!row) throw new HttpError(429, "journey_report_limit");
  if (
    row.journey_id !== journey.journey_id ||
    row.stage !== data.stage ||
    row.outcome !== data.outcome ||
    row.package_version !== data.package_version
  )
    throw new HttpError(409, "report_conflict");
  return json(
    {
      report_id: data.report_id,
      stage: data.stage,
      outcome: data.outcome,
      evidence: "voluntary_self_report",
      independently_verified: false,
    },
    inserted.meta.changes ? 201 : 200,
  );
}
function validDate(s) {
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(s) &&
    Number.isFinite(Date.parse(s)) &&
    new Date(s).toISOString().slice(0, 10) === s
  );
}
function decodeCursor(value) {
  try {
    if (value.length > 1800) throw Error();
    const d = JSON.parse(atob(value));
    if (
      !d ||
      typeof d !== "object" ||
      !UUID.test(d.generation) ||
      !Number.isSafeInteger(d.offset) ||
      d.offset < 0 ||
      !validDate(d.from) ||
      !validDate(d.to) ||
      !Number.isInteger(d.limit) ||
      d.limit < 1 ||
      d.limit > 100 ||
      !["daily", "journeys"].includes(d.kind)
    )
      throw Error();
    return d;
  } catch {
    throw new HttpError(400, "invalid_cursor");
  }
}
async function stats(request, env, kind, now) {
  const url = new URL(request.url);
  const defaultTo = now.slice(0, 10),
    defaultFrom = new Date(Date.parse(now) - 13 * 31 * DAY)
      .toISOString()
      .slice(0, 10);
  let params = {
    from: url.searchParams.get("from") || defaultFrom,
    to: url.searchParams.get("to") || defaultTo,
    limit: Number(url.searchParams.get("limit") || 100),
    offset: 0,
    kind,
  };
  const cursor = url.searchParams.get("cursor");
  if (cursor) {
    const decoded = decodeCursor(cursor);
    if (
      decoded.kind !== kind ||
      ["from", "to", "limit"].some(
        (k) =>
          url.searchParams.has(k) &&
          String(decoded[k]) !== url.searchParams.get(k),
      )
    )
      throw new HttpError(400, "cursor_filter_mismatch");
    params = decoded;
  }
  if (
    !validDate(params.from) ||
    !validDate(params.to) ||
    params.from > params.to ||
    !Number.isInteger(params.limit) ||
    params.limit < 1 ||
    params.limit > 100
  )
    throw new HttpError(400, "invalid_query");
  // D1 batch provides a single transactional read of generation and rows.
  const table = kind === "daily" ? "guide_daily" : "guide_cohorts";
  const results = await env.DB.batch([
    statement(env.DB, "SELECT * FROM guide_health WHERE singleton=1"),
    statement(
      env.DB,
      `SELECT row_json FROM ${table} WHERE date>=? AND date<=? ORDER BY date,key LIMIT ? OFFSET ?`,
      [params.from, params.to, params.limit + 1, params.offset],
    ),
  ]);
  const healthRow = results[0].results[0];
  if (!healthRow)
    return json(
      {
        schema_version: SCHEMA,
        generated_at: now,
        status: "unavailable",
        watermark: null,
        rows: null,
        next_cursor: null,
        reason: "no_successful_refresh",
      },
      503,
    );
  const health = await getHealthFromRow(healthRow, now);
  if (params.generation && params.generation !== health.watermark.generation)
    throw new HttpError(409, "snapshot_expired");
  const rows = results[1].results;
  const more = rows.length > params.limit;
  return json(
    {
      ...health,
      from: params.from,
      to: params.to,
      rows: rows.slice(0, params.limit).map((x) => JSON.parse(x.row_json)),
      next_cursor: more
        ? btoa(
            JSON.stringify({
              ...params,
              generation: health.watermark.generation,
              offset: params.offset + params.limit,
            }),
          )
        : null,
    },
    health.status === "healthy" ? 200 : 503,
  );
}
function getHealthFromRow(row, now) {
  const age = Date.parse(now) - Date.parse(row.refreshed_at);
  return {
    schema_version: SCHEMA,
    generated_at: now,
    status:
      row.source_event_count !== row.aggregated_event_count || age < 0
        ? "unavailable"
        : age >= 7200000
          ? "stale"
          : "healthy",
    watermark: {
      generation: row.generation,
      source_event_id: row.source_event_id,
      source_report_id: row.source_report_id,
      refreshed_at: row.refreshed_at,
    },
    coverage:
      "Persisted request facts and voluntary self-reports; missing reports are unknown.",
  };
}
export async function handleRequest(request, env, ctx) {
  const url = new URL(request.url),
    route = routes.get(url.pathname) || "unknown",
    now = new Date().toISOString(),
    requestId = crypto.randomUUID();
  let response,
    journey = null,
    scope = "organic";
  const admin =
    url.pathname.startsWith("/api/v1/stats/") ||
    url.pathname === "/api/v1/health" ||
    url.pathname === "/api/v1/probe";
  try {
    if (admin) {
      const probe = url.pathname === "/api/v1/probe";
      if (
        !(await secretMatches(
          request.headers.get("Authorization")?.replace(/^Bearer /, ""),
          probe ? env.PROBE_TOKEN : env.STATS_TOKEN,
        ))
      )
        throw new HttpError(401, "unauthorized");
      if (request.method !== (probe ? "POST" : "GET"))
        throw new HttpError(405, "method_not_allowed");
      if (probe) {
        await bounded(refresh(env), ctx, 10000);
        return safeHeaders(json(await bounded(getHealth(env), ctx)));
      }
      if (url.pathname === "/api/v1/health") {
        const health = await bounded(getHealth(env), ctx);
        return safeHeaders(
          json(health, health.status === "healthy" ? 200 : 503),
        );
      }
      const kind = url.pathname.split("/").at(-1);
      if (!["daily", "journeys"].includes(kind))
        throw new HttpError(404, "not_found");
      return safeHeaders(await bounded(stats(request, env, kind, now), ctx));
    }
    scope = (await secretMatches(
      request.headers.get("X-Probe-Token"),
      env.PROBE_TOKEN,
    ))
      ? "synthetic"
      : "organic";
    try {
      journey = await bounded(resolveJourney(request, env, now), ctx);
      if (journey?.traffic_scope === "synthetic") scope = "synthetic";
    } catch {
      if (route === "consent" || route === "report")
        throw Error("sink_unavailable");
    }
    if (env.GUIDE_ENABLED === "false")
      throw new HttpError(503, "guide_unavailable");
    if (route === "unknown") throw new HttpError(404, "not_found");
    if (
      !(
        route === "consent" || route === "report" ? ["POST"] : ["GET", "HEAD"]
      ).includes(request.method)
    )
      throw new HttpError(405, "method_not_allowed");
    if (route === "consent") {
      const created = await bounded(
        consent(request, env, now, scope, journey),
        ctx,
      );
      response = created.response;
      journey = created.journey;
    } else if (route === "report") {
      if (journey && journey.traffic_scope !== scope)
        throw new HttpError(409, "report_scope_conflict");
      response = await bounded(report(request, env, now, journey), ctx);
    } else if (route === "entry" || route === "next")
      response = new Response(null, {
        status: 302,
        headers: { Location: route === "entry" ? "/guide" : INSTALL_SOURCE },
      });
    else if (route === "guide")
      response = new Response(html(revision(env)), {
        headers: { "Content-Type": "text/html; charset=utf-8" },
      });
    else if (route === "guide_json") response = json(resource(revision(env)));
    else
      response = new Response(SCRIPT, {
        headers: { "Content-Type": "text/javascript; charset=utf-8" },
      });
  } catch (error) {
    const status = error instanceof HttpError ? error.status : 503;
    response = json(
      {
        error:
          error instanceof HttpError ? error.message : "storage_unavailable",
        ...(admin
          ? {
              schema_version: SCHEMA,
              generated_at: now,
              status: "unavailable",
              watermark: null,
              rows: null,
              next_cursor: null,
            }
          : {}),
      },
      status,
    );
    if (status === 503)
      log("storage_unavailable", admin ? "admin" : route, requestId);
  }
  if (request.method === "HEAD")
    response = new Response(null, {
      status: response.status,
      headers: response.headers,
    });
  safeHeaders(response);
  response.headers.set("X-Guide-Request-Id", requestId);
  if (!admin) {
    try {
      await capture(
        env,
        request,
        route,
        response,
        journey,
        scope,
        requestId,
        now,
        ctx,
      );
    } catch {
      response.headers.set("X-Guide-Capture", "failed");
      log("capture_failed", route, requestId);
    }
  }
  return response;
}
export default {
  fetch: handleRequest,
  async scheduled(controller, env, ctx) {
    try {
      await refresh(env);
      log("refresh_stored", "scheduled", crypto.randomUUID());
    } catch {
      log("refresh_failed", "scheduled", crypto.randomUUID());
      throw Error("guide_refresh_failed");
    }
  },
};

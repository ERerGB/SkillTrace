import { describe, it, expect, beforeEach } from "vitest";
import { env } from "cloudflare:test";
import worker, { refresh, handleRequest } from "../src/index.js";
const origin = "https://guide.example";
const call = (path, options = {}) =>
  handleRequest(new Request(origin + path, options), env);
const post = (path, data, headers = {}) =>
  call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(
      path === "/api/v1/journeys"
        ? { request_id: crypto.randomUUID(), ...data }
        : data,
    ),
  });
const statsHeaders = { Authorization: "Bearer test-stats-key-not-production" };
async function journey(extra = {}) {
  const r = await post("/api/v1/journeys", {
    consent: true,
    first_actual_audit: "yes",
    ...extra,
  });
  expect(r.status).toBe(201);
  return r.json();
}
const report = (token, extra = {}) =>
  post(
    "/api/v1/reports",
    {
      report_id: crypto.randomUUID(),
      stage: "actual_audit",
      outcome: "complete",
      package_version: "0.10.2",
      ...extra,
    },
    { "X-Journey-Token": token },
  );
beforeEach(async () => {
  await env.DB.batch(
    [
      "guide_events",
      "guide_reports",
      "guide_credentials",
      "guide_journeys",
      "guide_daily",
      "guide_cohorts",
      "guide_health",
      "guide_refresh_guard",
    ].map((t) => env.DB.prepare("DELETE FROM " + t)),
  );
});
describe("guide contracts in workerd with D1", () => {
  it("serves useful HTML/JSON without cookie or implied completion", async () => {
    const r = await call("/guide");
    expect(r.status).toBe(200);
    expect(r.headers.get("Set-Cookie")).toBeNull();
    expect(await r.text()).toContain("Skills Auditor");
    const data = await (await call("/guide.json")).json();
    expect(data.reporting.automatic).toBe(false);
    const head = await call("/guide", { method: "HEAD" });
    expect(await head.text()).toBe("");
    const rows = await env.DB.prepare(
      "SELECT stage,method FROM guide_events",
    ).all();
    expect(
      rows.results.some(
        (x) => x.method === "HEAD" && x.stage === "headers_prepared",
      ),
    ).toBe(true);
  });
  it("requires explicit consent and prevents cross-origin cookie writes", async () => {
    expect((await post("/api/v1/journeys", { consent: false })).status).toBe(
      400,
    );
    expect(
      (
        await post(
          "/api/v1/journeys",
          { consent: true },
          { Origin: "https://evil.example" },
        )
      ).status,
    ).toBe(403);
    const j = await journey();
    expect(j.token).toMatch(/^[a-f0-9]{64}$/);
    expect(j.expires_at > j.created_at).toBe(true);
  });
  it("keeps probes independent and report retries idempotent", async () => {
    const j = await journey();
    const id = crypto.randomUUID();
    expect((await report(j.token, { report_id: id })).status).toBe(201);
    expect((await report(j.token, { report_id: id })).status).toBe(200);
    expect(
      (await report(j.token, { report_id: id, outcome: "failed" })).status,
    ).toBe(409);
    expect(
      (await report(j.token, { stage: "repair", outcome: "not_needed" }))
        .status,
    ).toBe(201);
    expect(
      (await report(j.token, { stage: "demo", outcome: "complete" })).status,
    ).toBe(201);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) AS n FROM guide_reports").first())
        .n,
    ).toBe(3);
  });
  it("rejects arbitrary fields, oversized input and expired credentials", async () => {
    const j = await journey();
    expect((await report(j.token, { path: "/private/secret" })).status).toBe(
      400,
    );
    expect(
      (await post("/api/v1/reports", { x: "a".repeat(3000) })).status,
    ).toBe(413);
    await env.DB.prepare(
      "UPDATE guide_credentials SET expires_at='2000-01-01T00:00:00.000Z'",
    ).run();
    expect((await report(j.token)).status).toBe(401);
  });
  it("keeps direct destinations free from credentials and counts refresh as requests", async () => {
    await call("/guide");
    await call("/guide");
    const j = await journey();
    const next = await call("/next?token=secret", {
      headers: { "X-Journey-Token": j.token },
    });
    expect(next.status).toBe(302);
    expect(next.headers.get("Location")).toMatch(
      /^https:\/\/github.com\/ERerGB\/skills-auditor/,
    );
    expect(next.headers.get("Location")).not.toContain("secret");
    expect(next.headers.get("Set-Cookie")).toBeNull();
  });
  it("protects stats, reports initial absence as unavailable, and refresh can be healthy without visitors", async () => {
    expect((await call("/api/v1/health")).status).toBe(401);
    const missing = await call("/api/v1/health", { headers: statsHeaders });
    expect(missing.status).toBe(503);
    expect((await missing.json()).status).toBe("unavailable");
    await refresh(env);
    const r = await call("/api/v1/health", { headers: statsHeaders });
    expect(r.status).toBe(200);
    const h = await r.json();
    expect(h.status).toBe("healthy");
    expect(h.latest_event_at).toBeNull();
  });
  it("does not associate pre-consent requests; separates automation hints and authenticated probes", async () => {
    await call("/guide", { headers: { "User-Agent": "GPTBot" } });
    const j = await journey();
    await call("/guide", {
      headers: {
        "X-Journey-Token": j.token,
        "X-Probe-Token": "test-probe-key-not-production",
      },
    });
    const rows = (
      await env.DB.prepare(
        "SELECT journey_id,ua_hint,traffic_scope FROM guide_events ORDER BY id",
      ).all()
    ).results;
    expect(rows[0].journey_id).toBeNull();
    expect(rows[0].ua_hint).toBe("ai_claimed");
    expect(rows.at(-1).traffic_scope).toBe("synthetic");
  });
  it("rejects a probe report associated with an organic journey", async () => {
    const j = await journey();
    const result = await post("/api/v1/reports", {
      report_id: crypto.randomUUID(), stage: "install", outcome: "complete", package_version: "0.11.0",
    }, { "X-Journey-Token": j.token, "X-Probe-Token": "test-probe-key-not-production" });
    expect(result.status).toBe(409);
    expect((await env.DB.prepare("SELECT COUNT(*) AS n FROM guide_reports").first()).n).toBe(0);
  });
  it("aggregates counts with fixed watermarks and invalidates pagination after refresh", async () => {
    await call("/guide");
    await call("/guide.json");
    await refresh(env);
    const first = await (
      await call("/api/v1/stats/daily?limit=1", { headers: statsHeaders })
    ).json();
    expect(first.rows).toHaveLength(1);
    expect(first.next_cursor).toBeTruthy();
    await call("/next");
    const second = await (
      await call(
        "/api/v1/stats/daily?cursor=" + encodeURIComponent(first.next_cursor),
        { headers: statsHeaders },
      )
    ).json();
    expect(second.watermark.generation).toBe(first.watermark.generation);
    await refresh(env);
    expect(
      (
        await call(
          "/api/v1/stats/daily?cursor=" + encodeURIComponent(first.next_cursor),
          { headers: statsHeaders },
        )
      ).status,
    ).toBe(409);
  });
  it("marks old refresh stale, never substitutes a healthy zero", async () => {
    await refresh(env, new Date("2020-01-01T00:00:00Z"));
    const r = await call("/api/v1/health", { headers: statsHeaders });
    expect(r.status).toBe(503);
    expect((await r.json()).status).toBe("stale");
  });
  it("keeps content available on sink failures but refuses to acknowledge reports", async () => {
    const broken = {
      ...env,
      DB: {
        prepare() {
          throw Error("secret db detail");
        },
      },
    };
    const r = await handleRequest(new Request(origin + "/guide"), broken);
    expect(r.status).toBe(200);
    expect(r.headers.get("X-Guide-Capture")).toBe("failed");
    expect(await r.text()).not.toContain("secret db detail");
    const p = await handleRequest(
      new Request(origin + "/api/v1/journeys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          consent: true,
          request_id: crypto.randomUUID(),
        }),
      }),
      broken,
    );
    expect(p.status).toBe(503);
  });
});

describe("cohort and retention evidence", () => {
  it("separates matured eligible cohorts and all four independent probe results", async () => {
    const j = await journey();
    const created = new Date(Date.now() - 25 * 3600000).toISOString(),
      expires = new Date(Date.now() - 3600000).toISOString();
    await env.DB.prepare("UPDATE guide_journeys SET created_at=?,expires_at=?")
      .bind(created, expires)
      .run();
    await env.DB.prepare("UPDATE guide_credentials SET expires_at=?")
      .bind(expires)
      .run();
    const row = await env.DB.prepare(
      "SELECT journey_id FROM guide_journeys",
    ).first();
    for (const [index, stage, outcome] of [
      [0, "actual_audit", "failed"],
      [1, "actual_audit", "complete"],
      [2, "demo", "complete"],
      [3, "repair", "not_needed"],
    ])
      await env.DB.prepare(
        "INSERT INTO guide_reports(report_id,journey_id,received_at,stage,outcome,package_version) VALUES(?,?,?,?,?,?)",
      )
        .bind(
          crypto.randomUUID(),
          row.journey_id,
          new Date(Date.parse(created) + (index + 1) * 1000).toISOString(),
          stage,
          outcome,
          "0.10.2",
        )
        .run();
    await refresh(env);
    const cohorts = await (
      await call("/api/v1/stats/journeys", { headers: statsHeaders })
    ).json();
    const c = cohorts.rows[0];
    expect(c.eligible_matured_journeys).toBe(1);
    expect(c.eligible_matured_actual_audit_completed_journeys).toBe(1);
    expect(c.actual_audit_reported_journeys).toBe(1);
    expect(c.repair_completed_journeys).toBe(0);
    expect(c.repair_not_needed_journeys).toBe(1);
    expect(c.completed_stage_path).toBe("actual_audit>demo");
    expect(c.actual_audit_completion_seconds_total).toBe(2);
    const daily = await (
      await call("/api/v1/stats/daily", { headers: statsHeaders })
    ).json();
    expect(
      daily.rows
        .filter((r) => r.record_type === "self_report")
        .reduce((n, r) => n + r.count, 0),
    ).toBe(4);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_credentials").first())
        .n,
    ).toBe(0);
  });
  it("preserves a whole archived UTC day across retention and a second refresh", async () => {
    const base = new Date("2026-11-18T12:00:00.000Z");
    const occurred = "2026-10-19T01:00:00.000Z";
    await env.DB.prepare(
      "INSERT INTO guide_events(event_id,occurred_at,environment,traffic_scope,route,stage,representation,method,response_status,ua_hint,prefetch_hint,content_revision) VALUES(?,?,'local','organic','guide','resource_prepared','html','GET',200,'unknown',0,'old')",
    )
      .bind(crypto.randomUUID(), occurred)
      .run();
    await refresh(env, base);
    let d = await env.DB.prepare(
      "SELECT row_json FROM guide_daily WHERE date='2026-10-19'",
    ).first();
    expect(JSON.parse(d.row_json).count).toBe(1);
    await refresh(env, new Date("2026-11-19T12:00:00.000Z"));
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_events").first()).n,
    ).toBe(0);
    await refresh(env, new Date("2026-11-19T13:00:00.000Z"));
    d = await env.DB.prepare(
      "SELECT row_json FROM guide_daily WHERE date='2026-10-19'",
    ).first();
    expect(JSON.parse(d.row_json).count).toBe(1);
  });
  it("cannot turn arbitrary headers or URLs into stored identity or synthetic proof", async () => {
    await call("/private/name@example.com?token=secret", {
      headers: {
        Referer: "https://private.example/name",
        "User-Agent": "secret-full-ua",
        "X-Probe-Token": "fake",
      },
    });
    const rows = await env.DB.prepare("SELECT * FROM guide_events").all();
    const text = JSON.stringify(rows.results);
    expect(text).not.toContain("name@example");
    expect(text).not.toContain("secret-full-ua");
    expect(text).not.toContain("private.example");
    expect(rows.results[0].traffic_scope).toBe("organic");
    expect(rows.results[0].route).toBe("unknown");
  });
  it("does not renew consent and only permits probe credentials to refresh", async () => {
    const j = await journey();
    const again = await post(
      "/api/v1/journeys",
      { consent: true },
      { "X-Journey-Token": j.token },
    );
    expect(again.status).toBe(200);
    expect(again.headers.get("Set-Cookie")).toBeNull();
    expect((await again.json()).expires_at).toBe(j.expires_at);
    expect(
      (await call("/api/v1/probe", { method: "POST", headers: statsHeaders }))
        .status,
    ).toBe(401);
    expect(
      (
        await call("/api/v1/probe", {
          method: "POST",
          headers: { Authorization: "Bearer test-probe-key-not-production" },
        })
      ).status,
    ).toBe(200);
  });
  it("bounds report attempts without breaking a same-ID retry at the limit", async () => {
    const j = await journey();
    const id = crypto.randomUUID();
    await report(j.token, { report_id: id });
    const row = await env.DB.prepare(
      "SELECT journey_id FROM guide_journeys",
    ).first();
    await env.DB.batch(
      Array.from({ length: 63 }, () =>
        env.DB.prepare(
          "INSERT INTO guide_reports(report_id,journey_id,received_at,stage,outcome,package_version) VALUES(?,?,'2026-11-18T00:00:00Z','demo','failed','0.10.2')",
        ).bind(crypto.randomUUID(), row.journey_id),
      ),
    );
    expect((await report(j.token)).status).toBe(429);
    expect((await report(j.token, { report_id: id })).status).toBe(200);
  });
  it("returns unavailable on database errors, with no fabricated zero counts", async () => {
    const broken = {
      ...env,
      DB: {
        prepare() {
          throw Error("private-db-error");
        },
      },
    };
    const r = await handleRequest(
      new Request(origin + "/api/v1/stats/daily", { headers: statsHeaders }),
      broken,
    );
    expect(r.status).toBe(503);
    const b = await r.json();
    expect(b.status).toBe("unavailable");
    expect(b.rows).toBeNull();
    expect(JSON.stringify(b)).not.toContain("private-db-error");
  });
});

describe("uncertain writes and retries", () => {
  it("can reconcile a stored report after the acknowledgement read fails", async () => {
    const j = await journey(),
      id = crypto.randomUUID();
    const broken = {
      ...env,
      DB: {
        prepare(sql) {
          if (sql.startsWith("SELECT journey_id,stage,outcome"))
            throw Error("read acknowledgement lost");
          return env.DB.prepare(sql);
        },
      },
    };
    const request = new Request(origin + "/api/v1/reports", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Journey-Token": j.token,
      },
      body: JSON.stringify({
        report_id: id,
        stage: "actual_audit",
        outcome: "complete",
        package_version: "0.10.2",
      }),
    });
    const lost = await handleRequest(request, broken);
    expect(lost.status).toBe(503);
    expect((await report(j.token, { report_id: id })).status).toBe(200);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_reports").first()).n,
    ).toBe(1);
  });
  it("deduplicates simultaneous reports without suppressing distinct HTTP attempts", async () => {
    const j = await journey(),
      id = crypto.randomUUID();
    const results = await Promise.all([
      report(j.token, { report_id: id }),
      report(j.token, { report_id: id }),
    ]);
    expect(results.map((x) => x.status).sort()).toEqual([200, 201]);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_reports").first()).n,
    ).toBe(1);
    expect(
      (
        await env.DB.prepare(
          "SELECT COUNT(*) n FROM guide_events WHERE route='report'",
        ).first()
      ).n,
    ).toBe(2);
  });
  it("bounds a hanging event write and labels capture uncertain", async () => {
    const pending = {
      ...env,
      DB: {
        prepare() {
          return {
            bind() {
              return this;
            },
            run() {
              return new Promise(() => {});
            },
          };
        },
      },
    };
    const response = await handleRequest(
      new Request(origin + "/guide"),
      pending,
    );
    expect(response.status).toBe(200);
    expect(response.headers.get("X-Guide-Capture")).toBe("unknown");
  });
  it("rejects failed sink acknowledgements instead of reporting stored", async () => {
    const rejected = {
      ...env,
      DB: {
        prepare() {
          return {
            bind() {
              return this;
            },
            run() {
              return Promise.resolve({ success: false });
            },
          };
        },
      },
    };
    const response = await handleRequest(
      new Request(origin + "/guide"),
      rejected,
    );
    expect(response.status).toBe(200);
    expect(response.headers.get("X-Guide-Capture")).toBe("failed");
  });
});

describe("consent acknowledgement and monotonic snapshots", () => {
  it("retries consent after a lost response without a second denominator and associates only post-consent events", async () => {
    await call("/guide");
    const id = crypto.randomUUID();
    const first = await post("/api/v1/journeys", {
      consent: true,
      first_actual_audit: "yes",
      request_id: id,
    });
    expect(first.status).toBe(201);
    const firstBody = await first.json();
    const retry = await post("/api/v1/journeys", {
      consent: true,
      first_actual_audit: "yes",
      request_id: id,
    });
    expect(retry.status).toBe(200);
    expect((await retry.json()).token).toBe(firstBody.token);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_journeys").first()).n,
    ).toBe(1);
    const events = (
      await env.DB.prepare(
        "SELECT route,journey_id FROM guide_events ORDER BY id",
      ).all()
    ).results;
    expect(events[0].journey_id).toBeNull();
    expect(events[1].journey_id).toBeTruthy();
    expect(events[2].journey_id).toBe(events[1].journey_id);
    expect(
      (
        await post("/api/v1/journeys", {
          consent: true,
          first_actual_audit: "no",
          request_id: id,
        })
      ).status,
    ).toBe(409);
  });
  it("rejects expired consent retries rather than silently starting another journey", async () => {
    const id = crypto.randomUUID();
    await post("/api/v1/journeys", { consent: true, request_id: id });
    await env.DB.prepare(
      "UPDATE guide_journeys SET expires_at='2000-01-01T00:00:00.000Z'",
    ).run();
    expect(
      (await post("/api/v1/journeys", { consent: true, request_id: id }))
        .status,
    ).toBe(410);
    expect(
      (await env.DB.prepare("SELECT COUNT(*) n FROM guide_journeys").first()).n,
    ).toBe(1);
  });
  it("refuses a delayed refresh that would replace a newer snapshot", async () => {
    const now = new Date();
    await refresh(env, now);
    const before = await env.DB.prepare("SELECT * FROM guide_health").first();
    await expect(refresh(env, new Date(now - 1000))).rejects.toThrow();
    const after = await env.DB.prepare("SELECT * FROM guide_health").first();
    expect(after.generation).toBe(before.generation);
    expect(
      (
        await env.DB.prepare(
          "SELECT COUNT(*) n FROM guide_refresh_guard",
        ).first()
      ).n,
    ).toBe(0);
  });
});

for (const [now, cutoff, previous] of [
  ["2026-03-31T12:00:00Z", "2025-02-28", "2025-02-27"],
  ["2026-05-31T12:00:00Z", "2025-04-30", "2025-04-29"],
  ["2025-03-31T12:00:00Z", "2024-02-29", "2024-02-28"],
]) {
  it(`clamps 13 calendar months at ${now}`, async () => {
    for (const date of [previous, cutoff])
      await env.DB.prepare(
        "INSERT INTO guide_daily(key,date,row_json) VALUES(?,?,?)",
      )
        .bind(
          date,
          date,
          JSON.stringify({ date, count: 1, record_type: "self_report" }),
        )
        .run();
    await refresh(env, new Date(now));
    const rows = (
      await env.DB.prepare("SELECT date FROM guide_daily ORDER BY date").all()
    ).results;
    expect(rows.map((row) => row.date)).toEqual([cutoff]);
  });
}

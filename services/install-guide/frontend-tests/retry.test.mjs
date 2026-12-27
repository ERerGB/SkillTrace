import { test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { webcrypto } from "node:crypto";
import { SCRIPT } from "../src/content.js";

test("expired same-tab reconsent resets reports only after confirmation and preserves ordinary retries", async () => {
  let clock = Date.parse("2026-01-01T00:00:00Z");
  let failConsent = false,
    failReport = false;
  const storage = new Map(),
    events = new Map(),
    requests = [];
  const form = (name, elements) => ({
    elements,
    addEventListener(type, handler) {
      events.set(name + ":" + type, handler);
    },
  });
  const nodes = {
    "#consent": form("consent", {
      consent: { checked: true },
      first_actual_audit: { value: "yes" },
    }),
    "#report": form("report", {
      stage: { value: "actual_audit" },
      outcome: { value: "complete" },
      package_version: { value: "0.10.2" },
    }),
    "#status": { textContent: "" },
    "#new-attempt": form("new-attempt", {}),
  };
  const flows = new Map();
  const fetch = async (path, options) => {
    const body = JSON.parse(options.body);
    requests.push({ path, body });
    if (path === "/api/v1/journeys") {
      if (failConsent)
        return {
          ok: false,
          status: 503,
          json: async () => ({ error: "storage_unconfirmed" }),
        };
      if (!flows.has(body.request_id))
        flows.set(body.request_id, {
          created_at: new Date(clock).toISOString(),
          expires_at: new Date(clock + 86400000).toISOString(),
        });
      return {
        ok: true,
        status: 201,
        json: async () => flows.get(body.request_id),
      };
    }
    return {
      ok: !failReport,
      status: failReport ? 503 : 201,
      json: async () => (failReport ? { error: "storage_unconfirmed" } : {}),
    };
  };
  class ClockDate extends Date {
    static now() {
      return clock;
    }
  }
  vm.runInNewContext(SCRIPT, {
    document: { querySelector: (key) => nodes[key] },
    sessionStorage: {
      getItem: (k) => storage.get(k) || null,
      setItem: (k, v) => storage.set(k, v),
      removeItem: (k) => storage.delete(k),
    },
    fetch,
    crypto: webcrypto,
    Date: ClockDate,
  });
  const submit = (name) =>
    events.get(name + ":submit")({ preventDefault() {} });
  await submit("consent");
  await submit("report");
  const firstReport = requests.at(-1).body.report_id;
  failReport = true;
  await submit("report");
  assert.equal(requests.at(-1).body.report_id, firstReport);
  failReport = false;
  await submit("report");
  assert.equal(requests.at(-1).body.report_id, firstReport);
  clock += 25 * 3600000;
  failConsent = true;
  await submit("consent");
  assert.equal(
    JSON.parse(storage.get("guide_report_retry")).report_id,
    firstReport,
    "uncertain new consent must preserve old report retry state",
  );
  failConsent = false;
  await submit("consent");
  await submit("report");
  const nextReport = requests.at(-1).body.report_id;
  assert.notEqual(
    nextReport,
    firstReport,
    "new confirmed journey must not reuse another journey report id",
  );
  await submit("report");
  assert.equal(requests.at(-1).body.report_id, nextReport);
});

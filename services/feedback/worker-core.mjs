// Public, opt-in diagnostics inbox. It does not execute, forward or publish reports.
export const DESTINATION = "https://feedback.skilltrace.workers.dev/v1/reports";
const REPORT_SCHEMA = "skilltrace-feedback/v1";
const RECEIPT_SCHEMA = "skilltrace-feedback-receipt/v1";
const MAX_BODY = 4096;
const MAX_NOTE_BYTES = 512;
const textEncoder = new TextEncoder();
const headers = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };
const json = (status, value) => Response.json(value, { status, headers });
const deny = (status, code) => json(status, { code });
const sets = {
  domain: new Set(["identity", "collection", "package", "evolution", "delivery", "exit", "general"]),
  platform: new Set(["windows", "macos", "linux", "other"]),
  host: new Set(["codex", "cursor", "claude-code", "grok", "other", "none"]),
  component: new Set(["cli", "plugin", "skill", "workspace", "package", "host", "other"]),
  stage: new Set(["install", "upgrade", "migration", "verify", "rollback", "runtime", "other"]),
  outcome: new Set(["blocked", "failed", "partial", "recovered", "question", "other"]),
  code: new Set(["unsupported_platform", "missing_dependency", "startup_failed",
    "version_mismatch", "stale_entrypoint", "migration_blocked", "unrelated_change",
    "duplicate_installation", "approval_invalid", "preservation_failed", "hook_unverified",
    "network_unavailable", "permissions", "rollback_failed", "other"]),
};
const required = ["schema_version", "nonce", "client_version", "previous_version", "target_version", ...Object.keys(sets)];
const version = /^(?:[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:a[0-9]{1,4}|b[0-9]{1,4}|rc[0-9]{1,4}|\.post[0-9]{1,4}|\.dev[0-9]{1,4})?|unknown)$/;
const notePattern = /[\\/@\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]|(?:https?|file|ftp|ssh):|(?:password|secret|api[_ -]?key|token|authorization)\s*[:=]|(?:bearer\s+|sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{8,})|-----BEGIN|\b[0-9A-Za-z_+=-]{32,}\b|\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b/iu;
function object(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
export function canonical(value) {
  if (object(value)) {
    return "{" + Object.keys(value).sort().map(key => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
  }
  return JSON.stringify(value);
}
const hex = data => Array.from(new Uint8Array(data), b => b.toString(16).padStart(2, "0")).join("");
const hash = async value => hex(await crypto.subtle.digest("SHA-256", textEncoder.encode(value)));

export async function validReport(envelope, raw) {
  if (!object(envelope) || Object.keys(envelope).sort().join(",") !== "destination,report,report_id"
      || envelope.destination !== DESTINATION || typeof envelope.report_id !== "string"
      || envelope.report_id.length !== 64 || !/^[0-9a-f]{64}$/.test(envelope.report_id) || !object(envelope.report)) return false;
  const report = envelope.report;
  if (!required.every(key => Object.hasOwn(report, key))
      || Object.keys(report).some(key => !required.includes(key) && key !== "note")
      || report.schema_version !== REPORT_SCHEMA
      || typeof report.nonce !== "string" || report.nonce.length !== 32 || !/^[0-9a-f]{32}$/.test(report.nonce)) return false;
  for (const key of ["client_version", "previous_version", "target_version"]) {
    if (typeof report[key] !== "string" || report[key] !== report[key].trim() || !version.test(report[key])) return false;
  }
  for (const [key, accepted] of Object.entries(sets)) {
    if (!accepted.has(report[key])) return false;
  }
  if (Object.hasOwn(report, "note") && (typeof report.note !== "string" || !report.note.trim()
      || report.note !== report.note.trim() || textEncoder.encode(report.note).length > MAX_NOTE_BYTES
      || notePattern.test(report.note))) return false;
  // Reject duplicate keys, trailing whitespace, extra transport fields and noncanonical values.
  // The JSON parser alone would silently collapse keys.
  if (raw !== canonical(envelope)) return false;
  return envelope.report_id === await hash(canonical({ destination: DESTINATION, report }));
}

async function readBounded(request) {
  const length = request.headers.get("Content-Length");
  if (length !== null && (!/^[0-9]+$/.test(length) || Number(length) > MAX_BODY)) return null;
  if (!request.body) return null;
  const reader = request.body.getReader();
  const output = new Uint8Array(MAX_BODY);
  let bytes = 0;
  try {
    while (true) {
      const part = await reader.read();
      if (part.done) break;
      if (bytes + part.value.byteLength > MAX_BODY) {
        await reader.cancel();
        return null;
      }
      output.set(part.value, bytes);
      bytes += part.value.byteLength;
    }
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(output.subarray(0, bytes));
  } finally {
    reader.releaseLock();
  }
}

function configured(env) {
  return env.FEEDBACK_ENABLED === "1" && typeof env.FEEDBACK_RATE_KEY === "string"
    && /^[0-9a-f]{64}$/.test(env.FEEDBACK_RATE_KEY) && env.INBOX;
}

async function dayTag(secret, source, day) {
  let key = await crypto.subtle.importKey("raw", textEncoder.encode(secret), {
    name: "HMAC", hash: "SHA-256",
  }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, textEncoder.encode(day + "|" + source)));
}

const adminKey = value => typeof value === "string" && /^[0-9a-f]{64}$/.test(value) && value.length === 64;
function authorized(request, env) {
  const header = request.headers.get("Authorization") || "";
  if (!adminKey(env.FEEDBACK_ADMIN_KEY) || env.FEEDBACK_ADMIN_KEY === env.FEEDBACK_RATE_KEY
      || header.length !== 71 || !header.startsWith("Bearer ")) return false;
  let difference = 0;
  for (let i = 0; i < 64; ++i) difference |= header.charCodeAt(i + 7) ^ env.FEEDBACK_ADMIN_KEY.charCodeAt(i);
  return difference === 0;
}
const stub = env => env.INBOX.getByName("feedback-inbox-v1");

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.origin !== new URL(DESTINATION).origin) return deny(404, "not_found");
    if (url.pathname === "/v1/admin/reports") {
      if (!authorized(request, env)) return deny(401, "unauthorized");
      if (request.method !== "GET") return deny(405, "method_not_allowed");
      const cursors = url.searchParams.getAll("before");
      const cursor = cursors[0] || null;
      if ([...url.searchParams.keys()].some(key => key !== "before")
          || cursors.length > 1 || (cursors.length && !/^[0-9a-f]{64}$/.test(cursor || ""))) {
        return deny(400, "invalid_cursor");
      }
      try {
        if (!env.INBOX) return deny(503, "inbox_unavailable");
        return json(200, await stub(env).list(cursor));
      } catch {
        return deny(503, "inbox_unavailable");
      }
    }
    if (request.url !== DESTINATION) return deny(404, "not_found");
    if (request.method !== "POST") return deny(405, "method_not_allowed");
    if (!configured(env)) return deny(503, "inbox_unavailable");
    const contentType = request.headers.get("Content-Type") || "";
    if (!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(contentType)
        || request.headers.has("Authorization") || request.headers.has("Cookie")) {
      return deny(400, "invalid_report");
    }
    // CF-Connecting-IP comes from the Cloudflare edge; do not trust X-Forwarded-For.
    // No raw address is copied into stored payloads, receipts or diagnostics.
    const source = request.headers.get("CF-Connecting-IP");
    if (!source || source.length > 64 || !/^[0-9a-f.:]+$/i.test(source)) {
      return deny(429, "rate_limited");
    }
    let envelope;
    try {
      const raw = await readBounded(request);
      if (raw === null) return deny(413, "payload_too_large");
      envelope = JSON.parse(raw);
      if (!await validReport(envelope, raw)) return deny(400, "invalid_report");
    } catch {
      return deny(400, "invalid_report");
    }
    try {
      const received = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
      const day = received.slice(0, 10);
      const sourceTag = await dayTag(env.FEEDBACK_RATE_KEY, source, day);
      const receipt = await stub(env).admit(envelope.report_id, received, day, sourceTag, canonical(envelope.report));
      if (!receipt) return deny(429, "rate_limited");
      return json(receipt.status === "accepted" ? 201 : 200, receipt);
    } catch {
      return deny(503, "inbox_unavailable");
    }
  },
  async scheduled(event, env) {
    // Keep retention running even when new admissions are disabled.
    if (env.INBOX) await stub(env).prune(event.scheduledTime);
  },
};

import { Miniflare, convertV4MiniflareOptions } from "miniflare";
import { readFile, readdir } from "node:fs/promises";
const port = Number(process.env.PORT || 8789);
const mf = new Miniflare(
  convertV4MiniflareOptions({
    modules: true,
    scriptPath: "dist/worker.js",
    compatibilityDate: "2026-11-18",
    host: "127.0.0.1",
    port,
    d1Databases: ["DB"],
    bindings: {
      ENVIRONMENT: "local",
      CONTENT_REVISION: "local-preview",
      JOURNEY_SECRET: "local-preview-journey-key",
      STATS_TOKEN: "local-preview-stats-key",
      PROBE_TOKEN: "local-preview-probe-key",
    },
  }),
);
const db = await mf.getD1Database("DB");
const migrations = new URL("../migrations/", import.meta.url);
for (const file of (await readdir(migrations)).filter((name) => name.endsWith(".sql")).sort()) {
  const source = await readFile(new URL(file, migrations), "utf8");
  for (const sql of source.split(";").map((text) => text.trim()).filter(Boolean))
    await db.prepare(sql).run();
}
await mf.dispatchFetch("http://localhost/api/v1/probe", {
  method: "POST",
  headers: { Authorization: "Bearer local-preview-probe-key" },
});
console.log(`Local isolated preview: http://127.0.0.1:${port}/guide`);
console.log(
  "No remote bindings. In-memory D1 is discarded on exit. Fixture keys are local only.",
);
const close = async () => {
  await mf.dispose();
  process.exit(0);
};
process.on("SIGINT", close);
process.on("SIGTERM", close);

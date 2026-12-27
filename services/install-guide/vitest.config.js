import { cloudflareTest, readD1Migrations } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";
export default defineConfig({
  plugins: [
    cloudflareTest(async () => ({
      main: "./src/index.js",
      miniflare: {
        compatibilityDate: "2026-11-18",
        d1Databases: ["DB"],
        bindings: {
          ENVIRONMENT: "local",
          CONTENT_REVISION: "test-revision",
          JOURNEY_SECRET: "test-journey-key-not-production",
          STATS_TOKEN: "test-stats-key-not-production",
          PROBE_TOKEN: "test-probe-key-not-production",
          TEST_MIGRATIONS: await readD1Migrations("./migrations"),
        },
      },
    })),
  ],
  test: { include: ["test/**/*.test.js"], setupFiles: ["./test/setup.js"] },
});

import { defineConfig, devices } from "@playwright/test";

/**
 * 起動中のアプリ（既定は http://localhost:3500）に対して実行します。
 * デモデータを入れ直してから実行してください:
 *   docker compose exec app python -m scripts.seed_demo --force
 * AI は TSUZURI_FAKE_AI=1（API キー不要の決まった応答）で起動しておきます。
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3500",
    locale: "ja-JP",
    timezoneId: "Asia/Tokyo",
    trace: "off",
    ...(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } } : {}),
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
  ],
});

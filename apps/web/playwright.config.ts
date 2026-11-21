import { defineConfig, devices } from "@playwright/test";

// Both servers are started here on their own ports, with the mock adapters, no LLM and a throwaway
// database, so e2e never touches a live marketplace or your real data.
const API = 8200;
const WEB = 3200;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${WEB}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
  webServer: [
    {
      command: `uv run uvicorn sift.main:app --port ${API}`,
      cwd: "../api",
      url: `http://localhost:${API}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite:///./e2e.db",
        ADAPTER_MODE: "mock",
        MOCK_DELAY_MS: "20",
        LLM_PROVIDER: "none",
        SCHEDULER_ENABLED: "false",
        CORS_ORIGINS: `http://localhost:${WEB}`,
        NTFY_URL: "",
        DISCORD_WEBHOOK_URL: "",
        SMTP_HOST: "",
      },
    },
    {
      command: `pnpm exec next dev --port ${WEB}`,
      url: `http://localhost:${WEB}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { NEXT_PUBLIC_API_URL: `http://localhost:${API}` },
    },
  ],
});

import { defineConfig, devices } from "@playwright/test";

// Runs against a live stack. Defaults to the Vite dev server (which proxies /api to the backend on :8000);
// set E2E_BASE_URL=http://localhost:8080 to test the Docker Compose deployment instead.
const baseURL = process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL, trace: "retain-on-failure", screenshot: "only-on-failure", viewport: { width: 1440, height: 900 } },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, testIgnore: /screenshots\.spec/ },
    { name: "screenshots", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }, testMatch: /screenshots\.spec/ },
  ],
  webServer: process.env.E2E_BASE_URL ? undefined : { command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort", url: baseURL, reuseExistingServer: true },
});

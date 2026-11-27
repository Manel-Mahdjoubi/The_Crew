import { defineConfig } from "@playwright/test";

// Outage and recovery test: only the frontend is started here. The test itself starts, stops and
// restarts the REAL backend (python -m uvicorn) to check that the app reports the outage and recovers.
// Run with:  npm run test:outage   (port 8000 must be free before it starts)
export default defineConfig({
  testDir: "./tests/outage",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5173", channel: "chrome", viewport: { width: 1440, height: 900 } },
  webServer: { command: "npm run dev", url: "http://localhost:5173", reuseExistingServer: true, timeout: 60_000 },
});

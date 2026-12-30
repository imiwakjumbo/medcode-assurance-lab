import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against a real dashboard + real API. Start both first:
 *   MEDCODE_API_URL=http://127.0.0.1:8080 MEDCODE_API_TOKEN=<viewer token> npm run start -- -p 3000
 * Then: npm run e2e
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["junit", { outputFile: "../evidence/test-logs/dashboard-playwright-junit.xml" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop-chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile-chromium", use: { ...devices["Pixel 7"] } },
  ],
});

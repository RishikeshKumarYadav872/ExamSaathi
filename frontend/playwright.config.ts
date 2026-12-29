import { defineConfig, devices } from "@playwright/test";

/**
 * Tests in a real browser, against the whole system in Docker. A fake Gemini and a fake Tavily
 * answer, so they cost nothing. How to start them is in docs/06-testing-evaluation.md.
 */
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true, // Every test has its own student, so they cannot disturb each other.
  workers: 2,
  // No second try: a test that fails only sometimes has found something, too.
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_URL ?? "http://localhost:3000",
    // Only our test server signs its own certificate. A real address is checked as usual.
    ignoreHTTPSErrors: process.env.E2E_URL === "https://examsaathi.localhost",
    channel: "chrome", // The Chrome that is already on the computer. Nothing to download.
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "computer", testIgnore: /(phone|outages)\.spec/, use: devices["Desktop Chrome"] },
    { name: "phone", testMatch: /phone\.spec/, use: devices["Pixel 7"] },
    // Stops parts of the system, so nothing else may run at the same time.
    { name: "outages", testMatch: /outages\.spec/, use: devices["Desktop Chrome"] },
  ],
});

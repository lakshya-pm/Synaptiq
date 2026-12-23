import { defineConfig, devices } from "@playwright/test";

const WEB = "http://localhost:3100";
const API = "http://127.0.0.1:8100";

/** Runs the real product: `npm run build` first, and have the backend's Python packages installed. */
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  fullyParallel: true,
  workers: 3,
  expect: { timeout: 15_000 },
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB, trace: "retain-on-failure", ...devices["Desktop Chrome"], channel: "chrome", viewport: { width: 1360, height: 860 } },
  webServer: [
    {
      command: "rm -f e2e.db && alembic upgrade head && uvicorn main:app --port 8100",
      cwd: "chronoreach-backend",
      url: `${API}/api/health`,
      // No keys on purpose: the tests must not depend on an AI service, and nothing can be emailed
      env: {
        DATABASE_URL: "sqlite+aiosqlite:///./e2e.db",
        PUBLIC_URL: WEB,
        OUTBOUND_ENABLED: "false",
        SIMULATED_DAY_SECONDS: "1",
        WORKER_INTERVAL_SECONDS: "0.4",
        GEMINI_API_KEY: "",
        GROQ_API_KEY: "",
        TAVILY_API_KEY: "",
      },
    },
    { command: "npm run start -- -p 3100", url: WEB, env: { BACKEND_URL: API } },
  ],
});

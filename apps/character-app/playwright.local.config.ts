import { defineConfig, devices } from "@playwright/test"

/**
 * Playwright config for the local full-stack runner (#432, slice S1).
 *
 * Not run directly: `npm run e2e:local` (e2e-local/run.mjs) starts Flask on a
 * throwaway SQLite database, then passes this config the server's address and a
 * signed-in staff session through the two variables below. Kept apart from
 * playwright.config.ts (hermetic, stubbed API, runs in CI) and
 * playwright.live.config.ts (a real deployment, needs Discord).
 *
 * See docs/LOCAL_E2E_RUNNER.md.
 */

const baseURL = process.env.E2E_LOCAL_BASE_URL
const storageState = process.env.E2E_LOCAL_STORAGE_STATE
if (!baseURL || !storageState) {
    throw new Error("Run this through `npm run e2e:local`; it starts the server and sets the address and session.")
}
// Belt and braces: the runner only ever starts a loopback server.
const host = new URL(baseURL).hostname
if (host !== "127.0.0.1" && host !== "localhost") {
    throw new Error(`Refusing to run the local e2e specs against "${host}". They are for the throwaway local server only.`)
}

export default defineConfig({
    testDir: "./e2e-local",
    testMatch: /.*\.spec\.ts/,
    // One server, one database: parallel specs would race each other's drafts.
    fullyParallel: false,
    workers: 1,
    timeout: 120_000,
    expect: { timeout: 20_000 },
    retries: 0,
    reporter: "list",
    outputDir: "test-results/e2e-local",
    use: {
        baseURL,
        storageState,
        trace: "retain-on-failure",
        screenshot: "only-on-failure",
        video: "retain-on-failure",
    },
    projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
})

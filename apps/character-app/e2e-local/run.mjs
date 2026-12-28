#!/usr/bin/env node
/**
 * Local full-stack e2e runner (#432, slice S1).
 *
 *   npm run e2e:local                 build the SPA, start Flask, run the specs, stop
 *   npm run e2e:local -- --skip-build reuse the SPA already built into apps/web
 *   npm run e2e:local -- --keep       keep the scratch directory (database, logs)
 *   npm run e2e:local -- --headed     any other flag goes to `playwright test`
 *
 * Starts the real Flask app on a fresh SQLite database in a temporary
 * directory, signed in as a made-up staff user, and drives it with Playwright.
 * No .env, no credentials, no Turso, no Google Sheets, no Discord, no dev or
 * production site. It is not part of CI. See docs/LOCAL_E2E_RUNNER.md.
 */
import { spawn, spawnSync } from "node:child_process"
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { delimiter, dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const here = dirname(fileURLToPath(import.meta.url))
const appDir = resolve(here, "..")
const webDir = resolve(appDir, "../web")

const argv = process.argv.slice(2)
const flags = { skipBuild: false, keep: false }
const playwrightArgs = []
for (const arg of argv) {
    if (arg === "--skip-build") flags.skipBuild = true
    else if (arg === "--keep") flags.keep = true
    else playwrightArgs.push(arg)
}

// The only variables the children inherit. Anything else in this shell, such
// as a stray GOOGLE_* or TURSO_* variable, never reaches Flask or the build.
const SAFE_ENV_NAMES = ["PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "TERM", "SHELL", "CI"]
const safeEnv = Object.fromEntries(
    SAFE_ENV_NAMES.filter((name) => process.env[name] !== undefined).map((name) => [name, process.env[name]])
)

function log(message) {
    console.log(`[e2e-local] ${message}`)
}

function fail(message, code = 1) {
    console.error(`[e2e-local] ${message}`)
    cleanup()
    process.exit(code)
}

function pythonCommand() {
    const candidates = [
        process.env.E2E_LOCAL_PYTHON,
        join(webDir, "venv/bin/python"),
        join(webDir, "venv/Scripts/python.exe"),
        "python3.12",
    ].filter(Boolean)
    for (const candidate of candidates) {
        const probe = spawnSync(candidate, ["-c", "import flask, flask_sqlalchemy, flask_migrate, flask_limiter, flask_wtf"], {
            env: safeEnv,
            encoding: "utf8",
        })
        if (probe.status === 0) return candidate
    }
    return null
}

function runStep(label, command, args) {
    log(label)
    const result = spawnSync(command, args, { cwd: appDir, env: safeEnv, stdio: "inherit" })
    if (result.status !== 0) fail(`${label} failed (exit ${result.status ?? result.signal}).`)
}

let scratch = null
let server = null
let serverLog = ""

function cleanup() {
    if (server && server.exitCode === null && server.signalCode === null) {
        server.stdin.end() // EOF is the launcher's cue to shut down cleanly
        const deadline = Date.now() + 10_000
        while (server.exitCode === null && server.signalCode === null && Date.now() < deadline) {
            spawnSync("sleep", ["0.1"])
        }
        if (server.exitCode === null && server.signalCode === null) server.kill("SIGKILL")
    }
    server = null
    if (scratch && !flags.keep) rmSync(scratch, { recursive: true, force: true })
    else if (scratch) log(`kept scratch directory: ${scratch}`)
    scratch = null
}

for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
    process.on(signal, () => fail(`received ${signal}, shutting down.`, 130))
}
process.on("exit", () => cleanup())

const python = pythonCommand()
if (!python) {
    fail(
        "No usable Python 3.12 with the web app's dependencies.\n" +
            "  cd apps/web && python3.12 -m venv venv && ./venv/bin/pip install -r requirements.txt\n" +
            "  (or point E2E_LOCAL_PYTHON at an interpreter that has them installed)"
    )
}

if (!flags.skipBuild) {
    // The catalogues and the built SPA land in apps/web/app/static/character-app
    // (gitignored). The server serves the SPA from there and approval reads the
    // catalogues, so a stale build would test yesterday's wizard.
    runStep("building the loresheet and discipline catalogues", "npm", ["run", "catalog"])
    runStep("building the SPA into apps/web/app/static/character-app", "npm", ["run", "build"])
} else if (!existsSync(join(webDir, "app/static/character-app/index.html"))) {
    fail("--skip-build was given but apps/web/app/static/character-app/index.html does not exist.")
}

scratch = mkdtempSync(join(tmpdir(), "mcbn-e2e-local-"))
log(`scratch directory: ${scratch}`)

server = spawn(python, [join(here, "server.py"), "--scratch", scratch], {
    cwd: scratch,
    env: safeEnv,
    stdio: ["pipe", "pipe", "pipe"],
})
const collect = (chunk) => {
    serverLog += chunk.toString()
    if (serverLog.length > 20_000) serverLog = serverLog.slice(-20_000)
}
server.stdout.on("data", collect)
server.stderr.on("data", collect)

const readyPath = join(scratch, "ready.json")
const startedAt = Date.now()
while (!existsSync(readyPath)) {
    if (server.exitCode !== null || server.signalCode !== null) {
        fail(`the Flask launcher exited before it was ready.\n${serverLog}`)
    }
    if (Date.now() - startedAt > 120_000) fail(`the Flask launcher was not ready after 120s.\n${serverLog}`)
    await new Promise((done) => setTimeout(done, 200))
}
const { port } = JSON.parse(readFileSync(readyPath, "utf8"))
const baseURL = `http://127.0.0.1:${port}`
log(`Flask is up at ${baseURL}`)

const health = await fetch(`${baseURL}/api/health`).catch(() => null)
if (!health || !health.ok) {
    fail(`GET /api/health did not answer 200.\n${serverLog}`)
}

const playwright = spawn(
    process.execPath,
    [join(appDir, "node_modules/@playwright/test/cli.js"), "test", "--config=playwright.local.config.ts", ...playwrightArgs],
    {
        cwd: appDir,
        env: {
            ...safeEnv,
            E2E_LOCAL_BASE_URL: baseURL,
            E2E_LOCAL_STORAGE_STATE: join(scratch, "storage-state.json"),
        },
        stdio: "inherit",
    }
)
const exitCode = await new Promise((done) => {
    playwright.on("exit", (code, signal) => done(code ?? (signal ? 1 : 0)))
})

if (exitCode !== 0 && serverLog.trim()) {
    console.error(`[e2e-local] server output (tail):\n${serverLog.slice(-4000)}`)
}
cleanup()
log(exitCode === 0 ? "passed; server stopped." : `failed (exit ${exitCode}); server stopped.`)
process.exit(exitCode)

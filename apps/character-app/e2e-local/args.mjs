/**
 * What `npm run e2e:local -- <args>` may pass on to `playwright test`.
 *
 * run.mjs fixes the config (playwright.local.config.ts pins the loopback server
 * and the e2e-local test directory). Anything that could swap the config, the
 * project, the browser, the test directory or the output location would undo
 * that, so the arguments are checked against an allow-list instead of a
 * deny-list: an option Playwright adds later is refused until it is added here.
 *
 * Rejected on purpose, among others: -c/--config (it could select the live suite,
 * whose default target is the dev site), --project, --browser, --output, --ui,
 * --shard, --test-list, --tsconfig, -u/--update-snapshots, and `--`.
 *
 * It also holds checkNodePath, the one other check run.mjs makes before it starts
 * anything, kept here so the same test file covers both.
 */
import { isAbsolute } from "node:path"

/** Options that take no value. */
const FLAG_OPTIONS = new Set([
    "--headed",
    "--list",
    "--quiet",
    "--fully-parallel",
    "--forbid-only",
    "--fail-on-flaky-tests",
    "--last-failed",
    "--pass-with-no-tests",
])

/** Options that take a value, mapped to a check of that value (null: any non-empty). */
const VALUE_OPTIONS = new Map([
    ["--repeat-each", (v) => /^\d+$/.test(v)],
    ["--grep", null],
    ["-g", null],
    ["--grep-invert", null],
    ["--workers", (v) => /^\d+%?$/.test(v)],
    ["-j", (v) => /^\d+%?$/.test(v)],
    ["--retries", (v) => /^\d+$/.test(v)],
    ["--timeout", (v) => /^\d+$/.test(v)],
    ["--max-failures", (v) => /^\d+$/.test(v)],
    ["--global-timeout", (v) => /^\d+$/.test(v)],
    ["--trace", (v) => ["on", "off", "on-first-retry", "on-all-retries", "retain-on-failure", "retain-on-first-failure"].includes(v)],
    // Reporters that write files are left out.
    ["--reporter", (v) => v.split(",").every((r) => ["list", "line", "dot", "null"].includes(r))],
])

/** `--debug` is a flag, or `--debug=inspector|cli`; a bare following word is a test filter. */
const DEBUG_VALUES = new Set(["inspector", "cli"])

/**
 * @param {string[]} args
 * @returns {{ ok: true, args: string[] } | { ok: false, error: string }}
 */
export function checkPlaywrightArgs(args) {
    const out = []
    for (let i = 0; i < args.length; i++) {
        const arg = args[i]
        if (arg === "--") return refuse("`--` is not accepted; pass options and test filters directly.")
        if (!arg.startsWith("-")) {
            const bad = badFilter(arg)
            if (bad) return refuse(bad)
            out.push(arg)
            continue
        }
        // Split --name=value; short options may carry the value attached (-j4, -gfoo).
        const long = arg.startsWith("--")
        const eq = arg.indexOf("=")
        let name = long ? (eq === -1 ? arg : arg.slice(0, eq)) : arg.slice(0, 2)
        let value = long ? (eq === -1 ? undefined : arg.slice(eq + 1)) : arg.length > 2 ? arg.slice(2) : undefined

        if (name === "--debug") {
            if (value !== undefined && !DEBUG_VALUES.has(value)) return refuse(`--debug=${value} is not accepted.`)
            out.push(arg)
            continue
        }
        if (FLAG_OPTIONS.has(name)) {
            if (value !== undefined) return refuse(`${name} takes no value.`)
            out.push(arg)
            continue
        }
        if (VALUE_OPTIONS.has(name)) {
            if (value === undefined) {
                value = args[++i]
                if (value === undefined || value === "") return refuse(`${name} needs a value.`)
            }
            const valid = VALUE_OPTIONS.get(name)
            if (valid && !valid(value)) return refuse(`${name} was given a value that is not accepted: ${JSON.stringify(value)}.`)
            if (!valid && value === "") return refuse(`${name} needs a value.`)
            out.push(long ? `${name}=${value}` : name, ...(long ? [] : [value]))
            continue
        }
        if (name === "-c" || name === "--config") {
            return refuse(`${name} is not accepted: the runner always uses playwright.local.config.ts, which pins the local server.`)
        }
        return refuse(`${arg.split("=")[0]} is not an option the local runner accepts.`)
    }
    return { ok: true, args: out }
}

/** A positional is a regex filter on test file paths inside the configured test directory. */
function badFilter(arg) {
    if (arg === "" || arg.includes("\0")) return "an empty or invalid test filter."
    if (isAbsolute(arg)) return `${JSON.stringify(arg)}: test filters must be relative to apps/character-app.`
    if (arg.split(/[\\/]/).includes("..")) return `${JSON.stringify(arg)}: test filters may not contain "..".`
    if (/^(e2e|e2e-live)([\\/]|$)/.test(arg)) return `${JSON.stringify(arg)}: only e2e-local/ specs run here.`
    return null
}

function refuse(error) {
    return { ok: false, error }
}

/**
 * Is this Node one the launcher's sweep can find? server.py recognises the run's
 * Playwright in `ps` by `<path>/node --title=e2e-local-<token> ...`. `ps` flattens
 * argv into one string, so a path with whitespace in it cannot be split reliably, and
 * a binary not named exactly `node` (`nodejs`, `node22`, `bun`) would not match the
 * pattern, so a runner killed outright would leave Playwright behind.
 *
 * @param {string} execPath process.execPath
 * @returns {string | null} why the runner must refuse to start, or null
 */
export function checkNodePath(execPath) {
    if (/\s/.test(execPath)) return `Node's path contains whitespace (${execPath}); use a Node installed elsewhere.`
    const binary = execPath.split(/[\\/]/).pop()
    if (binary !== "node") {
        return `Node's binary is named ${JSON.stringify(binary)} (${execPath}), not "node"; the launcher's leftover-process sweep only matches "node". Use a Node installed as "node".`
    }
    return null
}

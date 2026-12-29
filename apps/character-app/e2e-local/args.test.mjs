// Run with: node --test e2e-local/args.test.mjs   (run.mjs does this before it starts a server)
import assert from "node:assert/strict"
import { test } from "node:test"
import { checkNodePath, checkPlaywrightArgs } from "./args.mjs"

const refused = (args) => {
    const result = checkPlaywrightArgs(args)
    assert.equal(result.ok, false, `expected ${JSON.stringify(args)} to be refused`)
    assert.ok(result.error.length > 0)
    return result.error
}
const accepted = (args) => {
    const result = checkPlaywrightArgs(args)
    assert.equal(result.ok, true, `expected ${JSON.stringify(args)} to pass: ${result.error}`)
    return result.args
}

test("config overrides are refused in every spelling", () => {
    refused(["--config", "playwright.live.config.ts"])
    refused(["--config=playwright.live.config.ts"])
    refused(["-c", "playwright.live.config.ts"])
    refused(["-cplaywright.live.config.ts"])
    refused(["-c=playwright.live.config.ts"])
    // After other, allowed options too.
    refused(["--headed", "--grep", "roster", "--config=playwright.live.config.ts"])
    assert.match(refused(["--config=x"]), /playwright\.local\.config\.ts/)
})

test("options that change what or where Playwright runs are refused", () => {
    for (const args of [
        ["--project", "login"],
        ["--project=chromium"],
        ["--browser", "webkit"],
        ["--output", "/tmp/out"],
        ["--ui"],
        ["--ui-host=0.0.0.0"],
        ["--shard", "1/2"],
        ["--test-list", "list.txt"],
        ["--tsconfig", "other.json"],
        ["--update-snapshots"],
        ["-u"],
        ["--testDir", "e2e-live"],
        ["--test-dir=e2e-live"],
        ["--base-url", "https://dev.mcbn.jkomg.us"],
        ["--reporter=html"],
        ["--reporter", "json"],
        ["--trace", "bogus"],
        ["--repeat-each", "many"],
        ["--workers=abc"],
        ["--debug=bogus"],
        ["--headed=true"],
        ["--grep"],
        ["--"],
        ["--unknown-future-option"],
    ]) {
        refused(args)
    }
})

test("test filters stay inside e2e-local", () => {
    refused(["/etc/passwd"])
    refused(["../e2e-live/character-creation-live.spec.ts"])
    refused(["e2e-live/character-creation-live.spec.ts"])
    refused(["e2e/character-creation.spec.ts"])
    refused(["e2e-local/../e2e-live/x"])
    accepted(["e2e-local/character-creation-local.spec.ts"])
    accepted(["character-creation-local"])
})

test("the options agents need are passed through unchanged", () => {
    assert.deepEqual(accepted(["--repeat-each=60"]), ["--repeat-each=60"])
    assert.deepEqual(accepted(["--repeat-each", "60"]), ["--repeat-each=60"])
    assert.deepEqual(accepted(["--headed", "--debug"]), ["--headed", "--debug"])
    assert.deepEqual(accepted(["-g", "roster"]), ["-g", "roster"])
    assert.deepEqual(accepted(["--grep=roster page"]), ["--grep=roster page"])
    assert.deepEqual(accepted(["-j", "1"]), ["-j", "1"])
    assert.deepEqual(accepted(["--workers=50%", "--retries=1", "--timeout=30000", "--trace=on"]), [
        "--workers=50%",
        "--retries=1",
        "--timeout=30000",
        "--trace=on",
    ])
    assert.deepEqual(accepted(["--reporter=list,dot", "--list", "--pass-with-no-tests"]), [
        "--reporter=list,dot",
        "--list",
        "--pass-with-no-tests",
    ])
    assert.deepEqual(accepted([]), [])
})

test("a Node the leftover-process sweep cannot match is refused", () => {
    // Whitespace anywhere in the path: `ps` cannot be split reliably.
    for (const path of ["/Users/some one/.nvm/bin/node", "/opt/my node/bin/node", "/usr/local/bin/node ", "C:\\Program Files\\nodejs\\node.exe"]) {
        assert.match(checkNodePath(path) ?? "", /whitespace/, path)
    }
    // A binary not named exactly `node` is not matched by is_tagged in server.py.
    for (const path of ["/usr/bin/nodejs", "/opt/node22/bin/node22", "/opt/node/bin/bun", "/usr/local/bin/node-24", "/usr/local/bin/mynode"]) {
        assert.match(checkNodePath(path) ?? "", /not "node"/, path)
    }
})

test("an ordinary Node path is accepted", () => {
    for (const path of ["/usr/local/bin/node", "/opt/homebrew/bin/node", "/Users/me/.nvm/versions/node/v24.22.3/bin/node", "/opt/node/bin/node"]) {
        assert.equal(checkNodePath(path), null, path)
    }
})

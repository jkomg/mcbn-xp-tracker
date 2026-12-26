import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it } from "vitest"
import { Ceremonies } from "~/data/Ceremonies"

// Issue #545 item 2. The web app checks Ceremony prerequisites at submit from its own
// copy of `prerequisitePowers` (apps/web/app/cc_ceremonies.py). This keeps the copy equal
// to Ceremonies.ts: a Ceremony added or changed here fails until the table is updated.
// The web app's own test (apps/web/tests/test_cc_ceremonies.py) compares the same files.

describe("the web app's table of Ceremony prerequisites", () => {
    it("equals Ceremonies.ts", () => {
        const source = readFileSync(resolve(process.cwd(), "../web/app/cc_ceremonies.py"), "utf8")
        const start = source.indexOf("CEREMONY_PREREQUISITES: dict")
        const block = source.slice(start, source.indexOf("\n}", start))
        const parsed = new Map<string, string[]>()
        for (const line of block.split("\n").slice(1)) {
            const m = line.match(/^\s+(?:'([^']+)'|"([^"]+)"):\s*\((.*)\),$/)
            expect(m, `unparsed table line: ${line}`).not.toBeNull()
            const powers = [...m![3].matchAll(/'([^']+)'|"([^"]+)"/g)].map((p) => p[1] ?? p[2])
            parsed.set(m![1] ?? m![2], powers)
        }
        const expected = new Map(Ceremonies.map((c) => [c.name, c.prerequisitePowers]))
        expect([...parsed]).toEqual([...expected])
        expect(parsed.size).toBeGreaterThan(20)
    })
})

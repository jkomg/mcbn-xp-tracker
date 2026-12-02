import { describe, expect, it } from "vitest"
import { isAncillaModeOpen } from "../generator/creationPaths"

describe("ancilla creation paths", () => {
    it("offers only the standard path", () => {
        expect(isAncillaModeOpen("standard")).toBe(true)
        expect(isAncillaModeOpen("in_memoriam")).toBe(false)
    })
})

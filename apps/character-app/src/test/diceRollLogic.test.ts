import { describe, expect, it } from "vitest"
import {
    availableWillpower,
    canWillpowerReroll,
    describeRollOutcome,
    dieFromUnit,
    hungerDiceCount,
    isRemorseTestDisabled,
    isRouseCheckDisabled,
    normalizeDifficulty,
    pickMobileRerollDice,
    remorseDiceCount,
    resolveRemorseTest,
    resolveRouseCheck,
    rollD10,
    scoreDice,
    toggleSelectedDie,
    withRerollWillpowerCost
} from "~/character_sheet/components/diceRollModal/diceRollLogic"

/**
 * Tests of the roller's pure logic with injected random sources. Where a test
 * is marked CURRENT BEHAVIOUR, it pins what the code does today; whether that
 * matches the V5 rules is an open owner question (see the PR report).
 */

const reg = (value: number) => ({ value, isBloodDie: false })
const hun = (value: number) => ({ value, isBloodDie: true })
const seq = (...units: number[]) => {
    let i = 0
    return () => units[i++ % units.length]
}

describe("random source", () => {
    it("maps [0,1) onto faces 1-10 with exact boundaries", () => {
        expect(dieFromUnit(0)).toBe(1)
        expect(dieFromUnit(0.0999)).toBe(1)
        expect(dieFromUnit(0.1)).toBe(2)
        expect(dieFromUnit(0.5)).toBe(6)
        expect(dieFromUnit(0.9)).toBe(10)
        expect(dieFromUnit(0.999999)).toBe(10)
    })

    it("rollD10 uses the injected source", () => {
        expect(rollD10(seq(0, 0.5, 0.95))).toBe(1)
        const r = seq(0, 0.5, 0.95)
        expect([rollD10(r), rollD10(r), rollD10(r)]).toEqual([1, 6, 10])
    })
})

describe("successes", () => {
    it("counts 6-9 as one success each and 1-5 as none", () => {
        for (let v = 1; v <= 5; v++) expect(scoreDice([reg(v)]).totalSuccesses).toBe(0)
        for (let v = 6; v <= 9; v++) {
            expect(scoreDice([reg(v)])).toMatchObject({
                totalSuccesses: 1,
                results: [{ type: "success", value: v }]
            })
        }
    })

    it("counts a single 10 as one success (a lone critical entry)", () => {
        expect(scoreDice([reg(10)])).toMatchObject({
            totalSuccesses: 1,
            results: [{ type: "critical", value: 10 }]
        })
    })

    it("an empty pool scores nothing", () => {
        expect(scoreDice([])).toMatchObject({ totalSuccesses: 0, results: [] })
    })
})

describe("criticals", () => {
    it("a pair of 10s is worth 4 successes", () => {
        expect(scoreDice([reg(10), reg(10)]).totalSuccesses).toBe(4)
    })

    it("two pairs are worth 8; a third 10 adds one", () => {
        expect(scoreDice([10, 10, 10, 10].map(reg)).totalSuccesses).toBe(8)
        expect(scoreDice([10, 10, 10].map(reg)).totalSuccesses).toBe(5)
    })

    it("pairs add to ordinary successes", () => {
        expect(scoreDice([reg(10), reg(10), reg(7), reg(2)]).totalSuccesses).toBe(5)
    })

    it("pairs 10s regardless of whether they are Hunger or regular dice", () => {
        expect(scoreDice([reg(10), hun(10)]).totalSuccesses).toBe(4)
    })
})

describe("Hunger dice", () => {
    it("replace regular dice up to the pool size", () => {
        expect(hungerDiceCount(0, 5)).toBe(0)
        expect(hungerDiceCount(2, 5)).toBe(2)
        expect(hungerDiceCount(5, 5)).toBe(5)
        expect(hungerDiceCount(4, 2)).toBe(2)
        expect(hungerDiceCount(3, 0)).toBe(0)
    })

    it("a Hunger 6-9 is a blood-success worth one success", () => {
        expect(scoreDice([hun(8)])).toMatchObject({
            totalSuccesses: 1,
            results: [{ type: "blood-success", value: 8 }]
        })
    })
})

describe("messy critical", () => {
    it("a critical pair including a Hunger 10 yields a blood-critical entry and 4 successes", () => {
        const { results, totalSuccesses } = scoreDice([reg(10), hun(10)])
        expect(totalSuccesses).toBe(4)
        expect(results.map((r) => r.type).sort()).toEqual(["blood-critical", "critical"])
    })

    it("a critical pair of regular dice has no blood-critical entry", () => {
        const { results } = scoreDice([reg(10), reg(10), hun(3)])
        expect(results.some((r) => r.type === "blood-critical")).toBe(false)
    })

    it("a lone Hunger 10 (no pair) still shows the blood-critical icon and scores 1, but is not a messy critical", () => {
        const scored = scoreDice([hun(10)])
        expect(scored).toMatchObject({
            totalSuccesses: 1,
            results: [{ type: "blood-critical", value: 10 }]
        })
        expect(scored.messyCritical).toBe(false)
    })

    it("a pair of 10s with at least one Hunger die is a messy critical (owner Q15)", () => {
        expect(scoreDice([reg(10), hun(10)]).messyCritical).toBe(true)
        expect(scoreDice([hun(10), hun(10)]).messyCritical).toBe(true)
    })

    it("a pair of regular 10s is a critical, not a messy critical", () => {
        const scored = scoreDice([reg(10), reg(10), hun(3)])
        expect(scored.totalSuccesses).toBe(4)
        expect(scored.messyCritical).toBe(false)
    })

    it("a lone regular 10 with a lone Hunger 10 pair up, so the roll is messy", () => {
        expect(scoreDice([reg(10), hun(10)]).totalSuccesses).toBe(4)
        expect(scoreDice([reg(10), hun(10)]).messyCritical).toBe(true)
    })

    it("a Hunger 10 left over after a regular pair still makes the critical messy, whatever the dice order", () => {
        expect(scoreDice([reg(10), reg(10), hun(10)]).messyCritical).toBe(true)
        expect(scoreDice([hun(10), reg(10), reg(10)]).messyCritical).toBe(true)
        expect(scoreDice([reg(10), reg(10), hun(10)]).totalSuccesses).toBe(5)
    })

    it("no 10s, or a single 10, is never messy", () => {
        expect(scoreDice([reg(8), hun(7)]).messyCritical).toBe(false)
        expect(scoreDice([reg(10), hun(9)]).messyCritical).toBe(false)
    })
})

describe("bestial failure", () => {
    it("a failed roll with a Hunger 1 yields bestial-failure and 0 successes", () => {
        const scored = scoreDice([reg(4), hun(1)])
        expect(scored).toMatchObject({
            totalSuccesses: 0,
            results: [{ type: "bestial-failure", value: 1 }]
        })
        expect(scored.bestialFailure).toBe(true)
    })

    it("a regular 1 is not a bestial failure", () => {
        const scored = scoreDice([reg(1), hun(3)])
        expect(scored.results).toEqual([])
        expect(scored.bestialFailure).toBe(false)
    })

    it("a Hunger 1 on a roll that succeeds is not a bestial failure (owner Q16)", () => {
        const scored = scoreDice([reg(8), reg(9), hun(1)])
        expect(scored.totalSuccesses).toBe(2)
        expect(scored.failed).toBe(false)
        expect(scored.bestialFailure).toBe(false)
        expect(scored.results.map((r) => r.type)).not.toContain("bestial-failure")
    })

    it("a Hunger 1 is scored as bestial-failure, never as a success", () => {
        expect(scoreDice([hun(1)]).totalSuccesses).toBe(0)
    })

    it("with a difficulty, the roll fails when successes fall short of it, and a Hunger 1 is then bestial", () => {
        const dice = [reg(8), reg(9), hun(1)]
        const short = scoreDice(dice, 3)
        expect(short.totalSuccesses).toBe(2)
        expect(short.failed).toBe(true)
        expect(short.bestialFailure).toBe(true)
        expect(short.results.map((r) => r.type)).toContain("bestial-failure")

        const met = scoreDice(dice, 2)
        expect(met.failed).toBe(false)
        expect(met.bestialFailure).toBe(false)
    })

    it("a roll that is not a failure never reports a bestial failure", () => {
        expect(scoreDice([hun(10), reg(10), hun(1)]).bestialFailure).toBe(false)
    })
})

describe("difficulty", () => {
    it("blank difficulty: only zero successes fails (owner Q16)", () => {
        expect(scoreDice([reg(2)]).failed).toBe(true)
        expect(scoreDice([reg(6)]).failed).toBe(false)
        expect(scoreDice([reg(2)], null).failed).toBe(true)
        expect(scoreDice([reg(6)], null).failed).toBe(false)
        expect(scoreDice([reg(6)]).margin).toBeNull()
        expect(scoreDice([reg(6)]).difficulty).toBeNull()
    })

    it("with a difficulty, fails on fewer successes than the difficulty and passes on equal or more", () => {
        const two = [reg(6), reg(7), reg(2)]
        expect(scoreDice(two, 3).failed).toBe(true)
        expect(scoreDice(two, 2).failed).toBe(false)
        expect(scoreDice(two, 1).failed).toBe(false)
    })

    it("reports the margin against the difficulty (negative when short)", () => {
        const two = [reg(6), reg(7), reg(2)]
        expect(scoreDice(two, 3)).toMatchObject({ difficulty: 3, margin: -1 })
        expect(scoreDice(two, 2)).toMatchObject({ difficulty: 2, margin: 0 })
        expect(scoreDice(two, 1)).toMatchObject({ difficulty: 1, margin: 1 })
    })

    it("a critical pair (4 successes) can meet a high difficulty", () => {
        expect(scoreDice([reg(10), reg(10)], 4).failed).toBe(false)
        expect(scoreDice([reg(10), reg(10)], 5).failed).toBe(true)
    })

    it("normalizeDifficulty treats blank, zero, negative and junk as no difficulty", () => {
        for (const v of [undefined, null, "", "  ", 0, -2, Number.NaN, "abc"]) {
            expect(normalizeDifficulty(v)).toBeNull()
        }
    })

    it("normalizeDifficulty keeps positive whole numbers and rounds fractions down", () => {
        expect(normalizeDifficulty(3)).toBe(3)
        expect(normalizeDifficulty("4")).toBe(4)
        expect(normalizeDifficulty(2.9)).toBe(2)
        expect(normalizeDifficulty(0.5)).toBeNull()
    })
})

describe("roll outcome text", () => {
    it("labels a bestial failure first, then a messy critical, then a plain failure", () => {
        expect(describeRollOutcome(scoreDice([reg(3), hun(1)])).label).toBe("Bestial Failure")
        expect(describeRollOutcome(scoreDice([reg(10), hun(10)])).label).toBe("Messy Critical")
        expect(describeRollOutcome(scoreDice([reg(3)])).label).toBe("Failed")
    })

    it("says nothing extra for a plain success with no difficulty", () => {
        expect(describeRollOutcome(scoreDice([reg(7)]))).toEqual({ label: null, detail: null })
    })

    it("with a difficulty, a pass is labelled Success and the detail gives the margin", () => {
        expect(describeRollOutcome(scoreDice([reg(7), reg(8)], 2))).toEqual({
            label: "Success",
            detail: "Difficulty 2: margin of 0"
        })
        expect(describeRollOutcome(scoreDice([reg(7), reg(8), reg(9)], 2)).detail).toBe(
            "Difficulty 2: margin of 1"
        )
    })

    it("with a difficulty, a miss says how many successes are missing", () => {
        expect(describeRollOutcome(scoreDice([reg(7), reg(2)], 3))).toEqual({
            label: "Failed",
            detail: "Difficulty 3: missing 2"
        })
    })

    it("a messy critical that meets its difficulty keeps the Messy Critical label", () => {
        expect(describeRollOutcome(scoreDice([reg(10), hun(10)], 3))).toEqual({
            label: "Messy Critical",
            detail: "Difficulty 3: margin of 1"
        })
    })
})

describe("Willpower reroll", () => {
    const pc = (willpower: number, sup = 0, agg = 0) => ({
        willpower,
        ephemeral: { superficialWillpowerDamage: sup, aggravatedWillpowerDamage: agg }
    })

    it("available Willpower is the rating minus superficial and aggravated damage", () => {
        expect(availableWillpower(pc(5))).toBe(5)
        expect(availableWillpower(pc(5, 2, 1))).toBe(2)
        expect(availableWillpower({ willpower: 4 })).toBe(4)
    })

    it("costs exactly 1 superficial Willpower damage and leaves the rest alone", () => {
        const before = { ...pc(5, 1, 2), name: "x" }
        const after = withRerollWillpowerCost(before)
        expect(after.ephemeral?.superficialWillpowerDamage).toBe(2)
        expect(after.ephemeral?.aggravatedWillpowerDamage).toBe(2)
        expect(after.name).toBe("x")
        expect(before.ephemeral.superficialWillpowerDamage).toBe(1)
        expect(withRerollWillpowerCost({ willpower: 3 } as { ephemeral?: { superficialWillpowerDamage?: number } }).ephemeral?.superficialWillpowerDamage).toBe(1)
    })

    it("desktop: allows 1 to 3 selected dice, not 0 and not 4", () => {
        const base = { available: 3, isMobile: false, rerollableCount: 9 }
        expect(canWillpowerReroll({ ...base, selectedCount: 0 })).toBe(false)
        expect(canWillpowerReroll({ ...base, selectedCount: 1 })).toBe(true)
        expect(canWillpowerReroll({ ...base, selectedCount: 3 })).toBe(true)
        expect(canWillpowerReroll({ ...base, selectedCount: 4 })).toBe(false)
    })

    it("is unavailable when Willpower is exhausted (desktop and mobile)", () => {
        const exhausted = availableWillpower(pc(3, 2, 1))
        expect(exhausted).toBe(0)
        expect(
            canWillpowerReroll({ available: exhausted, isMobile: false, selectedCount: 2, rerollableCount: 2 })
        ).toBe(false)
        expect(
            canWillpowerReroll({ available: exhausted, isMobile: true, selectedCount: 0, rerollableCount: 2 })
        ).toBe(false)
    })

    it("the selection toggles and is capped at 3 dice", () => {
        let sel = new Set<number>()
        for (const id of [1, 2, 3, 4]) sel = toggleSelectedDie(sel, id)
        expect([...sel]).toEqual([1, 2, 3])
        sel = toggleSelectedDie(sel, 2)
        expect([...sel]).toEqual([1, 3])
        sel = toggleSelectedDie(sel, 4)
        expect([...sel]).toEqual([1, 3, 4])
    })

    it("mobile: a reroll is available whenever any non-Hunger die failed (the cap is applied to the dice picked)", () => {
        expect(
            canWillpowerReroll({ available: 1, isMobile: true, selectedCount: 0, rerollableCount: 7 })
        ).toBe(true)
    })

    describe("mobile auto-pick (owner Q17: capped at 3)", () => {
        const die = (id: number, value: number, isBloodDie = false) => ({ id, value, isBloodDie })

        it("rerolls every non-Hunger failed die when there are 3 or fewer", () => {
            expect(pickMobileRerollDice([die(1, 4), die(2, 9), die(3, 2)]).sort()).toEqual([1, 3])
        })

        it("caps at 3 dice, picking the lowest-valued failures first", () => {
            const dice = [die(1, 5), die(2, 3), die(3, 4), die(4, 1), die(5, 2), die(6, 8)]
            expect(pickMobileRerollDice(dice)).toEqual([4, 5, 2])
        })

        it("never picks Hunger dice, whatever they show", () => {
            expect(pickMobileRerollDice([die(1, 1, true), die(2, 2, true), die(3, 5)])).toEqual([3])
        })

        it("breaks ties by roll order and picks nothing when no die failed", () => {
            expect(pickMobileRerollDice([die(1, 3), die(2, 3), die(3, 3), die(4, 3)])).toEqual([1, 2, 3])
            expect(pickMobileRerollDice([die(1, 6), die(2, 10)])).toEqual([])
            expect(pickMobileRerollDice([])).toEqual([])
        })
    })

    it("mobile needs at least one rerollable die", () => {
        expect(
            canWillpowerReroll({ available: 2, isMobile: true, selectedCount: 0, rerollableCount: 0 })
        ).toBe(false)
    })
})

describe("Rouse check", () => {
    it("passes on 6+ and leaves Hunger unchanged", () => {
        for (const roll of [6, 7, 10]) {
            expect(resolveRouseCheck(2, roll)).toEqual({ success: true, newHunger: 2 })
        }
    })

    it("fails on 1-5 and adds 1 Hunger", () => {
        for (const roll of [1, 5]) {
            expect(resolveRouseCheck(2, roll)).toEqual({ success: false, newHunger: 3 })
        }
    })

    it("caps Hunger at 5", () => {
        expect(resolveRouseCheck(4, 1)).toEqual({ success: false, newHunger: 5 })
        expect(resolveRouseCheck(5, 1)).toEqual({ success: false, newHunger: 5 })
    })

    it("is disabled at Hunger 5 so the button cannot roll there", () => {
        expect(isRouseCheckDisabled(4)).toBe(false)
        expect(isRouseCheckDisabled(5)).toBe(true)
    })

    it("works end to end with an injected random source", () => {
        expect(resolveRouseCheck(1, rollD10(() => 0.4))).toEqual({ success: false, newHunger: 2 })
        expect(resolveRouseCheck(1, rollD10(() => 0.5))).toEqual({ success: true, newHunger: 1 })
    })
})

describe("Remorse test", () => {
    it("rolls one die per unmarked Humanity box (10 - humanity - stains)", () => {
        expect(remorseDiceCount(7, 1)).toBe(2)
        expect(remorseDiceCount(6, 1)).toBe(3)
        expect(remorseDiceCount(8, 0)).toBe(2)
    })

    it("rolls a minimum of 1 die", () => {
        expect(remorseDiceCount(9, 1)).toBe(1)
        expect(remorseDiceCount(7, 3)).toBe(1)
        expect(remorseDiceCount(5, 9)).toBe(1)
    })

    it("passes on any single success", () => {
        expect(resolveRemorseTest(7, [1, 2, 6])).toEqual({
            successes: 1,
            passed: true,
            newHumanity: 7,
            newStains: 0
        })
        expect(resolveRemorseTest(7, [10]).passed).toBe(true)
    })

    it("fails with no successes: Humanity drops by 1 (floor 0) and stains clear", () => {
        expect(resolveRemorseTest(7, [1, 5])).toEqual({
            successes: 0,
            passed: false,
            newHumanity: 6,
            newStains: 0
        })
        expect(resolveRemorseTest(0, [1]).newHumanity).toBe(0)
    })

    it("CURRENT BEHAVIOUR: a 10 counts as a plain success (no critical pairing)", () => {
        expect(resolveRemorseTest(7, [10, 10]).successes).toBe(2)
    })

    it("is disabled when there are no stains", () => {
        expect(isRemorseTestDisabled(7, 0)).toBe(true)
        expect(isRemorseTestDisabled(7, 1)).toBe(false)
    })
})

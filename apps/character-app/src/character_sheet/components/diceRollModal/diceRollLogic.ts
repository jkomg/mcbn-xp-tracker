/**
 * Pure dice-rolling logic extracted from DiceRollModal, RouseCheckButton and
 * RemorseTestButton so it can be tested with an injected random source.
 * Scoring follows the owner's rulings on #528 (Q15 messy critical, Q16 bestial
 * failure and optional difficulty); the rest is as the inline code had it.
 */

export type ResultType =
    | "success"
    | "critical"
    | "blood-success"
    | "blood-critical"
    | "bestial-failure"

export type DieResultEntry = { type: ResultType; value: number }

export type ScorableDie = { value: number; isBloodDie: boolean }

export const SUCCESS_THRESHOLD = 6
export const MAX_HUNGER = 5
export const MAX_WILLPOWER_REROLL_DICE = 3

/** Map a uniform value in [0, 1) to a d10 face, 1-10. */
export const dieFromUnit = (unit: number): number => Math.floor(unit * 10) + 1

/** Roll one d10 using a [0, 1) random source (default Math.random). */
export const rollD10 = (random: () => number = Math.random): number => dieFromUnit(random())

/** Hunger dice replace regular dice, up to the pool size. */
export const hungerDiceCount = (hunger: number, poolSize: number): number =>
    Math.min(hunger, poolSize)

/**
 * An optional difficulty (owner, #528 Q16). Blank, zero, negative or
 * non-numeric means "no difficulty"; fractions round down.
 */
export const normalizeDifficulty = (value: unknown): number | null => {
    if (typeof value === "string" && value.trim() === "") return null
    if (value === null || value === undefined) return null
    const n = typeof value === "number" ? value : Number(value)
    if (!Number.isFinite(n)) return null
    const whole = Math.floor(n)
    return whole >= 1 ? whole : null
}

export type ScoredRoll = {
    totalSuccesses: number
    results: DieResultEntry[]
    /** The difficulty used, or null when none was set. */
    difficulty: number | null
    /** successes - difficulty; null when no difficulty was set. */
    margin: number | null
    /** Fewer successes than the difficulty; with no difficulty, zero successes. */
    failed: boolean
    /** A critical pair (two 10s) in which at least one 10 is a Hunger die. */
    messyCritical: boolean
    /** A failed roll on which a Hunger die shows 1. */
    bestialFailure: boolean
}

/**
 * Score a rolled pool. 6-9 are successes; every 10 is a critical entry, and
 * each pair of 10s is worth 4 successes (a leftover 10 is worth 1).
 *
 * The roll fails when it has fewer successes than `difficulty`; with no
 * difficulty it fails only on zero successes. A Hunger 1 is a bestial failure
 * only on a failed roll, and a pair of 10s with a Hunger 10 is a messy
 * critical.
 */
export const scoreDice = (
    dice: ScorableDie[],
    difficulty?: number | null
): ScoredRoll => {
    const results: DieResultEntry[] = []
    const allTens: ScorableDie[] = []
    let totalSuccesses = 0
    let hungerOne = false

    dice.forEach((die) => {
        if (die.isBloodDie && die.value === 1) {
            hungerOne = true
        } else if (die.value >= SUCCESS_THRESHOLD) {
            if (die.value === 10) {
                allTens.push(die)
            } else {
                results.push({
                    type: die.isBloodDie ? "blood-success" : "success",
                    value: die.value
                })
                totalSuccesses += 1
            }
        }
    })

    // Hunger 10s pair first, so a Hunger 10 is always inside a pair whenever a
    // pair exists, whatever order the dice were rolled in.
    allTens.sort((x, y) => Number(y.isBloodDie) - Number(x.isBloodDie))

    const totalCritPairs = Math.floor(allTens.length / 2)
    const remainingTens = allTens.length % 2
    const messyCritical = totalCritPairs > 0 && allTens.some((d) => d.isBloodDie)

    for (let i = 0; i < totalCritPairs; i++) {
        const die1 = allTens[i * 2]
        const die2 = allTens[i * 2 + 1]
        results.push({ type: die1.isBloodDie ? "blood-critical" : "critical", value: 10 })
        results.push({ type: die2.isBloodDie ? "blood-critical" : "critical", value: 10 })
        totalSuccesses += 4
    }

    for (let i = 0; i < remainingTens; i++) {
        const die = allTens[totalCritPairs * 2 + i]
        results.push({ type: die.isBloodDie ? "blood-critical" : "critical", value: 10 })
        totalSuccesses += 1
    }

    const target = normalizeDifficulty(difficulty)
    const failed = totalSuccesses < (target ?? 1)
    const bestialFailure = failed && hungerOne
    if (bestialFailure) {
        dice.forEach((die) => {
            if (die.isBloodDie && die.value === 1) {
                results.push({ type: "bestial-failure", value: 1 })
            }
        })
    }

    return {
        totalSuccesses,
        results,
        difficulty: target,
        margin: target === null ? null : totalSuccesses - target,
        failed,
        messyCritical,
        bestialFailure
    }
}

/**
 * What to say under the successes. Bestial failure outranks messy critical,
 * which outranks a plain failure; a plain success is only named when a
 * difficulty was set.
 */
export const describeRollOutcome = (
    scored: Pick<
        ScoredRoll,
        "difficulty" | "margin" | "failed" | "messyCritical" | "bestialFailure"
    >
): { label: string | null; detail: string | null } => {
    let label: string | null = null
    if (scored.bestialFailure) label = "Bestial Failure"
    else if (scored.messyCritical) label = "Messy Critical"
    else if (scored.failed) label = "Failed"
    else if (scored.difficulty !== null) label = "Success"

    let detail: string | null = null
    if (scored.difficulty !== null && scored.margin !== null) {
        detail =
            scored.margin >= 0
                ? `Difficulty ${scored.difficulty}: margin of ${scored.margin}`
                : `Difficulty ${scored.difficulty}: missing ${Math.abs(scored.margin)}`
    }
    return { label, detail }
}

type WillpowerTrack = {
    willpower: number
    ephemeral?: {
        superficialWillpowerDamage?: number
        aggravatedWillpowerDamage?: number
    }
}

export const availableWillpower = (character: WillpowerTrack): number =>
    character.willpower -
    ((character.ephemeral?.superficialWillpowerDamage ?? 0) +
        (character.ephemeral?.aggravatedWillpowerDamage ?? 0))

/**
 * Whether the Willpower reroll button is enabled. Desktop: 1-3 selected dice.
 * Mobile: any non-Hunger failed die (`pickMobileRerollDice` applies the cap).
 */
export const canWillpowerReroll = (args: {
    available: number
    isMobile: boolean
    selectedCount: number
    rerollableCount: number
}): boolean => {
    if (args.isMobile) return args.available > 0 && args.rerollableCount > 0
    return (
        args.available > 0 &&
        args.selectedCount > 0 &&
        args.selectedCount <= MAX_WILLPOWER_REROLL_DICE
    )
}

/**
 * Mobile has no die selection, so the reroll picks for the player: the
 * lowest-valued non-Hunger dice under 6, at most 3 (owner, #528 Q17), ties
 * in roll order. Returns the dice ids.
 */
export const pickMobileRerollDice = (
    dice: { id: number; value: number; isBloodDie: boolean }[]
): number[] =>
    dice
        .map((die, order) => ({ die, order }))
        .filter(({ die }) => !die.isBloodDie && die.value < SUCCESS_THRESHOLD)
        .sort((x, y) => x.die.value - y.die.value || x.order - y.order)
        .slice(0, MAX_WILLPOWER_REROLL_DICE)
        .map(({ die }) => die.id)

/** Toggle a die in the desktop reroll selection (cap of 3). */
export const toggleSelectedDie = (prev: Set<number>, dieId: number): Set<number> => {
    const next = new Set(prev)
    if (next.has(dieId)) {
        next.delete(dieId)
    } else if (next.size < MAX_WILLPOWER_REROLL_DICE) {
        next.add(dieId)
    }
    return next
}

/** A Willpower reroll costs 1 superficial Willpower damage. */
export const withRerollWillpowerCost = <
    T extends { ephemeral?: { superficialWillpowerDamage?: number } }
>(
    character: T
): T => ({
    ...character,
    ephemeral: {
        ...character.ephemeral,
        superficialWillpowerDamage: (character.ephemeral?.superficialWillpowerDamage ?? 0) + 1
    }
})

/** Rouse check: 6+ passes; a failure adds 1 Hunger, capped at 5. */
export const resolveRouseCheck = (
    hunger: number,
    roll: number
): { success: boolean; newHunger: number } => {
    const success = roll >= SUCCESS_THRESHOLD
    return { success, newHunger: success ? hunger : Math.min(hunger + 1, MAX_HUNGER) }
}

export const isRouseCheckDisabled = (hunger: number): boolean => hunger >= MAX_HUNGER

/** Remorse dice = unmarked Humanity boxes (10 - humanity - stains), minimum 1. */
export const remorseDiceCount = (humanity: number, stains: number): number =>
    Math.max(1, 10 - humanity - stains)

export const isRemorseTestDisabled = (humanity: number, stains: number): boolean =>
    remorseDiceCount(humanity, stains) === 0 || stains === 0

/** Remorse passes on any success; failure costs 1 Humanity (floor 0). Stains clear either way. */
export const resolveRemorseTest = (
    humanity: number,
    rolls: number[]
): { successes: number; passed: boolean; newHumanity: number; newStains: number } => {
    const successes = rolls.filter((r) => r >= SUCCESS_THRESHOLD).length
    const passed = successes > 0
    return {
        successes,
        passed,
        newHumanity: passed ? humanity : Math.max(0, humanity - 1),
        newStains: 0
    }
}

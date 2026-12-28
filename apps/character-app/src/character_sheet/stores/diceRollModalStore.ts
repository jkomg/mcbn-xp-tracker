import { create } from "zustand"
import type { DieResult } from "../components/diceRollModal/parts/DiceContainer"

type SetDiceFunction = {
    (dice: DieResult[]): void
    (updater: (prev: DieResult[]) => DieResult[]): void
}

type DiceRollModalStore = {
    dice: DieResult[]
    diceCount: number
    /** Optional difficulty; null means none (a roll then fails only on zero successes). */
    difficulty: number | null
    activeTab: string | null
    setDice: SetDiceFunction
    setDiceCount: (count: number) => void
    setDifficulty: (difficulty: number | null) => void
    setActiveTab: (tab: string | null) => void
    reset: () => void
}

const initialState = {
    dice: [] as DieResult[],
    diceCount: 1,
    difficulty: null as number | null,
    activeTab: "custom" as string | null
}

export const useDiceRollModalStore = create<DiceRollModalStore>((set) => ({
    ...initialState,
    setDice: ((diceOrUpdater: DieResult[] | ((prev: DieResult[]) => DieResult[])) => {
        set((state) => ({
            dice: typeof diceOrUpdater === "function" ? diceOrUpdater(state.dice) : diceOrUpdater
        }))
    }) as SetDiceFunction,
    setDiceCount: (count) => set({ diceCount: count }),
    setDifficulty: (difficulty) => set({ difficulty }),
    setActiveTab: (tab) => set({ activeTab: tab }),
    reset: () => set(initialState)
}))

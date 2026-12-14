import { Character, containsBloodSorcery, containsOblivion, InMemoriamEraType } from "~/data/Character"
import { getRequiredStories } from "~/data/backgroundStories"

const XP_ONLY_AGE_CATEGORIES = new Set(["neonate", "ancilla"])

// Mortals have no clan, do not hunt for blood and have no Disciplines.
const KINDRED_STEPS = new Set<GeneratorStepId>([
    "clan", "predator-type", "disciplines", "rituals", "ceremonies",
])
// Ghouls get one level 1 power from their domitor's clan and nothing else.
const VAMPIRE_STEPS = new Set<GeneratorStepId>(["predator-type", "rituals", "ceremonies"])

const ERA_XP_BY_TYPE: Record<InMemoriamEraType, { base: number; gambit: number }> = {
    adversity: { base: 12, gambit: 10 },
    calm:      { base: 6,  gambit: 3  },
    intrigue:  { base: 0,  gambit: 0  },
    excess:    { base: 0,  gambit: 10 },
    violence:  { base: 15, gambit: 0  },
    sorcery:   { base: 15, gambit: 3  },
    torpor:    { base: 0,  gambit: 0  },
}

const computeErasXpTotal = (character: Character): number => {
    const eras = character.in_memoriam?.eras ?? []
    return eras.reduce((sum, era) => {
        const def = ERA_XP_BY_TYPE[era.type]
        return sum + def.base + (era.gambit_taken ? def.gambit : 0)
    }, 0)
}

type GeneratorProgressKey =
    | "clan"
    | "attributes"
    | "skills"
    | "predatorType"
    | "name"
    | "disciplines"
    | "ceremonies"
    | "touchstones"
    | "merits"

export type GeneratorStepId =
    | "age-category"
    | "ancilla-mode"
    | "generation"
    | "clan"
    | "attributes"
    | "skills"
    | "predator-type"
    | "basics"
    | "disciplines"
    | "rituals"
    | "ceremonies"
    | "touchstones"
    | "merits"
    | "loresheet"
    | "in-memoriam"
    | "era-xp"
    | "background-stories"
    | "final"

export type GeneratorStep = {
    id: GeneratorStepId
    label: string
    progressKey?: GeneratorProgressKey
}

const allGeneratorSteps: GeneratorStep[] = [
    { id: "age-category", label: "Age Category" },
    { id: "ancilla-mode", label: "Creation Path" },
    { id: "generation", label: "Generation" },
    { id: "clan", label: "Clan", progressKey: "clan" },
    { id: "attributes", label: "Attributes", progressKey: "attributes" },
    { id: "skills", label: "Skills", progressKey: "skills" },
    { id: "predator-type", label: "Predator Type", progressKey: "predatorType" },
    { id: "basics", label: "Basics", progressKey: "name" },
    { id: "disciplines", label: "Disciplines", progressKey: "disciplines" },
    { id: "rituals", label: "Rituals" },
    { id: "ceremonies", label: "Ceremonies" },
    { id: "touchstones", label: "Touchstones", progressKey: "touchstones" },
    { id: "in-memoriam", label: "Oceans of Time" },
    { id: "era-xp", label: "Era XP" },
    { id: "merits", label: "Freebies", progressKey: "merits" },
    { id: "loresheet", label: "Starting XP" },
    { id: "background-stories", label: "Background Stories" },
    { id: "final", label: "Review & Submit" },
]

export const defaultGeneratorStepId: GeneratorStepId = "age-category"

const isImAncilla = (character: Character) =>
    character.age_category === "ancilla" &&
    !!character.in_memoriam &&
    !character.in_memoriam.use_standard

const isStepAvailable = (character: Character, stepId: GeneratorStepId) => {
    if (character.age_category === "mortal" && KINDRED_STEPS.has(stepId)) {
        return false
    }
    if (character.age_category === "ghoul" && VAMPIRE_STEPS.has(stepId)) {
        return false
    }
    if (stepId === "ancilla-mode") {
        return character.age_category === "ancilla"
    }
    if (stepId === "generation") {
        return isImAncilla(character)
    }
    if (stepId === "rituals") {
        return containsBloodSorcery(character.disciplines)
    }
    if (stepId === "ceremonies") {
        return containsOblivion(character.disciplines)
    }
    if (stepId === "loresheet") {
        return XP_ONLY_AGE_CATEGORIES.has(character.age_category ?? "")
    }
    if (stepId === "in-memoriam") {
        return isImAncilla(character)
    }
    if (stepId === "background-stories") {
        return getRequiredStories(character).length > 0
    }
    if (stepId === "era-xp") {
        return isImAncilla(character) && computeErasXpTotal(character) > 0
    }
    return true
}

export const getVisibleGeneratorSteps = (character: Character): GeneratorStep[] =>
    allGeneratorSteps
        .filter((step) => isStepAvailable(character, step.id))
        .map((step) =>
            step.id === "clan" && character.age_category === "ghoul"
                ? { ...step, label: "Domitor's Clan" }
                : step
        )

export const isGeneratorStepId = (value: string): value is GeneratorStepId => {
    return allGeneratorSteps.some((step) => step.id === value)
}

export const normalizeGeneratorStepId = (
    stepId: string | null | undefined,
    character: Character
): GeneratorStepId => {
    if (!stepId || !isGeneratorStepId(stepId)) {
        return defaultGeneratorStepId
    }

    const visibleSteps = getVisibleGeneratorSteps(character)
    const visibleStep = visibleSteps.find((step) => step.id === stepId)
    if (visibleStep) {
        return visibleStep.id
    }

    const desiredIndex = allGeneratorSteps.findIndex((step) => step.id === stepId)
    const nextVisibleStep = allGeneratorSteps
        .slice(desiredIndex + 1)
        .find((step) =>
            visibleSteps.some((visibleStepCandidate) => visibleStepCandidate.id === step.id)
        )

    if (nextVisibleStep) {
        return nextVisibleStep.id
    }

    const previousVisibleStep = [...allGeneratorSteps]
        .reverse()
        .find((step) =>
            visibleSteps.some((visibleStepCandidate) => visibleStepCandidate.id === step.id)
        )

    return previousVisibleStep?.id ?? defaultGeneratorStepId
}

export const getGeneratorStepIndex = (character: Character, stepId: GeneratorStepId) => {
    return getVisibleGeneratorSteps(character).findIndex((step) => step.id === stepId)
}

export const getNextGeneratorStepId = (character: Character, stepId: GeneratorStepId) => {
    const visibleSteps = getVisibleGeneratorSteps(character)
    const currentIndex = visibleSteps.findIndex((step) => step.id === stepId)

    if (currentIndex === -1) {
        // Being asked to advance from a step this character cannot see means
        // the caller and the character disagree. Staying put is the safe
        // fallback, but doing it silently is how a dead Continue button went
        // unnoticed: the step was resolved against a MouseEvent, so every
        // conditional step vanished from the visible list. Say so.
        console.warn(
            `[generator] cannot advance from "${stepId}": it is not a visible step for this character`,
            { visibleSteps: visibleSteps.map((s) => s.id) }
        )
        return stepId
    }

    if (currentIndex === visibleSteps.length - 1) {
        return stepId
    }

    return visibleSteps[currentIndex + 1].id
}

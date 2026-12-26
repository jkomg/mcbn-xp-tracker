import { PredatorTypes } from "~/data/PredatorType"
import { Attributes, AttributesKey } from "../data/Attributes"
import { Character, getEmptyCharacter } from "../data/Character"
import { Skills, SkillsKey } from "../data/Skills"
import { DisciplineName } from "~/data/NameSchemas"
import {
    attributeNameTo_WoD5EVtt_Key,
    skillNameTo_WoD5EVtt_Key,
    disciplineNameTo_WoD5EVtt_Key
} from "./foundryWoDJsonCreator"
import { calculateBloodPotency } from "~/data/BloodPotency"
import { countsTowardRating } from "~/data/Disciplines"

// The maximum is exclusive and the minimum is inclusive
export const rndInt = (min: number, max: number) => {
    min = Math.ceil(min)
    max = Math.floor(max)
    return Math.floor(Math.random() * (max - min) + min)
}

export const upcase = (str: string) => (str[0] ? str[0].toUpperCase() + str.slice(1) : str)
export const lowcase = (str: string) => (str[0] ? str[0].toLowerCase() + str.slice(1) : str)

export const intersection = <T>(arr1: T[], arr2: T[]) =>
    arr1.filter((value) => arr2.includes(value))

export const isEmptyList = (maybeList: unknown) => {
    if (Array.isArray(maybeList)) {
        return maybeList.length === 0
    }
    return false
}

export const updateHealthAndWillpowerAndBloodPotencyAndHumanity = (character: Character) => {
    // Health
    let health = 3 + character.attributes["stamina"]
    if (character.disciplines.find((power) => power.name === "Resilience")) {
        const fortitudeLevel = character.disciplines.filter(
            (power) => power.discipline === "fortitude" && countsTowardRating(power)
        ).length
        health += fortitudeLevel
    }

    // Willpower
    const willpower = character.attributes["composure"] + character.attributes["resolve"]

    // Blood Potency
    const bloodPotency = calculateBloodPotency(character)

    const humanity = 7 + PredatorTypes[character.predatorType.name].humanityChange

    character.maxHealth = health
    character.willpower = willpower
    character.bloodPotency = bloodPotency
    character.humanity = humanity
}

export const downloadJson = async (character: Character) => {
    const json = JSON.stringify(character, null, 2)
    const blob = new Blob([json], { type: "application/json" })
    const link = document.createElement("a")

    link.href = window.URL.createObjectURL(blob)
    link.download = `mcbn_${character.name}.json`
    link.click()
    // Clean up the object URL to prevent memory leaks
    setTimeout(() => {
        window.URL.revokeObjectURL(link.href)
    }, 100)
}

export const getUploadFile = async (file: File): Promise<string> => {
    return new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result as string)
        reader.onerror = (error) => reject(error)
        reader.readAsDataURL(file)
    })
}

export const emptyCharacter = getEmptyCharacter()
const isNonDefaultAttributes = (attributes: Attributes) => {
    return !Object.values(attributes).reduce((acc, attrLvl) => acc && attrLvl === 1, true)
}
const isNonDefaultSkills = (skills: Skills) => {
    return !Object.values(skills).reduce((acc, skillLvl) => acc && skillLvl === 0, true)
}
const isNonDefaultPredatorType = (predatorType: { name: string; pickedDiscipline: string }) => {
    return predatorType.name !== "" || predatorType.pickedDiscipline !== ""
}
export const notDefault = (character: Character, attribute: keyof Character) => {
    if (isEmptyList(character[attribute])) return false
    if (attribute === "attributes") return isNonDefaultAttributes(character[attribute])
    if (attribute === "skills") return isNonDefaultSkills(character[attribute])
    if (attribute === "predatorType") return isNonDefaultPredatorType(character[attribute])
    return character[attribute] !== emptyCharacter[attribute]
}
export const isDefault = (character: Character, attribute: keyof Character) =>
    !notDefault(character, attribute)
/**
 * The character's side of a dice pool. An opposed pool ("Intelligence +
 * Auspex vs. Composure + Resolve") names the defender's traits after "vs".
 */
export const actingDicePool = (dicePool: string): string => dicePool.split(/\s+vs\.?\s+/i)[0]

/**
 * The custom power and ritual editors' check: a warning naming each part of
 * the character's side of the pool that isn't an attribute, skill or
 * discipline (built-in or one of `customDisciplineNames`), or null. The
 * opponent's side of an opposed pool isn't checked: it isn't this character's.
 */
export const dicePoolWarning = (dicePoolString: string, customDisciplineNames: string[] = []): string | null => {
    if (!dicePoolString || dicePoolString.trim() === "" || dicePoolString === "-") return null
    const custom = customDisciplineNames.map((name) => name.toLowerCase())
    const isKnown = (alt: string) =>
        !!attributeNameTo_WoD5EVtt_Key[alt as AttributesKey] ||
        !!skillNameTo_WoD5EVtt_Key[alt as SkillsKey] ||
        !!disciplineNameTo_WoD5EVtt_Key[alt as DisciplineName] ||
        custom.includes(alt)
    const invalidKeys = actingDicePool(dicePoolString)
        .split("+")
        .map((comp) => comp.trim())
        .filter((comp) => comp !== "")
        .filter((component) => {
            const alternatives = component
                .split("/")
                .map((alt) => alt.trim().toLowerCase())
                .filter((alt) => alt !== "")
            return !alternatives.some(isKnown)
        })
    return invalidKeys.length > 0
        ? `Unable to parse: ${invalidKeys.join(", ")}. Make sure these are valid attributes, skills, or disciplines.`
        : null
}

export const getValueForKey = (key: string, character: Character): number => {
    if (attributeNameTo_WoD5EVtt_Key[key as AttributesKey]) {
        return character.attributes[key as AttributesKey] || 0
    }

    if (skillNameTo_WoD5EVtt_Key[key as SkillsKey]) {
        return character.skills[key as SkillsKey] || 0
    }

    if (disciplineNameTo_WoD5EVtt_Key[key as DisciplineName]) {
        const disciplinePowers = character.disciplines.filter(
            (p) => p.discipline === key && countsTowardRating(p)
        )
        return disciplinePowers.length
    }

    return 0
}

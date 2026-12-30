import { useLocalStorage } from "@mantine/hooks"
import { z } from "zod"
import { Character, characterSchema, getEmptyCharacter, schemaVersion } from "~/data/Character"
import { applyCharacterCompatibilityPatches } from "~/data/Character"
import { recordBrokenCharacter } from "./useBrokenCharacter"

export const useCharacterLocalStorage = () => {
    const [character, setCharacterInternal] = useLocalStorage<Character>({
        key: "character",
        defaultValue: getEmptyCharacter(),
        getInitialValueInEffect: false,
        deserialize: (value) => {
            if (!value) {
                return getEmptyCharacter()
            }

            const originalValue = typeof value === "string" ? value : JSON.stringify(value)

            try {
                const parsed = typeof value === "string" ? JSON.parse(value) : value
                // Patch before validating, not only when validation fails: an old draft
                // can validate as it stands and would then be stamped current unfixed.
                try {
                    applyCharacterCompatibilityPatches(parsed)
                    return characterSchema.parse(parsed)
                } catch (patchError) {
                    const errorMessage =
                        patchError instanceof Error ? patchError.message : String(patchError)
                    const zodError =
                        patchError instanceof z.ZodError
                            ? JSON.stringify(patchError.issues, null, 2)
                            : errorMessage
                    recordBrokenCharacter(originalValue, zodError)
                    return getEmptyCharacter()
                }
            } catch (parseError) {
                const errorMessage =
                    parseError instanceof Error ? parseError.message : String(parseError)
                recordBrokenCharacter(originalValue, errorMessage)
                return getEmptyCharacter()
            }
        },
        serialize: (value) => {
            return JSON.stringify(value)
        }
    })

    const setCharacter = (character: Character) => {
        const characterWithVersion = { ...character, version: schemaVersion }
        setCharacterInternal(characterWithVersion)
    }

    return [character, setCharacter] as const
}

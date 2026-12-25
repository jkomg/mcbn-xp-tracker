import { Autocomplete, Radio, Stack, Text, TextInput } from "@mantine/core"
import { useEffect, useState } from "react"
import { Character } from "~/data/Character"
import {
    COTERIE_NAME_MAX,
    COTERIE_NOTE_MAX,
    CoterieMode,
    coterieMode,
    withCoteriePlan,
} from "~/data/CoterieChoice"
import { cc } from "~/utils/api"

type CoterieChoiceProps = {
    character: Character
    setCharacter: (character: Character) => void
}

/**
 * The optional coterie pick on Review & Submit (#429). It is a note for staff and
 * never blocks the submit: nothing is joined, moved or donated by choosing here.
 * The list holds only coteries any player could already know about; a player who
 * does not see theirs can type it.
 */
const CoterieChoice = ({ character, setCharacter }: CoterieChoiceProps) => {
    const [known, setKnown] = useState<string[]>([])
    useEffect(() => {
        let live = true
        // Inside a then, so a missing or throwing client is a rejection, not a crash.
        Promise.resolve()
            .then(() => cc.getCoteries())
            .then((response) => {
                const names = Array.isArray(response?.coteries) ? response.coteries : []
                if (live) setKnown(names.filter((n): n is string => typeof n === "string"))
            })
            .catch(() => {})
        return () => {
            live = false
        }
    }, [])

    const mode = coterieMode(character)
    const name = character.coterie_plan?.name ?? ""
    const note = character.coterie_plan?.note ?? ""
    const update = (nextMode: CoterieMode, nextName: string, nextNote: string) =>
        setCharacter(withCoteriePlan(character, nextMode, nextName, nextNote))

    return (
        <Stack gap="xs" data-testid="coterie-choice">
            <Text fw={600} size="sm">
                Coterie <Text span size="xs" c="dimmed">(optional)</Text>
            </Text>
            <Text size="sm" c="dimmed">
                Tell the Storytellers if you plan to join a coterie or start one. This is only a
                note: staff will link any membership themselves, and nothing is added for you.
            </Text>
            <Radio.Group
                value={mode}
                onChange={(value) => update(value as CoterieMode, name, note)}
                name="coterie-mode"
            >
                <Stack gap={6}>
                    <Radio value="none" label="No coterie for now" data-testid="coterie-mode-none" />
                    <Radio value="join" label="I plan to join a coterie" data-testid="coterie-mode-join" />
                    <Radio value="form" label="I plan to form a new coterie" data-testid="coterie-mode-form" />
                </Stack>
            </Radio.Group>
            {mode === "join" && (
                <Autocomplete
                    label="Coterie name"
                    description={
                        known.length > 0
                            ? "Pick one from the list, or type its name if you do not see it."
                            : "Type the coterie's name."
                    }
                    data={known}
                    value={name}
                    onChange={(value) => update("join", value, note)}
                    maxLength={COTERIE_NAME_MAX}
                    data-testid="coterie-name-input"
                />
            )}
            {mode === "form" && (
                <TextInput
                    label="Proposed name"
                    description="What you would like to call it. It can change."
                    value={name}
                    onChange={(e) => update("form", e.currentTarget.value, note)}
                    maxLength={COTERIE_NAME_MAX}
                    data-testid="coterie-name-input"
                />
            )}
            {mode !== "none" && (
                <TextInput
                    label="Note (optional)"
                    value={note}
                    onChange={(e) => update(mode, name, e.currentTarget.value)}
                    maxLength={COTERIE_NOTE_MAX}
                    data-testid="coterie-note-input"
                />
            )}
        </Stack>
    )
}

export default CoterieChoice

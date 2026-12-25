import { Checkbox, Stack, Text } from "@mantine/core"
import type { Character } from "~/data/Character"
import {
    MYSTIC_NO_OBLIVION_REASON,
    MYSTIC_STAFF_CHECK_POWERS,
    MYSTIC_OF_THE_VOID,
    eligibleMysticPowers,
    mysticLevelProblem,
    mysticPickProblem,
    mysticPicks,
    mysticPowerCount,
    oblivionDots
} from "~/data/MysticOfTheVoid"

type Props = {
    /** The sheet the powers are judged against: clan, Disciplines known. */
    character: Pick<Character, "clan" | "disciplines">
    /** The merit's rating and what it holds now. */
    entry: { level: number; powers?: unknown }
    onChange: (powers: string[]) => void
}

const slug = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

/**
 * Picks the Oblivion powers Mystic of the Void counts as known (#481). Offers
 * only powers the character could choose; a saved pick that no longer qualifies
 * (the power was learned since, or the clan or Oblivion dots changed) stays
 * listed, ticked, with the reason, so it can be taken off and replaced.
 */
export default function MysticPowerPicker({ character, entry, onChange }: Props) {
    const need = mysticPowerCount(entry.level, character.clan)
    const picks = mysticPicks(entry)
    const eligible = eligibleMysticPowers(character)
    const eligibleNames = new Set(eligible.map((p) => p.name))
    const chosenValid = picks.filter((p): p is string => typeof p === "string" && eligibleNames.has(p))
    const levelProblem = mysticLevelProblem(character.clan, entry.level)

    // Ticking or unticking a power keeps only what can stand: an entry that cannot is
    // dropped by the next change, so a repeat or an odd value does not linger.
    const emit = (next: unknown[]) =>
        onChange([...new Set(next.filter((p): p is string => typeof p === "string" && eligibleNames.has(p)))])

    // Everything saved that cannot stand, so it can be removed.
    const stale = picks
        .map((pick, index) => ({ pick, index, problem: mysticPickProblem(character, pick, picks.slice(0, index)) }))
        .filter(({ problem }) => problem !== null)

    return (
        <Stack gap={4} mt={6} data-testid="mystic-picker">
            {levelProblem ? (
                <Text size="xs" c="red.4" data-testid="mystic-level-problem">
                    {levelProblem}.
                </Text>
            ) : null}
            {oblivionDots(character) === 0 ? (
                <Text size="xs" c="yellow.5" data-testid="mystic-no-oblivion">
                    {MYSTIC_NO_OBLIVION_REASON}
                </Text>
            ) : need > 0 ? (
                <Text size="xs" c="dimmed" data-testid="mystic-count">
                    {`${MYSTIC_OF_THE_VOID}: choose ${need} Oblivion power${need === 1 ? "" : "s"} you do not know (${chosenValid.length}/${need} chosen). They count as known for Ceremony prerequisites.`}
                </Text>
            ) : null}
            {need > 0 && oblivionDots(character) > 0
                ? eligible.map(({ name, level }) => {
                      const checked = picks.includes(name)
                      return (
                          <Checkbox
                              key={name}
                              size="xs"
                              data-testid={`mystic-power-${slug(name)}`}
                              label={`${name} (level ${level}${MYSTIC_STAFF_CHECK_POWERS[name] ? `, ${MYSTIC_STAFF_CHECK_POWERS[name]}: staff will check` : ""})`}
                              checked={checked}
                              disabled={!checked && chosenValid.length >= need}
                              onChange={(e) =>
                                  emit(e.currentTarget.checked ? [...picks, name] : picks.filter((p) => p !== name))
                              }
                          />
                      )
                  })
                : null}
            {stale.map(({ pick, index, problem }) => (
                <div key={`stale-${index}`} data-testid="mystic-power-stale">
                    <Checkbox
                        size="xs"
                        color="red"
                        label={`${typeof pick === "string" ? pick : "An invalid entry"}: ${problem}. Untick it and choose another.`}
                        checked
                        onChange={() =>
                            onChange(picks.filter((p, i): p is string => i !== index && typeof p === "string"))
                        }
                    />
                </div>
            ))}
        </Stack>
    )
}

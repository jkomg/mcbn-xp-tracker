import { Box, Select, Stack, Text } from "@mantine/core"
import { RAW_GOLD, rgba } from "~/theme/colors"
import { Character } from "../../data/Character"
import { ownableBackgrounds, withBackgroundOwner } from "../../data/backgroundOwners"
import { getGeneratorFieldStyles } from "./sharedGeneratorUi"

type BackgroundOwnersPanelProps = {
    character: Character
    setCharacter: (character: Character) => void
}

const OWN = "own"

/** Asks which backgrounds came with the character's Mawla, Retainer or Allies. */
const BackgroundOwnersPanel = ({ character, setCharacter }: BackgroundOwnersPanelProps) => {
    const rows = ownableBackgrounds(character)
    if (rows.length === 0) return null
    return (
        <Box
            data-testid="background-owners"
            maw={860}
            w="100%"
            px={16}
            py={16}
            style={{
                borderRadius: 18,
                border: "1px solid rgba(125, 91, 72, 0.38)",
                background: "linear-gradient(180deg, rgba(30, 21, 24, 0.78) 0%, rgba(18, 13, 16, 0.92) 100%)",
            }}
        >
            <Stack gap="sm">
                <Text
                    style={{
                        fontFamily: "Cinzel, Georgia, serif",
                        letterSpacing: "0.06em",
                        color: rgba(RAW_GOLD, 1),
                    }}
                >
                    Whose is it?
                </Text>
                <Text size="sm">
                    If one of these came with your Mawla, Retainer or Allies, pick who. Otherwise leave it as
                    yours.
                </Text>
                {rows.map((row) => (
                    <Select
                        key={row.name}
                        data-testid={`background-owner-${row.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}
                        label={`${row.name} ${"•".repeat(row.level)}`}
                        data={[
                            { value: OWN, label: "My character" },
                            ...row.options.map((name) => ({ value: name, label: name })),
                        ]}
                        value={row.owner ?? OWN}
                        onChange={(value) =>
                            setCharacter(
                                withBackgroundOwner(character, row.name, value === OWN || !value ? null : value)
                            )
                        }
                        allowDeselect={false}
                        comboboxProps={{ withinPortal: true }}
                        styles={getGeneratorFieldStyles("gold")}
                    />
                ))}
            </Stack>
        </Box>
    )
}

export default BackgroundOwnersPanel

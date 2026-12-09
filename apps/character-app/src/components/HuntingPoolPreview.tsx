import { Box, Button, NativeSelect, Popover, Stack, Text } from "@mantine/core"
import { useState } from "react"
import PredatorHuntingInfo from "~/components/PredatorHuntingInfo"
import { Character } from "~/data/Character"
import { clans } from "~/data/Clans"
import { PredatorTypeName, predatorTypeNameSchema } from "~/data/NameSchemas"
import { getVisibleGeneratorSteps } from "~/generator/steps"
import { RAW_GREY, rgba } from "~/theme/colors"

const textStyle = {
    fontFamily: "Inter, Segoe UI, sans-serif",
    fontSize: "0.76rem",
    lineHeight: 1.4,
    color: rgba(RAW_GREY, 0.7)
}

// Lets a player look up hunting pools while spending dots. It only reads the
// character: browsing here never picks a predator type.
const HuntingPoolPreview = ({ character }: { character: Character }) => {
    const [opened, setOpened] = useState(false)
    const [browsed, setBrowsed] = useState<PredatorTypeName>("")

    const hasPredatorStep = getVisibleGeneratorSteps(character).some(
        (step) => step.id === "predator-type"
    )
    if (!hasPredatorStep || character.clan === "Thin-blood") return null

    const excluded = clans[character.clan]?.excludedPredatorTypes ?? []
    const options = predatorTypeNameSchema.options
        .map((option) => option.value)
        .filter((name) => name !== "" && !excluded.includes(name))
        .sort()
    // Worked out on every render, so a change of clan or saved type cannot leave
    // an excluded type on show.
    const shown = [browsed, character.predatorType.name].find((name) => options.includes(name)) ?? ""

    return (
        // A floating panel, because these steps do not scroll: text that opened
        // inline would push the dots off a phone screen.
        <Box ta="center">
            <Popover
                opened={opened}
                onChange={setOpened}
                // The panel sits elsewhere in the page, so move keyboard focus with it.
                trapFocus
                returnFocus
                width={320}
                position="bottom"
                shadow="md"
                styles={{
                    dropdown: {
                        maxWidth: "calc(100vw - 24px)",
                        background: "rgba(18, 15, 14, 0.98)",
                        border: "1px solid rgba(125, 91, 72, 0.5)"
                    }
                }}
            >
                <Popover.Target>
                    <Button
                        data-testid="hunting-preview-toggle"
                        variant="subtle"
                        color="gray"
                        size="compact-sm"
                        onClick={() => setOpened((open) => !open)}
                    >
                        {opened ? "Hide hunting pools" : "Browse hunting pools"}
                    </Button>
                </Popover.Target>
                <Popover.Dropdown>
                    <Stack gap={8} ta="left" data-testid="hunting-preview">
                        <Text style={textStyle}>
                            For planning only. This does not choose or change your predator type.
                        </Text>
                        <NativeSelect
                            data-testid="hunting-preview-select"
                            aria-label="Hunting style to view"
                            value={shown}
                            onChange={(event) =>
                                setBrowsed(predatorTypeNameSchema.parse(event.currentTarget.value))
                            }
                            data={[
                                { value: "", label: "Choose a style to view", disabled: true },
                                ...options.map((name) => ({ value: name, label: name }))
                            ]}
                        />
                        {shown ? (
                            <PredatorHuntingInfo
                                predatorTypeName={shown}
                                testId="hunting-preview-hunting"
                            />
                        ) : (
                            <Text style={textStyle}>Choose a style to see its hunting pool.</Text>
                        )}
                    </Stack>
                </Popover.Dropdown>
            </Popover>
        </Box>
    )
}

export default HuntingPoolPreview

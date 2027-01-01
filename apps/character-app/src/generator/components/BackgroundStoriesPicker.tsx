import { Badge, Box, Button, Group, ScrollArea, Select, Stack, Text, Textarea } from "@mantine/core"
import { useEffect, useMemo, useState } from "react"
import ReactGA from "react-ga4"
import { RAW_GOLD, rgba } from "~/theme/colors"
import { BackgroundStory, Character } from "../../data/Character"
import { getRequiredStories, getSphere, influenceSpheres, storyGap } from "../../data/backgroundStories"
import { globals } from "../../globals"
import { trackEvent } from "../../utils/analytics"
import { generatorConfirmButtonStyles } from "./sharedGeneratorConfirmButtonStyles"
import {
    generatorScrollableAreaStyle,
    generatorScrollableContentStyle,
    generatorScrollableShellStyle,
} from "./sharedGeneratorScrollableLayout"
import BackgroundOwnersPanel from "./BackgroundOwnersPanel"
import { nightfallScrollAreaStyles, nightfallScrollbarSize } from "./sharedScrollAreaStyles"
import { GeneratorStepHero, getGeneratorFieldStyles } from "./sharedGeneratorUi"

type BackgroundStoriesPickerProps = {
    character: Character
    setCharacter: (character: Character) => void
    nextStep: () => void
}

const sphereOptions = influenceSpheres.map((sphere) => ({ value: sphere.name, label: sphere.name }))

const BackgroundStoriesPicker = ({ character, setCharacter, nextStep }: BackgroundStoriesPickerProps) => {
    const phoneScreen = globals.isPhoneScreen
    const smallScreen = globals.isSmallScreen
    const fieldStyles = getGeneratorFieldStyles("gold")

    useEffect(() => {
        ReactGA.send({ hitType: "pageview", title: "Background Stories" })
    }, [])

    const required = useMemo(() => getRequiredStories(character), [character])
    const [stories, setStories] = useState<Record<string, BackgroundStory>>(
        () => character.background_stories ?? {}
    )

    const persist = (next: Record<string, BackgroundStory>) => {
        setCharacter({ ...character, background_stories: next })
    }

    const update = (key: string, change: Partial<BackgroundStory>, save = false) => {
        const next = {
            ...stories,
            [key]: {
                text: stories[key]?.text ?? "",
                sphere: stories[key]?.sphere ?? "",
                ...change,
            },
        }
        setStories(next)
        if (save) persist(next)
    }

    const missingCount = required.filter((r) => storyGap(r, stories[r.group.key])).length

    return (
        <div style={generatorScrollableShellStyle}>
            <Stack align="center" gap="md" style={{ ...generatorScrollableAreaStyle, width: "100%" }}>
                <ScrollArea
                    style={generatorScrollableAreaStyle}
                    w="100%"
                    px={smallScreen ? 12 : 20}
                    pt={4}
                    pb={8}
                    scrollbarSize={nightfallScrollbarSize}
                    type="always"
                    styles={nightfallScrollAreaStyles}
                >
                    <div style={generatorScrollableContentStyle}>
                        <Stack gap="md" align="center">
                            <GeneratorStepHero
                                leadText="Tell the story of your"
                                accentText="Backgrounds"
                                description="Each background and flaw below needs a short write-up before you can submit. Your Storyteller reviews these with your sheet."
                                secondaryDescription="A few sentences answering the questions is enough."
                                marginBottom={phoneScreen ? 18 : 26}
                            />
                            {required.length === 0 ? (
                                <Text c="dimmed" ta="center">
                                    None of your backgrounds or flaws need a write-up.
                                </Text>
                            ) : null}
                            <BackgroundOwnersPanel
                                character={{ ...character, background_stories: stories }}
                                onAnswer={(answers) => {
                                    // An Influence's name is its write-up's sphere.
                                    if (answers.background_stories) setStories(answers.background_stories)
                                    setCharacter({ ...character, background_stories: stories, ...answers })
                                }}
                            />
                            {required.map((r) => {
                                const key = r.group.key
                                const story = stories[key]
                                const gap = storyGap(r, story)
                                const sphere = getSphere(story?.sphere)
                                const abilities = sphere ? sphere.levels.slice(0, Math.min(r.level, sphere.levels.length)) : []
                                return (
                                    <Box
                                        key={key}
                                        data-testid={`background-story-${key}`}
                                        maw={smallScreen ? "100%" : 860}
                                        w="100%"
                                        px={phoneScreen ? 14 : 18}
                                        py={phoneScreen ? 14 : 18}
                                        style={{
                                            borderRadius: 18,
                                            border: `1px solid ${gap ? rgba(RAW_GOLD, 0.45) : "rgba(125, 91, 72, 0.38)"}`,
                                            background:
                                                "linear-gradient(180deg, rgba(30, 21, 24, 0.78) 0%, rgba(18, 13, 16, 0.92) 100%)",
                                        }}
                                    >
                                        <Stack gap="sm">
                                            <Group gap="xs" wrap="wrap">
                                                <Text
                                                    style={{
                                                        fontFamily: "Cinzel, Georgia, serif",
                                                        letterSpacing: "0.06em",
                                                        color: rgba(RAW_GOLD, 1),
                                                    }}
                                                >
                                                    {key}
                                                </Text>
                                                <Text size="sm" c="dimmed">
                                                    {r.picks.map((p) => `${p.name} ${"•".repeat(p.level)}`).join(", ")}
                                                </Text>
                                                {r.group.kind === "flaw" ? (
                                                    <Badge color="gray" variant="light" size="sm">
                                                        Flaw
                                                    </Badge>
                                                ) : null}
                                                {gap ? (
                                                    <Badge color="yellow" variant="light" size="sm">
                                                        Needs {gap}
                                                    </Badge>
                                                ) : null}
                                            </Group>
                                            <Box component="ul" m={0} pl={20}>
                                                {r.questions.map((q) => (
                                                    <Text component="li" size="sm" key={q}>
                                                        {q}
                                                    </Text>
                                                ))}
                                            </Box>
                                            {r.group.sphere ? (
                                                <>
                                                    <Select
                                                        data-testid={`background-story-${key}-sphere`}
                                                        label="Sphere"
                                                        placeholder="Pick a sphere"
                                                        data={sphereOptions}
                                                        value={story?.sphere || null}
                                                        onChange={(value) => update(key, { sphere: value ?? "" }, true)}
                                                        searchable
                                                        comboboxProps={{ withinPortal: true }}
                                                        styles={fieldStyles}
                                                    />
                                                    {sphere ? (
                                                        <Box>
                                                            <Text size="xs" c="dimmed">
                                                                What {sphere.name} can do at {r.level} dot
                                                                {r.level === 1 ? "" : "s"}:
                                                            </Text>
                                                            <Box component="ol" m={0} pl={20}>
                                                                {abilities.map((ability) => (
                                                                    <Text component="li" size="xs" key={ability}>
                                                                        {ability}
                                                                    </Text>
                                                                ))}
                                                            </Box>
                                                        </Box>
                                                    ) : null}
                                                </>
                                            ) : null}
                                            <Textarea
                                                data-testid={`background-story-${key}-text`}
                                                label="Your write-up"
                                                value={story?.text ?? ""}
                                                onChange={(event) => update(key, { text: event.currentTarget.value })}
                                                onBlur={() => persist(stories)}
                                                autosize
                                                minRows={3}
                                                styles={fieldStyles}
                                            />
                                        </Stack>
                                    </Box>
                                )
                            })}
                        </Stack>
                    </div>
                </ScrollArea>
                <Stack gap={4} align="center">
                    {missingCount > 0 ? (
                        <Text size="sm" c="yellow" data-testid="background-stories-remaining">
                            {missingCount} still to write. You can come back to them, but you can't submit
                            until they're done.
                        </Text>
                    ) : null}
                    <Button
                        data-testid="background-stories-confirm-button"
                        color="grape"
                        styles={generatorConfirmButtonStyles}
                        onClick={() => {
                            persist(stories)
                            trackEvent({
                                action: "background stories confirm clicked",
                                category: "background stories",
                                label: `${required.length - missingCount}/${required.length}`,
                            })
                            nextStep()
                        }}
                    >
                        Confirm
                    </Button>
                </Stack>
            </Stack>
        </div>
    )
}

export default BackgroundStoriesPicker

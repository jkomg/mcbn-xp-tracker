import { Box, Button, ScrollArea, Stack, Text } from "@mantine/core"
import { RAW_GRAPE, RAW_GREY, RAW_RED, rgba } from "~/theme/colors"
import { useDisclosure } from "@mantine/hooks"
import { useEffect, useState } from "react"
import ReactGA from "react-ga4"
import { trackEvent } from "../../utils/analytics"
import { Character } from "../../data/Character"
import { PredatorTypes } from "../../data/PredatorType"
import { globals } from "../../globals"
import PredatorTypeModal from "../../components/PredatorTypeModal"
import PredatorHuntingInfo from "~/components/PredatorHuntingInfo"
import { PredatorTypeName } from "~/data/NameSchemas"
import { clans } from "~/data/Clans"
import { generatorConfirmButtonStyles } from "./sharedGeneratorConfirmButtonStyles"
import {
    generatorScrollableAreaStyle,
    generatorScrollableContentStyle,
    generatorScrollableShellStyle
} from "./sharedGeneratorScrollableLayout"
import { nightfallScrollAreaStyles, nightfallScrollbarSize } from "./sharedScrollAreaStyles"
import { GeneratorStepHero } from "./sharedGeneratorUi"

type PredatorTypePickerProps = {
    character: Character
    setCharacter: (character: Character) => void
    nextStep: () => void
}

type CategoryMeta = {
    label: string
    accentColor: string
    bgColor: string
    bgActiveColor: string
    pillColor: string
    borderColor: string
    borderActiveColor: string
    lineColor: string
    predatorTypes: PredatorTypeName[]
}

const CATEGORIES: CategoryMeta[] = [
    {
        label: "Violent",
        accentColor: rgba(RAW_RED, 0.95),
        bgColor: rgba(RAW_RED, 0.22),
        bgActiveColor: rgba(RAW_RED, 0.39),
        pillColor: rgba(RAW_RED, 0.39),
        borderColor: rgba(RAW_RED, 0.18),
        borderActiveColor: rgba(RAW_RED, 0.55),
        lineColor: rgba(RAW_RED, 0.38),
        predatorTypes: ["Alleycat", "Extortionist", "Roadside Killer", "Montero"]
    },
    {
        label: "Sociable",
        accentColor: rgba(RAW_GRAPE, 0.95),
        bgColor: rgba(RAW_GRAPE, 0.3),
        bgActiveColor: rgba(RAW_GRAPE, 0.48),
        pillColor: rgba(RAW_GRAPE, 0.38),
        borderColor: rgba(RAW_GRAPE, 0.18),
        borderActiveColor: rgba(RAW_GRAPE, 0.55),
        lineColor: rgba(RAW_GRAPE, 0.38),
        predatorTypes: ["Cleaver", "Consensualist", "Osiris", "Scene Queen", "Siren"]
    },
    {
        label: "Stealth",
        accentColor: "rgba(222, 226, 230, 0.92)",
        bgColor: "rgba(173, 181, 189, 0.32)",
        bgActiveColor: "rgba(173, 181, 189, 0.48)",
        pillColor: "rgba(173, 181, 189, 0.38)",
        borderColor: "rgba(173, 181, 189, 0.18)",
        borderActiveColor: "rgba(222, 226, 230, 0.55)",
        lineColor: "rgba(173, 181, 189, 0.34)",
        predatorTypes: ["Sandman", "Graverobber", "Grim Reaper", "Pursuer", "Trapdoor"]
    },
    {
        label: "Excluding Mortals",
        accentColor: rgba(RAW_GRAPE, 0.95),
        bgColor: rgba(RAW_GRAPE, 0.35),
        bgActiveColor: rgba(RAW_GRAPE, 0.48),
        pillColor: rgba(RAW_GRAPE, 0.4),
        borderColor: rgba(RAW_GRAPE, 0.18),
        borderActiveColor: rgba(RAW_GRAPE, 0.55),
        lineColor: rgba(RAW_GRAPE, 0.38),
        predatorTypes: ["Bagger", "Blood Leech", "Farmer"]
    }
]

const titleCase = (str: string) => str.replace(/\b\w/g, (c) => c.toUpperCase())

const PredatorTypePicker = ({ character, setCharacter, nextStep }: PredatorTypePickerProps) => {
    const phoneScreen = globals.isPhoneScreen

    useEffect(() => {
        ReactGA.send({ hitType: "pageview", title: "Predator-Type Picker" })
    }, [])

    const isThinBlood = character.clan === "Thin-blood"

    const [modalOpened, { open: openModal, close: closeModal }] = useDisclosure(false)
    const [pickedPredatorType, setPickedPredatorType] = useState<PredatorTypeName>("")
    const [specialty, setSpecialty] = useState("")
    const [discipline, setDiscipline] = useState("")

    const createRow = (predatorTypeName: PredatorTypeName, meta: CategoryMeta) => {
        const clanDisabled =
            clans[character.clan]?.excludedPredatorTypes?.includes(predatorTypeName) ?? false
        const isDisabled = clanDisabled || isThinBlood
        const isSelected = character.predatorType.name === predatorTypeName
        const predatorType = PredatorTypes[predatorTypeName]
        const slug = predatorTypeName.toLowerCase().replace(/\s+/g, "-")

        return (
            <div
                data-testid={`predator-type-${slug}-card`}
                key={predatorTypeName}
                onClick={() => {
                    if (isDisabled) return
                    const firstSpecialtyOption = predatorType.specialtyOptions[0]
                    const firstDisciplineOption = predatorType.disciplineOptions[0]
                    setPickedPredatorType(predatorTypeName)
                    setSpecialty(`${firstSpecialtyOption?.skill}_${firstSpecialtyOption?.name}`)
                    setDiscipline(firstDisciplineOption?.name)
                    openModal()
                }}
                onMouseEnter={(e) => {
                    if (!isDisabled && !isSelected)
                        e.currentTarget.style.background = "rgba(255,255,255,0.04)"
                }}
                onMouseLeave={(e) => {
                    e.currentTarget.style.background = isSelected ? meta.bgActiveColor : "transparent"
                }}
                style={{
                    padding: "9px 14px 9px 12px",
                    borderRadius: 7,
                    borderLeft: `3px solid ${isSelected ? meta.accentColor : "transparent"}`,
                    border: `1px solid ${isSelected ? meta.borderActiveColor : "rgba(125, 91, 72, 0.15)"}`,
                    background: isSelected ? meta.bgActiveColor : "transparent",
                    cursor: isDisabled ? "not-allowed" : "pointer",
                    opacity: isDisabled ? 0.38 : 1,
                    transition: "background 150ms ease, border-color 150ms ease",
                    marginBottom: 4,
                }}
            >
                <div style={{ display: "flex", alignItems: "center", gap: 14, rowGap: 6, flexWrap: phoneScreen ? "wrap" : undefined }}>
                    {/* Name */}
                    <div style={{ flex: "0 0 auto", minWidth: phoneScreen ? 100 : 130 }}>
                        <Text
                            style={{
                                fontFamily: "Cinzel, Georgia, serif",
                                fontSize: "0.88rem",
                                fontWeight: 700,
                                letterSpacing: "0.03em",
                                color: isSelected ? meta.accentColor : "rgba(244, 236, 232, 0.95)",
                            }}
                        >
                            {predatorTypeName}
                        </Text>
                        {clanDisabled && (
                            <Text
                                style={{
                                    fontSize: "0.72rem",
                                    color: "rgba(244, 236, 232, 0.35)",
                                    fontFamily: "Inter, sans-serif",
                                }}
                            >
                                excluded for {character.clan}
                            </Text>
                        )}
                    </div>

                    {/* Summary */}
                    <Text
                        style={{
                            flex: phoneScreen ? "1 1 100%" : 1,
                            order: phoneScreen ? 1 : undefined,
                            fontFamily: "Crimson Text, Georgia, serif",
                            fontSize: "0.88rem",
                            color: rgba(RAW_GREY, 0.75),
                            lineHeight: 1.35,
                        }}
                    >
                        {predatorType.summary}
                    </Text>

                    {/* Discipline pills */}
                    {/* Must be able to shrink: three pills would otherwise widen the whole list on a phone. */}
                    <div style={{ flex: phoneScreen ? "1 1 0" : undefined, display: "flex", gap: 4, flexWrap: "wrap" as const, justifyContent: "flex-end" }}>
                        {predatorType.disciplineOptions.map((disc) => (
                            <span
                                key={disc.name}
                                style={{
                                    fontSize: "0.68rem",
                                    fontFamily: "Inter, Segoe UI, sans-serif",
                                    padding: "2px 7px",
                                    borderRadius: "999px",
                                    background: meta.pillColor,
                                    border: `1px solid ${meta.borderColor}`,
                                    letterSpacing: "0.03em",
                                    color: "rgba(244, 236, 232, 0.85)",
                                    whiteSpace: "nowrap" as const,
                                }}
                            >
                                {titleCase(disc.name)}
                            </span>
                        ))}
                    </div>
                </div>

                {!isDisabled && (
                    <Box mt={6}>
                        <PredatorHuntingInfo
                            predatorTypeName={predatorTypeName}
                            testId={`predator-type-${slug}-hunting`}
                        />
                    </Box>
                )}
            </div>
        )
    }

    const createPredatorTypeStack = () => (
        <Stack gap="xl">
            <GeneratorStepHero
                leadText="Pick your"
                accentText="Predator Type"
                description="Choose a predator type that defines your feeding habits"
                secondaryDescription="Hunting pools use your Attribute and Skill dots. To change them, open Attributes or Skills in the Stages list (on smaller screens, use the menu button at the top). Saved dots stay until you finish a new set of picks."
                marginBottom={phoneScreen ? 18 : 26}
            />

            {CATEGORIES.map((meta) => (
                <Box key={meta.label} px={phoneScreen ? 4 : 12}>
                    <CategoryHeading
                        label={meta.label}
                        color={meta.accentColor}
                        lineColor={meta.lineColor}
                    />
                    <div>
                        {meta.predatorTypes.map((name) => createRow(name, meta))}
                    </div>
                </Box>
            ))}
        </Stack>
    )

    return (
        <div style={generatorScrollableShellStyle}>
            {isThinBlood ? (
                <div
                    style={{
                        ...generatorScrollableAreaStyle,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        textAlign: "center"
                    }}
                >
                    <Text fz={globals.largeFontSize} ta={"center"} component="span">
                        <b>Thin-bloods</b> do not have a predator type
                    </Text>
                    <Button
                        ml={"20px"}
                        color={"red"}
                        styles={generatorConfirmButtonStyles}
                        onClick={() => {
                            trackEvent({
                                action: "predatortype confirm clicked",
                                category: "predator type",
                                label: "thin-blood - no predator type"
                            })
                            nextStep()
                        }}
                    >
                        Continue
                    </Button>
                </div>
            ) : (
                <ScrollArea
                    style={generatorScrollableAreaStyle}
                    w="100%"
                    px={20}
                    pt={4}
                    pb={8}
                    type="always"
                    scrollbarSize={nightfallScrollbarSize}
                    styles={nightfallScrollAreaStyles}
                >
                    <div style={generatorScrollableContentStyle}>{createPredatorTypeStack()}</div>
                </ScrollArea>
            )}

            {pickedPredatorType != "" ? (
                <PredatorTypeModal
                    modalOpened={modalOpened}
                    closeModal={closeModal}
                    character={character}
                    pickedPredatorType={pickedPredatorType}
                    setCharacter={setCharacter}
                    nextStep={nextStep}
                    specialty={specialty}
                    setSpecialty={setSpecialty}
                    discipline={discipline}
                    setDiscipline={setDiscipline}
                />
            ) : null}
        </div>
    )
}

const CategoryHeading = ({
    label,
    color,
    lineColor
}: {
    label: string
    color: string
    lineColor: string
}) => (
    <Box mt="xs" mb="md">
        <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
            <div
                style={{
                    flex: 1,
                    height: "1px",
                    background: `linear-gradient(90deg, transparent 0%, ${lineColor} 50%, transparent 100%)`
                }}
            />
            <Text
                ta="center"
                style={{
                    fontFamily: "Cinzel, Georgia, serif",
                    fontSize: "0.96rem",
                    fontWeight: 600,
                    letterSpacing: "0.22em",
                    textTransform: "uppercase",
                    color
                }}
            >
                {label}
            </Text>
            <div
                style={{
                    flex: 1,
                    height: "1px",
                    background: `linear-gradient(90deg, transparent 0%, ${lineColor} 50%, transparent 100%)`
                }}
            />
        </div>
    </Box>
)

export default PredatorTypePicker

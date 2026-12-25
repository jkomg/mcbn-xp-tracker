import { Box, Image, ScrollArea, Stack, Text } from "@mantine/core"
import { RAW_GOLD, RAW_GREY, RAW_RED, rgba } from "~/theme/colors"
import { notifications } from "@mantine/notifications"
import { useEffect } from "react"
import ReactGA from "react-ga4"
import { trackEvent } from "../../utils/analytics"
import { ClanName, clanNameSchema } from "~/data/NameSchemas"
import { Character, getEmptyCharacter } from "../../data/Character"
import { clans } from "../../data/Clans"
import { AUTARKIS_NOTE, UNALIGNED_NOTE, sectIsAsked, sectIsUnaligned, sectNeedsStaffApproval, sects } from "../../data/Sects"
import { globals } from "../../globals"
import { ClanChange, clanChange, describeLoresheetPurchase } from "../clanMerits"
import { notDefault } from "../utils"
import {
    generatorScrollableAreaStyle,
    generatorScrollableContentStyle,
    generatorScrollableShellStyle
} from "./sharedGeneratorScrollableLayout"
import { nightfallScrollAreaStyles, nightfallScrollbarSize } from "./sharedScrollAreaStyles"
import { GeneratorStepHero } from "./sharedGeneratorUi"

type ClanPickerProps = {
    character: Character
    setCharacter: (character: Character) => void
    nextStep: () => void
}

const ClanPicker = ({ character, setCharacter, nextStep }: ClanPickerProps) => {
    useEffect(() => {
        ReactGA.send({ hitType: "pageview", title: "Clan Picker" })
    }, [])

    const isGhoul = character.age_category === "ghoul"

    const handleClanClick = (clan: ClanName) => {
        const change = clanChange(clan, character)
        notifyRemovals(clan, change)
        const newMerits = change.merits
        const newFlaws = change.flaws
        const loresheets = change.loresheet_purchases

        if (
            (notDefault(character, "disciplines") || notDefault(character, "predatorType")) &&
            clan !== character.clan
        ) {
            notifications.show({
                title: "Reset Disciplines",
                message: "Because you changed your clan",
                autoClose: 7000,
                color: "yellow"
            })
            setCharacter({
                ...character,
                clan,
                disciplines: [],
                availableDisciplineNames: clans[clan].nativeDisciplines,
                predatorType:
                    clan === "Thin-blood"
                        ? getEmptyCharacter().predatorType
                        : character.predatorType,
                merits: newMerits,
                flaws: newFlaws,
                loresheet_purchases: loresheets
            })
        } else {
            setCharacter({
                ...character,
                clan,
                availableDisciplineNames: clans[clan].nativeDisciplines,
                merits: newMerits,
                flaws: newFlaws,
                loresheet_purchases: loresheets
            })
        }

        trackEvent({ action: "clan clicked", category: "clans", label: clan })
        if (sectIsAsked(character) && !character.sect) {
            notifications.show({
                title: "Choose your sect",
                message: "Your sect is still to choose. Pick it at the top of the Clan step before you submit.",
                autoClose: 7000,
                color: "yellow"
            })
        }
        nextStep()
    }

    const handleSectClick = (sect: string) => {
        setCharacter({ ...character, sect })
        trackEvent({ action: "sect clicked", category: "sects", label: sect })
    }

    const createClanRow = (clan: ClanName) => {
        const isSelected = character.clan === clan
        const disciplines = clans[clan].nativeDisciplines

        return (
            <div
                key={clan}
                data-testid={`clan-${clan.toLowerCase().replace(/\s+/g, "-")}-card`}
                onClick={() => handleClanClick(clan)}
                onMouseEnter={(e) => {
                    if (!isSelected) {
                        e.currentTarget.style.borderLeftColor = rgba(RAW_RED, 0.65)
                        e.currentTarget.style.background = rgba(RAW_RED, 0.06)
                    }
                }}
                onMouseLeave={(e) => {
                    if (!isSelected) {
                        e.currentTarget.style.borderLeftColor = "rgba(255,255,255,0.05)"
                        e.currentTarget.style.background = "transparent"
                    }
                }}
                style={{
                    display: "flex",
                    alignItems: "center",
                    gap: globals.isPhoneScreen ? 10 : 14,
                    padding: globals.isPhoneScreen ? "8px 10px" : "10px 14px",
                    borderLeft: `3px solid ${isSelected ? rgba(RAW_RED, 0.85) : "rgba(255,255,255,0.05)"}`,
                    borderBottom: "1px solid rgba(255,255,255,0.04)",
                    background: isSelected ? rgba(RAW_RED, 0.1) : "transparent",
                    cursor: "pointer",
                    transition: "border-left-color 140ms ease, background 140ms ease"
                }}
            >
                <Image
                    src={clans[clan].logo}
                    h={globals.isPhoneScreen ? 32 : 40}
                    w={globals.isPhoneScreen ? 32 : 40}
                    fit="contain"
                    style={{ flexShrink: 0, opacity: isSelected ? 1 : 0.72 }}
                />
                <div style={{ flex: 1, minWidth: 0 }}>
                    <Text
                        style={{
                            fontFamily: "Cinzel, Georgia, serif",
                            fontWeight: isSelected ? 600 : 500,
                            fontSize: globals.isPhoneScreen ? "0.92rem" : "1rem",
                            color: isSelected ? rgba(RAW_RED, 1) : rgba(RAW_GREY, 0.92),
                            letterSpacing: "0.04em",
                            lineHeight: 1.2
                        }}
                    >
                        {clan}
                    </Text>
                    {!globals.isPhoneScreen && (
                        <Text
                            size="xs"
                            style={{
                                color: "rgba(200,185,170,0.5)",
                                marginTop: 2,
                                fontFamily: "Crimson Text, Georgia, serif",
                                fontSize: "0.82rem"
                            }}
                        >
                            {clans[clan].description}
                        </Text>
                    )}
                </div>
                <div
                    style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: 4,
                        justifyContent: "flex-end",
                        flexShrink: 0,
                        maxWidth: globals.isPhoneScreen ? 110 : 180
                    }}
                >
                    {disciplines.map((d) => (
                        <span
                            key={d}
                            style={{
                                fontSize: "0.68rem",
                                letterSpacing: "0.06em",
                                textTransform: "capitalize",
                                padding: "2px 6px",
                                borderRadius: 3,
                                background: rgba(RAW_GOLD, 0.1),
                                border: `1px solid ${rgba(RAW_GOLD, 0.22)}`,
                                color: rgba(RAW_GOLD, 0.78),
                                whiteSpace: "nowrap"
                            }}
                        >
                            {d}
                        </span>
                    ))}
                </div>
            </div>
        )
    }

    const clanList = (names: string[]) =>
        names.map((c) => clanNameSchema.parse(c)).map(createClanRow)

    return (
        <div style={generatorScrollableShellStyle}>
            <ScrollArea
                style={generatorScrollableAreaStyle}
                w={"100%"}
                px={globals.isPhoneScreen ? 10 : 20}
                pt={4}
                pb={8}
                scrollbarSize={nightfallScrollbarSize}
                type="always"
                styles={nightfallScrollAreaStyles}
            >
                <div style={generatorScrollableContentStyle}>
                    <GeneratorStepHero
                        leadText={isGhoul ? "What clan is your" : "Choose your"}
                        accentText={isGhoul ? "Domitor?" : "Clan"}
                        description={
                            isGhoul
                                ? "Your domitor is the vampire whose blood you drink. Their clan decides which Disciplines you can learn."
                                : "Your clan defines your lineage, your powers, and your curse."
                        }
                    />

                    <SectChooser
                        sect={character.sect ?? ""}
                        onChoose={handleSectClick}
                        asked={sectIsAsked(character)}
                    />

                    <Stack gap={0} mb={globals.isPhoneScreen ? 12 : 18}>
                        <CategoryHeading label="Usually found in the Camarilla" />
                        {clanList(["Banu Haqim", "Brujah", "Gangrel", "Malkavian", "Nosferatu", "Toreador", "Tremere", "Ventrue"])}

                        <CategoryHeading label="Usually found among the Anarchs" />
                        {clanList(["Caitiff", "Hecata", "Lasombra", "Ministry", "Ravnos", "Salubri", "Tzimisce"])}

                        <CategoryHeading label="Usually independent / Thin-Blood" />
                        {clanList(["Thin-blood"])}
                    </Stack>
                </div>
            </ScrollArea>
        </div>
    )
}

const SectChooser = ({
    sect,
    onChoose,
    asked
}: {
    sect: string
    onChoose: (sect: string) => void
    asked: boolean
}) => {
    if (!asked) return null
    return (
        <Box mb={globals.isPhoneScreen ? 12 : 18} data-testid="sect-chooser">
            <Text
                style={{
                    fontFamily: "Cinzel, Georgia, serif",
                    fontSize: "0.96rem",
                    fontWeight: 600,
                    letterSpacing: "0.12em",
                    textTransform: "uppercase",
                    color: rgba(RAW_RED, 1)
                }}
            >
                Your sect (required)
            </Text>
            <Text size="sm" style={{ color: "rgba(200,185,170,0.7)", margin: "4px 0 8px" }}>
                You choose your sect. The headings below only say where each clan is usually found.
            </Text>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {sects.map((option) => {
                    const selected = sect === option.value
                    return (
                        <button
                            key={option.value}
                            type="button"
                            data-testid={`sect-${option.value.toLowerCase()}-card`}
                            aria-pressed={selected}
                            onClick={() => onChoose(option.value)}
                            style={{
                                cursor: "pointer",
                                padding: "6px 14px",
                                borderRadius: 4,
                                fontFamily: "Cinzel, Georgia, serif",
                                letterSpacing: "0.04em",
                                color: selected ? rgba(RAW_RED, 1) : rgba(RAW_GREY, 0.92),
                                background: selected ? rgba(RAW_RED, 0.1) : "transparent",
                                border: `1px solid ${selected ? rgba(RAW_RED, 0.85) : "rgba(255,255,255,0.15)"}`
                            }}
                        >
                            {option.label}
                        </button>
                    )
                })}
            </div>
            {sectNeedsStaffApproval(sect) && (
                <Text
                    size="sm"
                    data-testid="sect-autarkis-note"
                    style={{ color: rgba(RAW_GOLD, 0.9), marginTop: 8 }}
                >
                    {AUTARKIS_NOTE}
                </Text>
            )}
            {sectIsUnaligned(sect) && (
                <Text
                    size="sm"
                    data-testid="sect-unaligned-note"
                    style={{ color: rgba(RAW_GOLD, 0.9), marginTop: 8 }}
                >
                    {UNALIGNED_NOTE}
                </Text>
            )}
        </Box>
    )
}

const CategoryHeading = ({ label }: { label: string }) => (
    <Box my="md">
        <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
            <div
                style={{
                    flex: 1,
                    height: "2px",
                    background: `linear-gradient(90deg, transparent 0%, ${rgba(RAW_RED, 0.38)} 50%, transparent 100%)`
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
                    color: rgba(RAW_RED, 1)
                }}
            >
                {label}
            </Text>
            <div
                style={{
                    flex: 1,
                    height: "2px",
                    background: `linear-gradient(90deg, transparent 0%, ${rgba(RAW_RED, 0.38)} 50%, transparent 100%)`
                }}
            />
        </div>
    </Box>
)

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`

/** Tell the player what the new clan took away, and what it gave back. */
const notifyRemovals = (clan: ClanName, change: ClanChange) => {
    if (change.removedLoresheetMerits.length > 0) {
        notifications.show({
            title: "Removed Loresheet Merits",
            message:
                `Not open to ${clan}: ${change.removedLoresheetMerits.map((m) => m.name).join(", ")}. ` +
                `${plural(change.freedAdvantagePoints, "Advantage Point")} can be spent again on the Freebies step.`,
            autoClose: 7000,
            color: "yellow"
        })
    }
    if (change.removedOtherMerits.length > 0) {
        notifications.show({
            title: "Reset (some) Merits",
            message: "Because you changed your clan",
            autoClose: 7000,
            color: "yellow"
        })
    }
    if (change.removedPurchases.length > 0) {
        notifications.show({
            title: "Removed Loresheets",
            message:
                `Not open to ${clan}: ${change.removedPurchases.map(describeLoresheetPurchase).join(", ")}. ` +
                `Their ${change.freedStartingXp} Starting XP is available again.`,
            autoClose: 7000,
            color: "yellow"
        })
    }
}

export default ClanPicker

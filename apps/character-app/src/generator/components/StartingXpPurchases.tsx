import { Button, Group, Select, Text, TextInput } from "@mantine/core"
import { ReactNode, useState } from "react"
import { CcXpPurchase, Character, containsBloodSorcery, containsOblivion } from "~/data/Character"
import { Ceremonies } from "~/data/Ceremonies"
import { disciplines } from "~/data/Disciplines"
import { Rituals } from "~/data/Rituals"
import { allSkills } from "~/data/Skills"
import { asksDetail, cleanTextDetail, needsTextDetail, textDetailPrompt } from "~/data/MeritFlawDetail"
import BackgroundOwnerField from "./BackgroundOwnerField"
import MeritFlawDetailInput from "~/components/MeritFlawDetailInput"
import { isMysticOfTheVoid, mysticEntry } from "~/data/MysticOfTheVoid"
import { capFor, isBanned, isFlagged, restrictionBlock, restrictionNote } from "~/data/meritRestrictions"
import { useMeritRestrictions } from "~/hooks/useMeritRestrictions"
import { RAW_RED, rgba } from "~/theme/colors"
import xpCosts from "~rules/xp_costs.json"
import {
    addCcPurchase,
    advantageLevel,
    advantageProblem,
    ccPurchaseRows,
    ceremonyProblem,
    disciplineDotCost,
    disciplineProblem,
    disciplineRating,
    isInClan,
    isTradePick,
    loresheetInClan,
    loresheetReview,
    outOfClanTeacher,
    powerProblem,
    purchasableAdvantages,
    PurchaseKind,
    removeCcPurchase,
    replacedByBuying,
    setCcPurchaseDetail,
    setCcPurchasePowers,
    ritualProblem,
    specialtyProblem,
} from "../ccPurchases"
import { upcase } from "../utils"
import MysticPowerPicker from "./MysticPowerPicker"

export type PurchaseTab = "specialties" | "disciplines" | "advantages" | "rituals"

const TAB_KINDS: Record<PurchaseTab, PurchaseKind[]> = {
    specialties: ["specialty"],
    disciplines: ["discipline"],
    advantages: ["merit", "background"],
    rituals: ["ritual", "ceremony"],
}

/** Rituals only appear once the character has a Discipline that uses them. */
export const purchaseTabs = (character: Character): { value: PurchaseTab; label: string }[] => [
    { value: "specialties", label: "Specialties" },
    { value: "disciplines", label: "Disciplines" },
    ...(containsBloodSorcery(character.disciplines) || containsOblivion(character.disciplines)
        ? [{ value: "rituals" as const, label: "Rituals" }]
        : []),
    { value: "advantages", label: "Merits & Backgrounds" },
]

const FONT_DISPLAY = "Cinzel, Georgia, serif"
const FONT_BODY = "Crimson Text, Georgia, serif"
const FONT_UI = "Inter, Segoe UI, sans-serif"
const C_FG = "rgba(244, 236, 232, 0.95)"
const C_MUTED = "rgba(220, 210, 205, 0.6)"
const C_GOLD = "rgba(195, 155, 90, 0.85)"

const slug = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

const purchaseLabel = (p: CcXpPurchase): string => {
    if (p.kind === "discipline") return `${upcase(p.discipline ?? "")}: ${p.name}`
    if (p.kind === "specialty") return `${upcase(p.skill ?? "")}: ${p.name}`
    if (p.dots) return `${p.name} +${p.dots}`
    return p.name
}

const Hint = ({ children }: { children: ReactNode }) => (
    <Text size="xs" c="dimmed" mb={10} style={{ fontFamily: FONT_UI }}>
        {children}
    </Text>
)

const ItemRow = ({
    title,
    detail,
    problem,
    children,
}: {
    title: string
    detail?: string
    problem?: string | null
    children: ReactNode
}) => (
    <div
        style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            padding: "8px 0",
            borderBottom: "1px solid rgba(125,91,72,0.15)",
        }}
    >
        <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontFamily: FONT_DISPLAY, fontSize: "0.85rem", color: C_FG }}>{title}</div>
            {detail ? (
                <div style={{ fontFamily: FONT_BODY, fontSize: "0.92rem", color: C_MUTED }}>{detail}</div>
            ) : null}
            {problem ? (
                <div style={{ fontFamily: FONT_UI, fontSize: "0.7rem", color: C_GOLD }}>{problem}</div>
            ) : null}
        </div>
        <Group gap={6} wrap="wrap" justify="flex-end" style={{ flexShrink: 0, maxWidth: "45%" }}>
            {children}
        </Group>
    </div>
)

type Props = {
    tab: PurchaseTab
    character: Character
    /** `undone` names the purchase the player removed on purpose. */
    onChange: (next: Character, undone?: CcXpPurchase) => void
    remaining: number
}

export default function StartingXpPurchases({ tab, character, onChange, remaining }: Props) {
    const [openDiscipline, setOpenDiscipline] = useState<string | null>(null)
    const [skill, setSkill] = useState<string | null>(null)
    const [specialty, setSpecialty] = useState("")
    const [search, setSearch] = useState("")
    // What the player has written for a merit that needs a detail, before buying it (#482).
    const [details, setDetails] = useState<Record<string, string>>({})
    // Staff bans, caps and flags on merits and flaws (#485).
    const restrictions = useMeritRestrictions()

    const buy = (purchase: CcXpPurchase) => onChange(addCcPurchase(character, purchase))

    const buyButton = (
        purchase: CcXpPurchase,
        cost: number,
        problem: string | null,
        label = `Buy · ${cost} XP`
    ) => (
        <Button
            key={label}
            size="compact-xs"
            variant="light"
            color="red"
            data-testid={`starting-xp-buy-${slug(purchase.name)}${purchase.dots ? `-${purchase.dots}` : ""}`}
            disabled={!!problem || cost > remaining}
            title={problem ?? (cost > remaining ? "Not enough XP left" : undefined)}
            onClick={() => buy(purchase)}
        >
            {label}
        </Button>
    )

    const rows = ccPurchaseRows(character)
    const bought = rows
        .map((row, index) => ({ ...row, index }))
        .filter((row) => TAB_KINDS[tab].includes(row.purchase.kind))

    const boughtList = bought.length > 0 && (
        <div
            data-testid="starting-xp-bought"
            style={{
                marginBottom: 18,
                padding: "8px 14px",
                borderRadius: 8,
                border: `1px solid ${rgba(RAW_RED, 0.25)}`,
                background: rgba(RAW_RED, 0.05),
            }}
        >
            {bought.map(({ purchase, cost, index }) => (
                <ItemRow key={index} title={purchaseLabel(purchase)} detail={`${cost} XP`}>
                    {/* A merit this purchase brought onto the sheet (not one raised from Freebies) keeps its detail here. */}
                    {asksDetail(purchase.name) && (purchase.from ?? 0) === 0 ? (
                        <MeritFlawDetailInput
                            data-testid={`starting-xp-detail-${slug(purchase.name)}`}
                            name={purchase.name}
                            value={purchase.detail}
                            requiredMessage="Required"
                            onChange={(value) => onChange(setCcPurchaseDetail(character, index, value))}
                        />
                    ) : null}
                    {purchase.kind === "merit" || purchase.kind === "background" ? (
                        <BackgroundOwnerField
                            character={character}
                            name={purchase.name}
                            onAnswer={(answers) => onChange({ ...character, ...answers })}
                        />
                    ) : null}
                    <Button
                        size="compact-xs"
                        variant="subtle"
                        color="gray"
                        data-testid={`starting-xp-undo-${slug(purchase.name)}`}
                        onClick={() => onChange(removeCcPurchase(character, index), purchase)}
                    >
                        Undo
                    </Button>
                </ItemRow>
            ))}
            {/* Mystic of the Void bought or raised here: its powers are chosen once, for every purchase of it (#481). */}
            {bought.some((row) => isMysticOfTheVoid(row.purchase.name)) && mysticEntry(character) ? (
                <div data-testid="starting-xp-mystic">
                    <Text size="sm" fw={600} mt={8}>
                        Mystic of the Void
                    </Text>
                    <MysticPowerPicker
                        character={character}
                        entry={mysticEntry(character)!}
                        onChange={(powers) => onChange(setCcPurchasePowers(character, powers))}
                    />
                </div>
            ) : null}
        </div>
    )

    if (tab === "specialties") {
        const cost = xpCosts["Skill Specialty"].flat_cost
        const name = specialty.trim().toLowerCase()
        const problem = skill ? specialtyProblem(character, skill, name) : "Pick a skill"
        return (
            <>
                <Hint>Cost: {cost} XP each · No more specialties in a skill than it has dots</Hint>
                {boughtList}
                <Group align="flex-end" gap={10}>
                    <Select
                        label="Skill"
                        searchable
                        data-testid="starting-xp-specialty-skill"
                        data={allSkills
                            .filter((s) => character.skills[s] > 0)
                            .map((s) => ({ value: s, label: `${upcase(s)} ${character.skills[s]}` }))}
                        value={skill}
                        onChange={setSkill}
                    />
                    <TextInput
                        label="Specialty"
                        data-testid="starting-xp-specialty-name"
                        value={specialty}
                        onChange={(e) => setSpecialty(e.currentTarget.value)}
                    />
                    <Button
                        data-testid="starting-xp-buy-specialty"
                        variant="light"
                        color="red"
                        disabled={!!problem || cost > remaining}
                        onClick={() => {
                            buy({ kind: "specialty", name, skill: skill ?? "" })
                            setSpecialty("")
                        }}
                    >
                        Buy · {cost} XP
                    </Button>
                </Group>
                {problem && name ? (
                    <Text size="xs" mt={8} style={{ color: C_GOLD }}>{problem}</Text>
                ) : null}
            </>
        )
    }

    if (tab === "disciplines") {
        const names = Object.keys(disciplines).filter(
            (d) => disciplines[d].powers.length > 0 &&
                (d !== "thin-blood alchemy" || isInClan(character, d))
        )
        const open = openDiscipline && names.includes(openDiscipline) ? openDiscipline : null
        const newRating = open ? disciplineRating(character, open) + 1 : 0
        const blocked = open ? disciplineProblem(character, open) : null
        const usesTeacher = (d: string) =>
            (!isInClan(character, d) && character.predatorType.pickedDiscipline !== d) ||
            loresheetReview(character, d) !== null
        return (
            <>
                <Hint>
                    Cost: new level × 5 XP in-clan, × 7 out-of-clan, × 6 for Caitiff · Your clan and
                    predator type Disciplines are always open. Others need a Mawla, a loresheet dot
                    that opens the Discipline (some also set the price), or the Low Clan loresheet
                    dot Trade Among Equals: that makes the Low Clan Discipline you chose there
                    (an already-submitted older draft with no choice uses the first you buy here)
                    cost the in-clan price. If that choice stops qualifying, no Discipline gets it
                    until you choose again. A Storyteller will check them.
                </Hint>
                {boughtList}
                <Group gap={8} mb={14}>
                    {names.map((d) => (
                        <Button
                            key={d}
                            size="compact-sm"
                            variant={open === d ? "filled" : "default"}
                            color="red.8"
                            data-testid={`starting-xp-discipline-${slug(d)}`}
                            onClick={() => setOpenDiscipline(d)}
                            style={{ opacity: disciplineProblem(character, d) ? 0.5 : 1 }}
                        >
                            {upcase(d)} {disciplineRating(character, d) || ""}
                        </Button>
                    ))}
                </Group>
                {open && blocked ? (
                    <Text size="sm" style={{ color: C_GOLD }} data-testid="starting-xp-discipline-blocked">
                        {blocked}
                    </Text>
                ) : null}
                {open && !blocked && usesTeacher(open) ? (
                    <Text size="sm" mb={8} style={{ color: C_GOLD }}>
                        {character.clan === "Caitiff" && !loresheetInClan(character, open) && !isTradePick(character, open)
                            ? "Charged the Caitiff price, allowed"
                            : isInClan(character, open) ||
                                character.predatorType.pickedDiscipline === open ||
                                loresheetInClan(character, open) ||
                                isTradePick(character, open)
                              ? "Opened"
                              : "Out-of-clan, allowed"}{" "}
                        by {outOfClanTeacher(character, open)}. A Storyteller will review this.
                    </Text>
                ) : null}
                {open && !blocked && isTradePick(character, open) ? (
                    <Text size="sm" mb={8} style={{ color: C_GOLD }}>
                        {upcase(open)} is your one Trade Among Equals Discipline if you buy it: × 5.
                    </Text>
                ) : null}
                {open && !blocked && newRating <= 5 ? (
                    <Text size="sm" mb={4} style={{ color: C_FG }} data-testid="starting-xp-next-dot">
                        {upcase(open)} {newRating} costs {disciplineDotCost(character, open, newRating)} XP.
                        Choose one power{newRating > 1 ? `, of level ${newRating} or lower` : ""}:
                    </Text>
                ) : null}
                {open && !blocked
                    ? [...disciplines[open].powers]
                          // Highest first: the new level is what players look for.
                          .sort((a, b) => b.level - a.level)
                          .filter((p) => p.level <= newRating)
                          .filter((p) => !character.disciplines.some((x) => x.name === p.name))
                          .map((p) => {
                              const problem = powerProblem(character, p)
                              return (
                                  <ItemRow
                                      key={p.name}
                                      title={`${p.name} (level ${p.level})`}
                                      detail={upcase(p.summary)}
                                      problem={problem}
                                  >
                                      {buyButton(
                                          { kind: "discipline", name: p.name, discipline: open },
                                          disciplineDotCost(character, open, newRating),
                                          problem
                                      )}
                                  </ItemRow>
                              )
                          })
                    : null}
            </>
        )
    }

    if (tab === "rituals") {
        const perLevel = xpCosts["Blood Sorcery Ritual"].level_multiplier
        const options = [
            ...(containsBloodSorcery(character.disciplines)
                ? Rituals.map((r) => ({
                      kind: "ritual" as const, item: r, problem: ritualProblem(character, r),
                  }))
                : []),
            ...(containsOblivion(character.disciplines)
                ? Ceremonies.map((c) => ({
                      kind: "ceremony" as const, item: c, problem: ceremonyProblem(character, c),
                  }))
                : []),
        ].filter((o) => o.problem !== "Already known")
        return (
            <>
                <Hint>Cost: level × {perLevel} XP, for rituals and ceremonies alike</Hint>
                {boughtList}
                {options.map(({ kind, item, problem }) => (
                    <ItemRow
                        key={`${kind}-${item.name}`}
                        title={`${item.name} (level ${item.level})`}
                        detail={upcase(item.summary)}
                        problem={problem}
                    >
                        {buyButton(
                            { kind, name: item.name, level: item.level },
                            item.level * perLevel,
                            problem
                        )}
                    </ItemRow>
                ))}
            </>
        )
    }

    const perDot = xpCosts["Advantage (Merit/Background)"].flat_per_dot
    return (
        <>
            <Hint>Cost: {perDot} XP per dot</Hint>
            {boughtList}
            <TextInput
                placeholder="Search merits and backgrounds"
                data-testid="starting-xp-advantage-search"
                value={search}
                onChange={(e) => setSearch(e.currentTarget.value)}
                mb={10}
            />
            {purchasableAdvantages(character)
                .filter((m) => m.name.toLowerCase().includes(search.trim().toLowerCase()))
                .map((m) => {
                    const level = advantageLevel(character, m.name)
                    const next = m.cost.find((c) => c > level)
                    if (next === undefined) return null
                    // A banned item can't be bought; a capped one only up to its cap (#485).
                    const cap = capFor(restrictions, m.name)
                    const banned = isBanned(restrictions, m.name)
                    const choices = banned ? [] : m.cost.filter((c) => c > level && (cap === null || c <= cap))
                    if (choices.length === 0) {
                        // Say why nothing can be bought instead of hiding the item.
                        return (
                            <ItemRow
                                key={m.name}
                                title={level ? `${m.name} (have ${level})` : m.name}
                                detail={m.summary}
                                problem={restrictionBlock(restrictions, m.name, next)}
                            >
                                {null}
                            </ItemRow>
                        )
                    }
                    // Not yet on the sheet: ask what it is for before it can be bought.
                    const askDetail = asksDetail(m.name) && level === 0
                    const typed = cleanTextDetail(details[m.name])
                    // Per rating: Mystic of the Void's second dot is for two clans only (#481).
                    const problemFor = (target: number) =>
                        advantageProblem(character, m, target - level) ??
                        (askDetail && needsTextDetail(m.name) && !typed ? `Answer "${textDetailPrompt(m.name)}" to buy it` : null)
                    const problem = choices.map(problemFor).find((p) => p !== null) ?? null
                    // Not blocking: a cap says how far it goes, a flag that staff will look.
                    const note = cap !== null || isFlagged(restrictions, m.name)
                        ? restrictionNote(restrictions, m.name)
                        : null
                    const replaces = replacedByBuying(character, m.name)
                    return (
                        <ItemRow
                            key={m.name}
                            title={replaces ? `${m.name} (replaces ${replaces} ${level})` : level ? `${m.name} (have ${level})` : m.name}
                            detail={note ? `${m.summary} — ${note}` : m.summary}
                            problem={problem}
                        >
                            {askDetail ? (
                                <MeritFlawDetailInput
                                    data-testid={`starting-xp-detail-input-${slug(m.name)}`}
                                    name={m.name}
                                    value={details[m.name]}
                                    requiredMessage={null}
                                    onChange={(value) => setDetails((prev) => ({ ...prev, [m.name]: value }))}
                                />
                            ) : null}
                            {choices.map((target) =>
                                buyButton(
                                    // The list kind is settled when it is applied.
                                    {
                                        kind: "merit",
                                        name: m.name,
                                        dots: target - level,
                                        ...(askDetail ? { detail: typed } : {}),
                                    },
                                    (target - level) * perDot,
                                    problemFor(target),
                                    `${"•".repeat(target)} · ${(target - level) * perDot} XP`
                                )
                            )}
                        </ItemRow>
                    )
                })}
        </>
    )
}

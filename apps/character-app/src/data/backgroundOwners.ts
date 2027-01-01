/**
 * Nicknamed main advantages (Haven, Mask, Retainer, Allies, Resources...; an Influence is
 * named by its sphere, kept with its write-up in `background_stories`), and what belongs
 * to each: a Haven's Library, a Mask's Zeroed, and the backgrounds an Ally, Retainer or
 * Mawla provides, which are not the character's own (`attached_backgrounds`).
 *
 * The creator holds each background once, by name, and rebuilds entries as the player goes
 * back and forth, so the player's answers are kept apart from them, by name:
 * `background_nicknames` {main advantage: nickname}, `background_owners` {addition: main
 * advantage} and `coterie_assets`. A main advantage's key there is its name, "Allies" for an
 * Ally (Effectiveness and Reliability are one), or a loresheet grant's id. Once a sheet is
 * approved the web app puts the same on the entries (`nickname`, `uid`, `belongs_to`,
 * `coterie`), which win. apps/web/app/background_owners.py reads both and decides.
 */
import rules from "~rules/background_nicknames.json"
import type { Character, MeritFlaw } from "./Character"
import { flawParentBackground } from "./backgroundFlawLinks"
import { characterLoresheetEffects } from "./loresheetGrants"
import { cleanTextDetail, nameWithDetail } from "./MeritFlawDetail"
import { advancedMeritsAndFlaws, essentialMeritsAndFlaws, getKnownBackgroundNames } from "./MeritsAndFlaws"
import { getSphere } from "./backgroundStories"
import { boughtUnderANickname, predatorTypeGrants } from "./predatorTypeGrants"

export const NICKNAME_MAX_LENGTH: number = rules.max_length
export const DISASSOCIATED: string = rules.disassociated
export const COTERIE_ANSWERS = ["donated", "purchased"] as const
export type CoterieAnswer = (typeof COTERIE_ANSWERS)[number]

const ALLIES = "Allies"
const nameKey = (name: string): string => name.toLowerCase().split(/\s+/).filter(Boolean).join(" ")
const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
// Longest first, so "Allies: Reliability" is not an Ally called Reliability.
const MAIN_NAMES = rules.kinds
    .flatMap(({ kind, names }) => names.map((name) => ({ kind, name })))
    .sort((a, b) => b.name.length - a.name.length)

// A Haven's, Mask's or Fame's own merits; its flaws are in backgroundFlawLinks.ts.
const PARTS = new Map<string, string>([["Secret Master", "Mawla"]])
for (const category of [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]) {
    const parent = ["Haven", "Mask", "Fame"].find((name) => category.title.endsWith(name))
    if (parent) for (const merit of category.merits) if (merit.name !== parent) PARTS.set(merit.name, parent)
}

export const cleanNickname = (raw: unknown): string =>
    [...cleanTextDetail(raw)].slice(0, NICKNAME_MAX_LENGTH).join("").trimEnd()

/** "Haven (Loft)" is a Haven, by the catalogue's name "Haven", labelled "Loft". */
const splitName = (name: string): { kind: string; base: string; label: string } | null => {
    const text = name.split(/\s+/).filter(Boolean).join(" ")
    for (const main of MAIN_NAMES) {
        if (!new RegExp(`^${escaped(main.name)}\\s*($|[(:,#\\d\u2013-])`, "i").test(text)) continue
        const label = text.slice(main.name.length).replace(/^[\s(:,#\u2013-]+|[\s)]+$/g, "")
        return { kind: main.kind, base: main.name, label: cleanNickname(label) }
    }
    return null
}

const keyOf = (kind: string, base: string): string => (kind === ALLIES ? ALLIES : base)

/** Whether this one is named by an influence sphere rather than a nickname of its own. */
export const namedBySphere = (key: string): boolean =>
    rules.kinds.some((k) => k.kind === key && "spheres" in k && k.spheres)

/** The player's nickname kept under a key (cleaned), or "". */
export const nicknameAnswer = (character: Character, key: string): string => {
    const answers = character.background_nicknames ?? {}
    if (!namedBySphere(key) || key in answers) return cleanNickname(answers[key])
    return getSphere(character.background_stories?.[key]?.sphere)?.name ?? ""
}

/** The key a main advantage's nickname is kept under, or null for anything else. */
export const mainAdvantageKey = (name: string): string | null => {
    const main = splitName(name)
    return main ? keyOf(main.kind, main.base) : null
}

/** The kind of main advantage an entry is an addition to ("Haven" for a Library), or "". */
export const requiredKind = (item: Pick<MeritFlaw, "name" | "background">): string =>
    splitName(item.name)
        ? ""
        : (PARTS.get(item.name) ?? flawParentBackground(item.name) ?? item.background ?? "")

export type MainAdvantage = {
    /** What the creator's answers call it. */
    key: string
    id: string
    kind: string
    /** "Haven (Loft)", or "Haven" until it has a nickname. */
    name: string
    dots: string
    nickname: string
    items: MeritFlaw[]
}

const picks = (character: Character): MeritFlaw[] => character.predatorType?.pickedMeritsAndFlaws ?? []
// Those that include what the predator type gave under their name.
const isFirst = (item: MeritFlaw) => item.level > 0 && !boughtUnderANickname(item)
const dotsText = (level: number) => `${level} dot${level === 1 ? "" : "s"}`

/** The character's main advantages, as background_owners.py lists them. */
export const mainAdvantages = (character: Character): MainAdvantage[] => {
    const listed = [...(character.backgrounds ?? []), ...character.merits]
    const names = new Set(listed.filter(isFirst).map((item) => nameKey(item.name)))
    const held = [...listed, ...picks(character).filter((p) => p.type === "merit" && !names.has(nameKey(p.name)))]
    const first = [...listed, ...picks(character)].filter(isFirst)
    for (const item of first) names.add(nameKey(item.name))
    // Either half of an Ally the player rated is the same Ally as the predator type's.
    const ally = first.some((item) => splitName(item.name)?.kind === ALLIES)

    type Group = Omit<MainAdvantage, "name" | "dots" | "items"> & { parts: Map<string, MeritFlaw> }
    const groups: Group[] = []
    const answered = new Set<string>()
    for (const item of held) {
        const main = splitName(item.name)
        // An Ally's half may be on the sheet at 0; a whole one at 0 is not there.
        if (!main || (item.level <= 0 && main.kind !== ALLIES)) continue
        let key = ""
        let nickname = cleanNickname(item.nickname) || main.label
        if (!nickname && !answered.has(main.base)) {
            key = keyOf(main.kind, main.base)
            nickname = nicknameAnswer(character, key)
            answered.add(main.base)
        }
        const id = item.uid ?? ""
        const same =
            main.kind === ALLIES
                ? groups.find(
                      (g) =>
                          g.kind === ALLIES &&
                          !g.parts.has(main.base) &&
                          (id && g.id ? id === g.id : nameKey(nickname) === nameKey(g.nickname))
                  )
                : undefined
        if (same) {
            same.parts.set(main.base, item)
            same.id ||= id
        } else groups.push({ key, id, kind: main.kind, nickname, parts: new Map([[main.base, item]]) })
    }
    const rated = groups.filter((g) => [...g.parts.values()].some((item) => item.level > 0))
    const found: MainAdvantage[] = rated.map(({ parts, ...group }) => {
        const [base, first] = [...parts][0]
        const half = (name: string) => `${name} ${parts.get(`${ALLIES}: ${name}`)?.level ?? 0}`
        return {
            ...group,
            items: [...parts.values()],
            name: group.nickname
                ? `${keyOf(group.kind, base)} (${group.nickname})`
                : group.kind === ALLIES ? ALLIES : nameWithDetail(first),
            dots:
                group.kind === ALLIES && !parts.has(ALLIES)
                    ? `${half("Effectiveness")}, ${half("Reliability")}`
                    : dotsText(Math.max(...[...parts.values()].map((item) => item.level))),
        }
    })

    // What a predator type or a loresheet gives has no entry of its own. A predator type's is
    // part of the one the player raised; a loresheet's is another.
    const granted = [
        ...predatorTypeGrants(character)
            .filter((g) => g.type === "merit" && !names.has(nameKey(g.name)))
            .filter((g) => !(ally && splitName(g.name)?.kind === ALLIES))
            .map((g) => ({ id: `predator:${nameKey(g.name)}`, name: g.name, level: g.level, loresheet: "" })),
        ...characterLoresheetEffects(character)
            .grants.filter((g) => g.kind === "background")
            .map((g) => ({
                id: `loresheet:${g.loresheet_id}:${g.dot}:${nameKey(g.name)}`,
                name: g.name, level: g.level, loresheet: g.loresheet,
            })),
    ].filter((g) => !listed.some((item) => item.uid === g.id) && !(character.lost_grants ?? []).includes(g.id))
    for (const grant of granted) {
        const main = splitName(grant.name)
        if (!main || grant.level <= 0) continue
        const key = grant.loresheet ? grant.id : keyOf(main.kind, main.base)
        let nickname = nicknameAnswer(character, key) || main.label
        // The write-up's sphere is about this one if the character has no other.
        if (!nickname && namedBySphere(main.kind)) {
            nickname = found.some((o) => o.kind === main.kind) ? "" : nicknameAnswer(character, main.base)
        } else if (!nickname) nickname = cleanNickname(grant.loresheet)
        found.push({
            key, id: grant.id, kind: main.kind, nickname, items: [],
            name: nickname ? `${keyOf(main.kind, main.base)} (${nickname})` : grant.name,
            dots: dotsText(grant.level),
        })
    }
    const texts = found.map((o) => nameKey(o.name))
    return found.map((o, i) =>
        texts.filter((t) => t === texts[i]).length > 1
            ? { ...o, name: `${o.name} #${texts.slice(0, i + 1).filter((t) => t === texts[i]).length}` }
            : o
    )
}

type Link =
    | { state: "linked" | "only"; owner: MainAdvantage }
    | { state: "several" | "lost" | "loose" | ""; owner?: undefined }

const attachedList = (character: Character): MeritFlaw[] => character.attached_backgrounds ?? []

/** What an entry belongs to, as background_owners.link_of has it. */
export const linkOf = (character: Character, item: MeritFlaw, held = mainAdvantages(character)): Link => {
    const attached = attachedList(character).includes(item)
    const kind = attached ? "" : requiredKind(item)
    if (!attached && !kind) return { state: "" }
    const own = item.belongs_to !== undefined
    const recorded = item.belongs_to ?? character.background_owners?.[item.name]
    if (recorded === DISASSOCIATED) return { state: "loose" }
    if (own && recorded === "") return { state: "" }
    const possible = held.filter((o) => (attached ? rules.people.includes(o.kind) : o.kind === kind))
    if (recorded) {
        for (const match of [
            possible.filter((o) => o.id === recorded),
            possible.filter((o) => o.key === recorded),
            possible.filter((o) => nameKey(o.name) === nameKey(recorded)),
        ]) {
            if (match.length === 1) return { state: "linked", owner: match[0] }
            if (match.length > 1) return { state: "several" }
        }
        if (own) return { state: "lost" }
    }
    if (attached) return { state: "several" }
    return possible.length === 1 ? { state: "only", owner: possible[0] } : { state: possible.length ? "several" : "" }
}

/** Everything on the sheet that is an addition to a main advantage. */
export const additions = (character: Character): MeritFlaw[] =>
    [...(character.backgrounds ?? []), ...character.merits, ...character.flaws, ...picks(character)].filter((item) =>
        requiredKind(item)
    )

/** What Review & Submit and the web app refuse a sheet for (background_owners.nickname_problems). */
export const nicknameProblems = (character: Character): string[] => {
    // Nothing is lost before play: a new sheet that says so is not believed.
    const held = mainAdvantages({ ...character, lost_grants: undefined })
    const problems = held.flatMap((o) =>
        !o.nickname || (namedBySphere(o.kind) && !getSphere(o.nickname))
            ? [`${o.name} needs a ${namedBySphere(o.kind) ? "sphere" : "nickname"}`]
            : held.filter((x) => x.kind === o.kind && nameKey(x.nickname) === nameKey(o.nickname)).length > 1
              ? [`Two ${o.kind} entries are both called ${o.nickname}`]
              : []
    )
    for (const item of attachedList(character)) {
        if (!["linked", "loose"].includes(linkOf(character, item, held).state)) {
            problems.push(`Say who provides ${item.name}`)
        }
    }
    for (const item of additions(character)) {
        if (["several", "lost"].includes(linkOf(character, item, held).state)) {
            problems.push(`Say which ${requiredKind(item)} ${item.name} belongs to`)
        }
    }
    return [...new Set(problems)]
}

export type OwnerAnswers = Partial<Pick<
    Character,
    "background_nicknames" | "background_owners" | "attached_backgrounds" | "coterie_assets" | "background_stories"
>>

export const withNickname = (character: Character, key: string, nickname: string): OwnerAnswers =>
    namedBySphere(key)
        ? {
              background_stories: {
                  ...character.background_stories,
                  [key]: { text: character.background_stories?.[key]?.text ?? "", sphere: nickname },
              },
          }
        : { background_nicknames: { ...character.background_nicknames, [key]: nickname } }

/** `owner` is a main advantage's key, or DISASSOCIATED. */
export const withOwner = (character: Character, name: string, owner: string): OwnerAnswers => ({
    background_owners: { ...character.background_owners, [name]: owner },
})

/** Backgrounds an Ally, Retainer or Mawla can provide. */
export const attachableNames = (): string[] => [...getKnownBackgroundNames()].sort()

export const providers = (character: Character): MainAdvantage[] =>
    mainAdvantages(character).filter((o) => rules.people.includes(o.kind))

export const withAttached = (character: Character, name: string, level: number, owner: string): OwnerAnswers => ({
    attached_backgrounds: [
        ...attachedList(character),
        { name, level, type: "merit", summary: "", excludes: [], belongs_to: owner },
    ],
})

export const withoutAttached = (character: Character, item: MeritFlaw): OwnerAnswers => ({
    attached_backgrounds: attachedList(character).filter((held) => held !== item),
})

export const coterieAnswer = (character: Character, item: MeritFlaw): CoterieAnswer | null => {
    const said = item.coterie ?? character.coterie_assets?.[item.name]
    return COTERIE_ANSWERS.find((answer) => answer === said) ?? null
}

export const withCoterieAsset = (character: Character, name: string, answer: CoterieAnswer | null): OwnerAnswers => {
    const { [name]: _was, ...rest } = character.coterie_assets ?? {}
    return { coterie_assets: answer ? { ...rest, [name]: answer } : rest }
}

/** What the sheet says after an entry, in background_owners.owner_note's words. */
export const ownerNote = (character: Character, item: MeritFlaw): string => {
    const held = mainAdvantages(character)
    // A predator type's or loresheet's grant is drawn from a copy: told by its name.
    const itself =
        held.find((o) => o.items.includes(item)) ??
        ("source" in item ? held.find((o) => o.id.startsWith("loresheet:") && o.id.endsWith(`:${nameKey(item.name)}`)) : undefined)
    const link = linkOf(character, item, held)
    const kind = requiredKind(item)
    const notes = [
        itself?.nickname && !splitName(item.name)?.label ? `(${itself.nickname})` : "",
        itself?.name.match(/#\d+$/)?.[0] ?? "",
        link.owner
            ? `${rules.people.includes(link.owner.kind) ? "from" : "on"} ${link.owner.name}`
            : link.state === "several"
              ? `${kind ? `which ${kind}` : "from whom"}? not recorded`
              : link.state === "lost"
                ? "what this belonged to is no longer on the sheet"
                : link.state === "loose" ? DISASSOCIATED : "",
    ]
    const coterie = coterieAnswer(character, item)
    return [...notes, coterie ? `coterie asset, ${coterie}` : ""].filter(Boolean).join(", ")
}

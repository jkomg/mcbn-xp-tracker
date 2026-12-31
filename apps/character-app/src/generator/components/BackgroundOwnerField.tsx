import { Select, TextInput } from "@mantine/core"
import { useEffect, useState } from "react"
import { Character } from "../../data/Character"
import {
    additions,
    cleanNickname,
    DISASSOCIATED,
    linkOf,
    mainAdvantageKey,
    mainAdvantages,
    namedBySphere,
    NICKNAME_MAX_LENGTH,
    nicknameAnswer,
    OwnerAnswers,
    requiredKind,
    withNickname,
    withOwner,
} from "../../data/backgroundOwners"
import { influenceSpheres } from "../../data/backgroundStories"

const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

type NicknameInputProps = {
    /** What the answer is kept under (MainAdvantage.key). */
    answerKey: string
    /** Its MainAdvantage.kind: an Influence is picked from the spheres. */
    kind: string
    label: string
    saved: string
    onSave: (nickname: string) => void
}

/** Saves when the player leaves the field: every keystroke would rebuild the sheet. */
export const NicknameInput = ({ answerKey, kind, label, saved, onSave }: NicknameInputProps) => {
    const [text, setText] = useState(saved)
    useEffect(() => setText(saved), [saved])
    if (namedBySphere(kind)) {
        return (
            <Select
                data-testid={`nickname-${slug(answerKey)}`}
                label={label}
                placeholder="Pick its sphere"
                data={influenceSpheres.map((sphere) => sphere.name)}
                value={saved || null}
                error={saved ? undefined : "Needed before you can submit"}
                onChange={(value) => value && onSave(value)}
                allowDeselect={false}
                searchable
                size="xs"
                comboboxProps={{ withinPortal: true }}
            />
        )
    }
    return (
        <TextInput
            data-testid={`nickname-${slug(answerKey)}`}
            label={label}
            placeholder="e.g. The Loft, Capone's crew"
            value={text}
            maxLength={NICKNAME_MAX_LENGTH}
            error={cleanNickname(text) ? undefined : "Needed before you can submit"}
            onChange={(event) => setText(event.currentTarget.value)}
            onBlur={() => {
                if (text !== saved) onSave(text)
            }}
            size="xs"
        />
    )
}

type OwnerSelectProps = {
    character: Character
    name: string
    label: string
    onAnswer: (answers: OwnerAnswers) => void
}

/** Which Haven, Mask... an addition belongs to, by nickname, or none any more. */
export const OwnerSelect = ({ character, name, label, onAnswer }: OwnerSelectProps) => {
    const item = additions(character).find((entry) => entry.name === name)
    if (!item) return null
    const held = mainAdvantages(character)
    const kind = requiredKind(item)
    const owners = held.filter((o) => o.kind === kind)
    const link = linkOf(character, item, held)
    const keyFor = (o: { key: string; id: string }) => o.key || o.id
    return (
        <Select
            data-testid={`owner-${slug(name)}`}
            label={label}
            placeholder={owners.length ? `Which ${kind}?` : `No ${kind} yet`}
            data={[
                ...owners.filter(keyFor).map((o) => ({ value: keyFor(o), label: o.name })),
                { value: DISASSOCIATED, label: "Disassociated (not part of any now)" },
            ]}
            value={link.owner ? keyFor(link.owner) : link.state === "loose" ? DISASSOCIATED : null}
            error={link.state === "several" || link.state === "lost" ? "Needed before you can submit" : undefined}
            onChange={(value) => value && onAnswer(withOwner(character, name, value))}
            allowDeselect={false}
            size="xs"
            comboboxProps={{ withinPortal: true }}
        />
    )
}

type Props = {
    character: Character
    /** The merit, flaw or background just taken. */
    name: string
    onAnswer: (answers: OwnerAnswers) => void
}

/** Beside a pick: the nickname of a main advantage, or what an addition belongs to. */
const BackgroundOwnerField = ({ character, name, onAnswer }: Props) => {
    const key = mainAdvantageKey(name)
    if (key) {
        const main = mainAdvantages(character).find((o) => o.key === key)
        return main ? (
            <NicknameInput
                answerKey={key}
                kind={main.kind}
                label={namedBySphere(key) ? `Sphere of this ${key}` : `Nickname for ${key === "Allies" ? "this Ally" : `your ${key}`}`}
                saved={nicknameAnswer(character, key)}
                onSave={(nickname) => onAnswer(withNickname(character, key, nickname))}
            />
        ) : null
    }
    return <OwnerSelect character={character} name={name} label={`${name} belongs to`} onAnswer={onAnswer} />
}

export default BackgroundOwnerField

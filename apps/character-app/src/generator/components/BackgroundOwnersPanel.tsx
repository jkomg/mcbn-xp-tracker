import { ActionIcon, Box, Button, Checkbox, Group, Select, Stack, Text } from "@mantine/core"
import { IconX } from "@tabler/icons-react"
import { ReactNode, useState } from "react"
import { RAW_GOLD, rgba } from "~/theme/colors"
import { Character } from "../../data/Character"
import {
    additions,
    attachableNames,
    coterieAnswer,
    CoterieAnswer,
    linkOf,
    mainAdvantageKey,
    mainAdvantages,
    namedBySphere,
    OwnerAnswers,
    providers,
    requiredKind,
    withAttached,
    withCoterieAsset,
    withNickname,
    withoutAttached,
} from "../../data/backgroundOwners"
import { NicknameInput, OwnerSelect } from "./BackgroundOwnerField"

type BackgroundOwnersPanelProps = {
    character: Character
    onAnswer: (answers: OwnerAnswers) => void
}

const Section = ({ title, help, testId, children }: { title: string; help: string; testId: string; children: ReactNode }) => (
    <Box
        data-testid={testId}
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
            <Text style={{ fontFamily: "Cinzel, Georgia, serif", letterSpacing: "0.06em", color: rgba(RAW_GOLD, 1) }}>
                {title}
            </Text>
            <Text size="sm">{help}</Text>
            {children}
        </Stack>
    </Box>
)

/** Backgrounds an Ally, Retainer or Mawla provides: not the character's own, no XP. */
const ProvidedBackgrounds = ({ character, onAnswer }: BackgroundOwnersPanelProps) => {
    const people = providers(character).map((o) => ({ value: o.key || o.id, label: o.name }))
    const [name, setName] = useState<string | null>(null)
    const [level, setLevel] = useState("1")
    const [chosen, setChosen] = useState<string | null>(null)
    const held = character.attached_backgrounds ?? []
    if (people.length === 0 && held.length === 0) return null
    const owner = people.find((p) => p.value === chosen)?.value ?? (people.length === 1 ? people[0].value : null)
    return (
        <Section
            title="Provided by others"
            help="Backgrounds that belong to your Ally, Retainer or Mawla. They are not your character's own and cost no dots or XP. Leave this empty if there are none."
            testId="provided-backgrounds"
        >
            {held.map((item, index) => (
                <Group key={index} gap="xs" wrap="nowrap">
                    <Text size="sm" style={{ flex: 1 }}>
                        {`${item.name} ${"•".repeat(item.level)} `}
                        <Text span c={linkOf(character, item).owner ? "dimmed" : "yellow"} size="sm">
                            {linkOf(character, item).owner
                                ? `from ${linkOf(character, item).owner?.name}`
                                : "who provided this is gone: remove it, or add it again"}
                        </Text>
                    </Text>
                    <ActionIcon
                        variant="subtle"
                        color="gray"
                        aria-label={`Remove ${item.name}`}
                        onClick={() => onAnswer(withoutAttached(character, item))}
                    >
                        <IconX size={16} />
                    </ActionIcon>
                </Group>
            ))}
            {people.length > 0 ? (
                <Group gap="xs" align="flex-end">
                    <Select
                        data-testid="provided-name"
                        label="Background"
                        placeholder="Pick one"
                        data={attachableNames()}
                        value={name}
                        onChange={setName}
                        searchable
                        size="xs"
                        comboboxProps={{ withinPortal: true }}
                    />
                    <Select
                        data-testid="provided-dots"
                        label="Dots"
                        data={["1", "2", "3", "4", "5"]}
                        value={level}
                        onChange={(value) => setLevel(value ?? "1")}
                        allowDeselect={false}
                        w={70}
                        size="xs"
                        comboboxProps={{ withinPortal: true }}
                    />
                    <Select
                        data-testid="provided-by"
                        label="Provided by"
                        placeholder="Pick who"
                        data={people}
                        value={owner}
                        onChange={setChosen}
                        allowDeselect={false}
                        size="xs"
                        comboboxProps={{ withinPortal: true }}
                    />
                    <Button
                        data-testid="provided-add"
                        size="xs"
                        variant="light"
                        color="yellow"
                        disabled={!name || !owner}
                        onClick={() => {
                            if (!name || !owner) return
                            onAnswer(withAttached(character, name, Number(level), owner))
                            setName(null)
                        }}
                    >
                        Add
                    </Button>
                </Group>
            ) : null}
        </Section>
    )
}

/** Nicknames, what belongs to what, what others provide, and coterie assets. */
const BackgroundOwnersPanel = ({ character, onAnswer }: BackgroundOwnersPanelProps) => {
    const mains = mainAdvantages(character).filter((o) => o.key)
    const parts = [...new Set(additions(character).map((item) => item.name))]
    const own = [...(character.backgrounds ?? []), ...character.merits.filter((m) => mainAdvantageKey(m.name) || requiredKind(m))]
        .filter((item) => item.level > 0)
    return (
        <>
            {mains.length > 0 || parts.length > 0 ? (
                <Section
                    title="Nicknames"
                    help="Give each of these a nickname, then pick what each addition belongs to. Disassociated is for something your character keeps after losing where it came from."
                    testId="background-owners"
                >
                    {mains.map((main) => (
                        <NicknameInput
                            key={main.key}
                            answerKey={main.key}
                            kind={main.kind}
                            label={`${main.key.startsWith("loresheet:") ? main.name : main.key}, ${main.dots}`}
                            saved={namedBySphere(main.kind) ? main.nickname : (character.background_nicknames?.[main.key] ?? main.nickname)}
                            onSave={(nickname) => onAnswer(withNickname(character, main.key, nickname))}
                        />
                    ))}
                    {parts.map((name) => (
                        <OwnerSelect
                            key={name}
                            character={character}
                            name={name}
                            label={`${name} belongs to`}
                            onAnswer={onAnswer}
                        />
                    ))}
                </Section>
            ) : null}
            <ProvidedBackgrounds character={character} onAnswer={onAnswer} />
            {own.length > 0 ? (
                <Section
                    title="Coterie assets"
                    help="Tick anything you donated to your coterie or bought for it. This is a record for the coterie's asset list."
                    testId="coterie-assets"
                >
                    {own.map((item) => {
                        const answer = coterieAnswer(character, item)
                        const save = (next: CoterieAnswer | null) => onAnswer(withCoterieAsset(character, item.name, next))
                        return (
                            <Group key={item.name} gap="sm">
                                <Checkbox
                                    label={`${item.name} ${"•".repeat(item.level)}`}
                                    checked={answer !== null}
                                    onChange={(event) => save(event.currentTarget.checked ? "donated" : null)}
                                />
                                {answer ? (
                                    <Select
                                        aria-label={`How ${item.name} came to the coterie`}
                                        data={[
                                            { value: "donated", label: "Donated" },
                                            { value: "purchased", label: "Purchased" },
                                        ]}
                                        value={answer}
                                        onChange={(value) => save(value as CoterieAnswer)}
                                        allowDeselect={false}
                                        w={130}
                                        size="xs"
                                        comboboxProps={{ withinPortal: true }}
                                    />
                                ) : null}
                            </Group>
                        )
                    })}
                </Section>
            ) : null}
        </>
    )
}

export default BackgroundOwnersPanel

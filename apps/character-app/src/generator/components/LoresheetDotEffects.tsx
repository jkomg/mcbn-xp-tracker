import { NumberInput, Radio, Stack, Text, TextInput } from "@mantine/core"
import type { Character } from "~/data/Character"
import { Loresheet, LoresheetDot } from "~/data/Loresheets"
import { canBeTradePick, staleTradeChoice } from "../ccPurchases"
import {
    choiceKey,
    describeEffect,
    dotStatus,
    LoresheetChoice,
    LoresheetEffect,
    savedPickIndex,
    splitOptionMax,
    splitOptionMin,
    splitRemaining,
    statusLabel,
} from "~/data/loresheetEffects"

const FONT_UI = "Inter, Segoe UI, sans-serif"
const FONT_BODY = "Crimson Text, Georgia, serif"
const C_MUTED = "rgba(220, 210, 205, 0.7)"
const C_GOLD = "rgba(195, 155, 90, 0.85)"
const C_WARN = "rgba(230, 120, 110, 0.9)"

type Choices = Record<string, LoresheetChoice>

/**
 * What a loresheet dot puts on the sheet, its server ruling, and (once the
 * dot is taken) the choices the player makes about it. Rendered next to the
 * dot's row, never inside its button.
 */
const LoresheetDotEffects = ({
    loresheet,
    dot,
    selected,
    choices,
    onChoicesChange,
    character,
}: {
    loresheet: Loresheet
    dot: LoresheetDot
    selected: boolean
    choices: Choices
    onChoicesChange: (next: Choices) => void
    /** Lets Trade Among Equals (#480) grey out the Disciplines the character can't use. */
    character?: Character
}) => {
    const status = dotStatus(loresheet, dot)
    const badge = statusLabel(status)
    const effects = dot.effects ?? []
    if (!badge && !dot.houseRule && effects.length === 0) return null

    const setChoice = (key: string, choice: LoresheetChoice) => onChoicesChange({ ...choices, [key]: choice })

    const renderEffects = (list: LoresheetEffect[], prefix: string) =>
        list.map((effect, index) => {
            const path = prefix ? `${prefix}/${index}` : String(index)
            const key = choiceKey(loresheet.id, dot.dot, path)
            const choice = choices[key]
            const line = (
                <Text key={`${key}-line`} style={{ fontFamily: FONT_BODY, fontSize: "0.85rem", color: C_MUTED }}>
                    {effect.kind === "bonus" ? "◦ " : "+ "}
                    {describeEffect(effect)}
                </Text>
            )
            if (!selected) return line

            if (effect.kind === "split") {
                const remaining = splitRemaining(effect, choice)
                return (
                    <div key={key} data-testid={`ls-split-${key}`}>
                        {line}
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, margin: "4px 0 2px 12px" }}>
                            {effect.options.map((option) => {
                                const value = choice?.split?.[option] ?? 0
                                const max = Math.min(splitOptionMax(effect, option), value + remaining)
                                const min = splitOptionMin(option)
                                return (
                                    <NumberInput
                                        key={option}
                                        label={min > 1 ? `${option} (${min}+)` : option}
                                        error={value > 0 && value < min ? `0 or at least ${min}` : undefined}
                                        size="xs"
                                        w={130}
                                        min={0}
                                        max={max}
                                        allowDecimal={false}
                                        value={value}
                                        onChange={(next) => {
                                            const n = Math.max(0, Math.min(max, Math.floor(Number(next) || 0)))
                                            setChoice(key, { ...choice, split: { ...choice?.split, [option]: n } })
                                        }}
                                    />
                                )
                            })}
                        </div>
                        <Text style={{ fontFamily: FONT_UI, fontSize: "0.7rem", marginLeft: 12, color: remaining > 0 && !effect.optional ? C_WARN : C_MUTED }}>
                            {remaining > 0
                                ? `${remaining} dot${remaining === 1 ? "" : "s"} left to place${effect.optional ? " (optional)" : ""}`
                                : "All dots placed"}
                        </Text>
                    </div>
                )
            }
            if (effect.kind === "pick") {
                const picked = savedPickIndex(choice?.pick)
                return (
                    <div key={key} data-testid={`ls-pick-${key}`}>
                        <Radio.Group
                            value={picked === null ? null : String(picked)}
                            onChange={(value) => setChoice(key, { pick: Number(value) })}
                            label={<span style={{ fontFamily: FONT_BODY, color: C_MUTED }}>{effect.prompt}</span>}
                            size="xs"
                        >
                            <Stack gap={4} mt={4} ml={12}>
                                {effect.options.map((option, optionIndex) => {
                                    // Trade Among Equals (#480): only a Low Clan Discipline the
                                    // character doesn't already have at the in-clan price.
                                    const unusable =
                                        character !== undefined &&
                                        loresheet.id === "low-clan" &&
                                        dot.dot === 4 &&
                                        !canBeTradePick(character, option.label.toLowerCase())
                                    return (
                                        <Radio
                                            key={option.label}
                                            value={String(optionIndex)}
                                            label={unusable ? `${option.label} (in-clan already, or opened by another dot)` : option.label}
                                            disabled={unusable}
                                        />
                                    )
                                })}
                            </Stack>
                        </Radio.Group>
                        {character !== undefined && loresheet.id === "low-clan" && dot.dot === 4 && staleTradeChoice(character) ? (
                            <Text data-testid="ls-trade-pick-stale" style={{ fontFamily: FONT_UI, fontSize: "0.72rem", marginLeft: 12, color: C_WARN }}>
                                {effect.options[picked ?? -1]?.label ?? "Your saved choice"} no longer qualifies, so no Discipline gets the in-clan price. Choose another.
                            </Text>
                        ) : null}
                        {typeof picked === "number" && effect.options[picked] && (
                            <div style={{ marginLeft: 12 }}>{renderEffects(effect.options[picked].effects, `${path}/${picked}`)}</div>
                        )}
                    </div>
                )
            }
            if (effect.kind === "specialty" && !effect.name) {
                return (
                    <div key={key}>
                        {line}
                        <TextInput
                            size="xs"
                            ml={12}
                            mt={4}
                            w={240}
                            placeholder={`Name your ${effect.skill} specialty`}
                            value={choice?.specialty ?? ""}
                            onChange={(event) => setChoice(key, { specialty: event.currentTarget.value })}
                        />
                    </div>
                )
            }
            return line
        })

    return (
        <div style={{ padding: "0 18px 10px 52px" }} data-testid={`ls-effects-${loresheet.id}-${dot.dot}`}>
            {badge && (
                <Text style={{ fontFamily: FONT_UI, fontSize: "0.66rem", letterSpacing: "0.08em", textTransform: "uppercase", color: status === "banned" ? C_WARN : C_GOLD }}>
                    {badge}
                </Text>
            )}
            {dot.houseRule && (
                <Text style={{ fontFamily: FONT_BODY, fontSize: "0.82rem", fontStyle: "italic", color: C_GOLD }}>
                    House rule: {dot.houseRule}
                </Text>
            )}
            {status !== "banned" && renderEffects(effects, "")}
        </div>
    )
}

export default LoresheetDotEffects

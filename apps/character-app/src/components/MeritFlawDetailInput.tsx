import { Select, TextInput } from "@mantine/core"
import {
    capDetail,
    cleanTextDetail,
    detailChoices,
    needsTextDetail,
    textDetailPrompt
} from "~/data/MeritFlawDetail"

type Props = {
    /** The merit or flaw the detail belongs to. */
    name: string
    value: string | undefined
    onChange: (value: string) => void
    "data-testid"?: string
    /** Shown above the field (the Predator Type step labels its boxes). */
    label?: string
    /** Text shown under the field when a required detail is empty. */
    requiredMessage?: string | null
    size?: "xs" | "sm"
    mt?: number
}

/**
 * The box that asks for a merit or flaw's detail (#482, #538): a list to pick a
 * clan or Discipline from for Inherited Bane, Baneful Blood, Clan Curse and
 * Discipline Affinity, free text for the rest. A saved value that is not on the
 * list (free text an older draft holds) stays selectable, so it keeps loading
 * and showing until the player picks again.
 */
const MeritFlawDetailInput = ({
    name,
    value,
    onChange,
    label,
    requiredMessage = "Required: answer this to continue",
    size = "xs",
    mt,
    ...rest
}: Props) => {
    const prompt = textDetailPrompt(name)
    const required = needsTextDetail(name)
    const error = required && requiredMessage && !cleanTextDetail(value) ? requiredMessage : undefined
    const choices = detailChoices(name)
    const testId = rest["data-testid"]

    if (choices) {
        const legacy = value && !choices.includes(value) ? [value] : []
        return (
            <Select
                data-testid={testId}
                aria-label={`${name}: ${prompt || "pick one"}`}
                label={label}
                placeholder={prompt || "Pick one"}
                data={[...legacy, ...choices]}
                value={value || null}
                // A required detail cannot be cleared back to nothing.
                clearable={!required}
                error={error}
                onChange={(picked) => onChange(picked ?? "")}
                searchable
                size={size}
                mt={mt}
                comboboxProps={{ withinPortal: true }}
            />
        )
    }

    return (
        <TextInput
            data-testid={testId}
            aria-label={`${name}: ${prompt}`}
            label={label}
            placeholder={prompt}
            value={value ?? ""}
            error={error}
            onChange={(e) => onChange(capDetail(e.currentTarget.value))}
            // Trimmed once the player leaves the field, not while typing.
            onBlur={(e) => {
                const trimmed = e.currentTarget.value.trim()
                if (trimmed !== (value ?? "")) onChange(trimmed)
            }}
            size={size}
            mt={mt}
        />
    )
}

export default MeritFlawDetailInput

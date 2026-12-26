import { Select } from "@mantine/core"
import MeritFlawDetailInput from "~/components/MeritFlawDetailInput"
import { asksDetail, disciplineDetailOptions, needsDisciplineDetail } from "~/data/MeritFlawDetail"

type Props = {
    name: string
    value: string | undefined
    onChange: (detail: string) => void
}

/** Whether staff get a control for this merit or flaw's detail (#531). */
export const staffCanSetDetail = (name: string): boolean => needsDisciplineDetail(name) || asksDetail(name)

/**
 * The staff draft editor's control for a merit or flaw's detail (#531). Ingrained
 * Discipline offers every known Discipline, not only the eligible ones the
 * player's picker lists: staff may waive the clan-Discipline limit (the review
 * page still warns, and asks for consent). Every other item uses the player's
 * own input (MeritFlawDetailInput).
 */
const StaffDetailEditor = ({ name, value, onChange }: Props) => {
    if (needsDisciplineDetail(name)) {
        const all = disciplineDetailOptions()
        return (
            <Select
                data-testid={`staff-detail-${name}`}
                aria-label={`Discipline for ${name}`}
                placeholder="Pick a Discipline"
                data={all}
                value={value && all.includes(value) ? value : null}
                onChange={(picked) => onChange(picked ?? "")}
                searchable
                size="xs"
                mt="xs"
                comboboxProps={{ withinPortal: true }}
            />
        )
    }
    return (
        <MeritFlawDetailInput
            data-testid={`staff-detail-${name}`}
            name={name}
            value={value}
            onChange={onChange}
            mt={8}
        />
    )
}

export default StaffDetailEditor

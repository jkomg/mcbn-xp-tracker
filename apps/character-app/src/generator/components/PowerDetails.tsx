import { Text } from "@mantine/core"
import { Power } from "~/data/Disciplines"

/**
 * A power's full rules text, under its one-line summary, for the powers that
 * carry it (#479: those added from the ST team's review). Nothing for the
 * rest, whose cards stay as they were.
 */
const PowerDetails = ({ power }: { power: Power }) => {
    const description = power.description?.trim()
    if (!description) return null
    return (
        <Text
            data-testid={`power-details-${power.name}`}
            style={{
                fontFamily: "Inter, Segoe UI, sans-serif",
                fontSize: "0.74rem",
                color: "rgba(220, 210, 205, 0.6)",
                lineHeight: 1.45,
                marginTop: 4,
                marginBottom: 6,
            }}
        >
            {power.dicePool ? <><b>Pool:</b> {power.dicePool}. </> : null}
            {description}
        </Text>
    )
}

export default PowerDetails

import { Box, Text } from "@mantine/core"
import { predatorHunting } from "~/data/PredatorHunting"
import { PredatorTypeName } from "~/data/NameSchemas"
import { RAW_GREY, rgba } from "~/theme/colors"

type PredatorHuntingInfoProps = {
    predatorTypeName: PredatorTypeName
    testId: string
}

const textStyle = {
    fontFamily: "Inter, Segoe UI, sans-serif",
    fontSize: "0.78rem",
    lineHeight: 1.4,
    overflowWrap: "anywhere" as const
}

const PredatorHuntingInfo = ({ predatorTypeName, testId }: PredatorHuntingInfoProps) => {
    const hunting = predatorHunting[predatorTypeName]
    if (!hunting) return null

    return (
        <Box data-testid={testId}>
            {hunting.pools.map(({ formula, when }) => (
                <Text key={formula} style={{ ...textStyle, color: rgba(RAW_GREY, 0.75) }}>
                    <Text span inherit fw={600} c="rgba(244, 236, 232, 0.92)">
                        {formula}
                    </Text>
                    {when && ` ${when}`}
                </Text>
            ))}
            {hunting.note && (
                <Text style={{ ...textStyle, color: rgba(RAW_GREY, 0.75) }}>{hunting.note}</Text>
            )}
            <Text style={{ ...textStyle, fontSize: "0.7rem", color: rgba(RAW_GREY, 0.6) }}>
                {hunting.source}
            </Text>
        </Box>
    )
}

export default PredatorHuntingInfo

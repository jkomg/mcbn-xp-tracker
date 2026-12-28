import { Box, Group, Stack, Text, useMantineTheme, ActionIcon, Tooltip, Badge } from "@mantine/core"
import { motion } from "framer-motion"
import { IconRefresh } from "@tabler/icons-react"
import successIcon from "~/resources/diceResults/success.svg"
import criticalIcon from "~/resources/diceResults/critical.svg"
import bloodSuccessIcon from "~/resources/diceResults/blood-success.svg"
import bloodCriticalIcon from "~/resources/diceResults/blood-critical.svg"
import bestialFailureIcon from "~/resources/diceResults/bestial-failure.svg"

type SuccessResult = {
    type: "success" | "critical" | "blood-success" | "blood-critical" | "bestial-failure"
    value: number
}

type SuccessResultsProps = {
    results: SuccessResult[]
    totalSuccesses: number
    /** Optional outcome label and difficulty line (see describeRollOutcome). */
    outcome?: { label: string | null; detail: string | null }
    primaryColor: string
    onReroll?: () => void
    canReroll?: boolean
    selectedDiceCount?: number
    rerollableDiceCount?: number
    isMobile?: boolean
}

const SuccessResults = ({
    results,
    totalSuccesses,
    outcome,
    primaryColor,
    onReroll,
    canReroll = false,
    selectedDiceCount = 0,
    rerollableDiceCount = 0,
    isMobile = false
}: SuccessResultsProps) => {
    const theme = useMantineTheme()
    const colorValue = theme.colors[primaryColor]?.[6] || theme.colors.grape[6]

    const rerollTooltip = isMobile
        ? rerollableDiceCount > 0
            ? `Reroll the ${rerollableDiceCount} lowest failed ${rerollableDiceCount === 1 ? "die" : "dice"} (1 willpower, up to 3)`
            : "No dice to reroll"
        : selectedDiceCount > 0
          ? `Reroll ${selectedDiceCount} dice (1 willpower)`
          : "Select up to 3 non-blood dice to reroll (1 willpower)"

    return (
        <motion.div
            initial={{ opacity: 0, y: 20, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -20, scale: 0.95 }}
            transition={{
                type: "spring",
                stiffness: 300,
                damping: 25,
                duration: 0.5
            }}
            style={{ flexShrink: 0 }}
        >
            {/*
              * Layout rule (#430): the summary (total, outcome, difficulty) comes
              * first and is plain flow, so it can never be clipped or pushed out
              * of view by the icons. Only the icon grid below it scrolls.
              */}
            <Box
                data-testid="success-results-box"
                style={{
                    border: `1px solid ${colorValue}`,
                    borderRadius: "8px",
                    padding: "0.75rem 1rem",
                    backgroundColor: "rgba(255, 255, 255, 0.1)"
                }}
            >
                <Stack gap="xs">
                    <Group justify="space-between" align="flex-start" wrap="nowrap">
                        <Stack gap={2} style={{ flex: 1, minWidth: 0 }} data-testid="success-results-summary">
                            <Text fw={700} fz="lg" c={primaryColor}>
                                Total Successes: {totalSuccesses}
                                {outcome?.label ? ` · ${outcome.label}` : ""}
                            </Text>
                            {outcome?.detail ? (
                                <Text fz="sm" c="dimmed">
                                    {outcome.detail}
                                </Text>
                            ) : null}
                        </Stack>
                        {onReroll ? (
                            <Group gap="xs" wrap="nowrap">
                                {isMobile ? (
                                    rerollableDiceCount > 0 ? (
                                        <Badge size="sm" variant="filled" color={primaryColor}>
                                            {rerollableDiceCount} WP rerollable
                                        </Badge>
                                    ) : null
                                ) : selectedDiceCount > 0 ? (
                                    <Badge size="sm" variant="filled" color={primaryColor}>
                                        {selectedDiceCount}/3
                                    </Badge>
                                ) : null}
                                <Tooltip label={rerollTooltip} zIndex={2100}>
                                    <ActionIcon
                                        color={primaryColor}
                                        variant={canReroll ? "filled" : "outline"}
                                        onClick={onReroll}
                                        disabled={!canReroll}
                                        size="sm"
                                    >
                                        <IconRefresh size={16} />
                                    </ActionIcon>
                                </Tooltip>
                            </Group>
                        ) : null}
                    </Group>
                    {results.length > 0 ? (
                        <Group
                            gap="xs"
                            wrap="wrap"
                            data-testid="success-results-icons"
                            style={{ maxHeight: "min(132px, 20vh)", overflowY: "auto" }}
                        >
                            {results.map((result, index) => {
                                let iconSrc: string
                                switch (result.type) {
                                    case "success":
                                        iconSrc = successIcon
                                        break
                                    case "critical":
                                        iconSrc = criticalIcon
                                        break
                                    case "blood-success":
                                        iconSrc = bloodSuccessIcon
                                        break
                                    case "blood-critical":
                                        iconSrc = bloodCriticalIcon
                                        break
                                    case "bestial-failure":
                                        iconSrc = bestialFailureIcon
                                        break
                                }
                                return (
                                    <motion.img
                                        key={index}
                                        src={iconSrc}
                                        alt={result.type}
                                        style={{ width: "40px", height: "40px" }}
                                        initial={{ opacity: 0, scale: 0, rotate: -180 }}
                                        animate={{ opacity: 1, scale: 1, rotate: 0 }}
                                        transition={{
                                            type: "spring",
                                            stiffness: 400,
                                            damping: 20,
                                            delay: index * 0.05
                                        }}
                                    />
                                )
                            })}
                        </Group>
                    ) : (
                        <Text c="dimmed">No successes</Text>
                    )}
                </Stack>
            </Box>
        </motion.div>
    )
}

export default SuccessResults

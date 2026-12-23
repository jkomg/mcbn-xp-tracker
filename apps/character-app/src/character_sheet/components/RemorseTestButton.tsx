import { ActionIcon, Tooltip } from "@mantine/core"
import { notifications } from "@mantine/notifications"
import { IconHeartHandshake } from "@tabler/icons-react"
import { motion } from "framer-motion"
import { useState } from "react"
import posthog from "posthog-js"
import { Character } from "~/data/Character"
import { useSessionChat } from "~/hooks/useSessionChat"
import { getAutoShareDiceRolls } from "~/utils/chatSettings"
import { vtmRed } from "../utils/style"
import {
    isRemorseTestDisabled,
    remorseDiceCount,
    resolveRemorseTest,
    rollD10
} from "./diceRollModal/diceRollLogic"

type RemorseTestButtonProps = {
    character?: Character
    setCharacter?: (character: Character) => void
    primaryColor: string
    size?: "sm" | "md" | "lg" | "xl"
    iconSize?: number
    tooltipZIndex?: number
    onRemorseTest?: (rolls: number[], successes: number, passed: boolean) => void
}

const RemorseTestButton = ({
    character,
    setCharacter,
    primaryColor,
    size = "sm",
    iconSize = 16,
    tooltipZIndex,
    onRemorseTest
}: RemorseTestButtonProps) => {
    const [animationKey, setAnimationKey] = useState(0)
    const [isSuccess, setIsSuccess] = useState(true)
    const { sendRemorseCheck, sessionId, connectionStatus } = useSessionChat()

    const handleRemorseTest = () => {
        if (!character || !setCharacter) return

        const humanityStains = character.ephemeral?.humanityStains ?? 0
        const diceCount = remorseDiceCount(character.humanity, humanityStains)

        const rolls: number[] = []
        for (let i = 0; i < diceCount; i++) {
            rolls.push(rollD10())
        }

        const { successes, passed, newHumanity, newStains } = resolveRemorseTest(
            character.humanity,
            rolls
        )
        setIsSuccess(passed)
        setAnimationKey((prev) => prev + 1)

        const newHumanityStains = newStains

        setCharacter({
            ...character,
            humanity: newHumanity,
            ephemeral: {
                ...character.ephemeral,
                humanityStains: newHumanityStains
            }
        })

        const rollsText = rolls.join(", ")
        let message = `Remorse Test: [${rollsText}] - ${successes} ${successes === 1 ? "success" : "successes"}`

        if (!passed) {
            message += ". Humanity decreased to " + newHumanity
        } else {
            message += ". Stains cleared."
        }

        notifications.show({
            message,
            color: passed ? primaryColor : "red"
        })

        const autoShareDiceRolls = getAutoShareDiceRolls()
        if (autoShareDiceRolls && connectionStatus === "connected" && sessionId) {
            const characterName = character?.name ?? undefined
            sendRemorseCheck(rolls, successes, passed, newHumanity, characterName)
        }

        try {
            posthog.capture("remorse-test", {
                rolls,
                successes,
                passed,
                humanity_before: character.humanity,
                humanity_after: newHumanity,
                stains_before: humanityStains,
                stains_after: newHumanityStains
            })
        } catch (error) {
            console.warn("PostHog remorse-test tracking failed:", error)
        }

        onRemorseTest?.(rolls, successes, passed)
    }

    if (!character || !setCharacter) {
        return null
    }

    const humanityStains = character.ephemeral?.humanityStains ?? 0
    const diceCount = remorseDiceCount(character.humanity, humanityStains)
    const isDisabled = isRemorseTestDisabled(character.humanity, humanityStains)

    return (
        <Tooltip
            label={
                isDisabled
                    ? "No stains to test"
                    : `Roll remorse test (${diceCount} ${diceCount === 1 ? "die" : "dice"})`
            }
            zIndex={tooltipZIndex}
        >
            <ActionIcon
                size={size}
                variant="subtle"
                onClick={handleRemorseTest}
                color={vtmRed}
                disabled={isDisabled}
            >
                <motion.div
                    key={animationKey}
                    animate={
                        isSuccess
                            ? {
                                  rotate: [0, -6, 6, -3, 3, 0],
                                  y: [0, 2, -2, 0]
                              }
                            : {
                                  x: [0, -2, 2, -2, 2, 0],
                                  rotate: [0, -8, 8, 0]
                              }
                    }
                    transition={{
                        duration: 0.6,
                        ease: "easeInOut"
                    }}
                    style={{ display: "inline-block" }}
                >
                    <IconHeartHandshake size={iconSize} />
                </motion.div>
            </ActionIcon>
        </Tooltip>
    )
}

export default RemorseTestButton

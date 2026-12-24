import { Box, Grid, Group, List, Stack, Text, Title } from "@mantine/core"
import Tally from "../../components/Tally"
import { GrantedMeritFlaw } from "../../data/loresheetGrants"
import { nameWithDetail } from "../../data/MeritFlawDetail"

export type MeritsAndFlawsProps = {
    backgrounds: GrantedMeritFlaw[]
    merits: GrantedMeritFlaw[]
    flaws: GrantedMeritFlaw[]
}

/**
 * One sidebar row: the full name and its dots, and for a loresheet grant the
 * sheet and dot it came from, so a granted Allies reads apart from the one
 * the player bought.
 */
const Row = ({ item, color, textStyle }: { item: GrantedMeritFlaw; color: string; textStyle: React.CSSProperties }) => (
    <List.Item>
        <Group gap={6} wrap="nowrap" align="center">
            <Text c={color} style={{ ...textStyle, flex: 1, minWidth: 0 }} title={item.name}>
                {nameWithDetail(item)}:
            </Text>
            <Box style={{ ...textStyle, flexShrink: 0 }}>
                <Tally n={item.level} style={{ color: `var(--mantine-color-${color}-6)` }} />
            </Box>
        </Group>
        {item.source ? (
            <Text size="xs" c="dimmed" data-testid="sidebar-grant-source">
                From {item.source}
            </Text>
        ) : null}
    </List.Item>
)

const MeritsAndFlawsDisplay = ({ backgrounds, merits, flaws }: MeritsAndFlawsProps) => {
    const textStyle: React.CSSProperties = {
        fontFamily: "Courier New"
    }

    return (
        <Stack>
            <Title order={2}>Advantages & Flaws</Title>
            <Grid>
                {backgrounds.length > 0 ? (
                    <Grid.Col span={12}>
                        <Title order={4} mb={4}>Backgrounds</Title>
                        <List>
                            {backgrounds.map((bg, i) => (
                                <Row key={`${bg.name}-${i}`} item={bg} color="blue" textStyle={textStyle} />
                            ))}
                        </List>
                    </Grid.Col>
                ) : null}
                <Grid.Col span={6}>
                    <List>
                        {merits.map((merit, i) => (
                            <Row key={`${merit.name}-${i}`} item={merit} color="green" textStyle={textStyle} />
                        ))}
                    </List>
                </Grid.Col>

                <Grid.Col span={6}>
                    <List>
                        {flaws.map((flaw, i) => (
                            <Row key={`${flaw.name}-${i}`} item={flaw} color="red" textStyle={textStyle} />
                        ))}
                    </List>
                </Grid.Col>
            </Grid>
        </Stack>
    )
}

export default MeritsAndFlawsDisplay

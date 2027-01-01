import {
    Box,
    Grid,
    Group,
    Paper,
    Stack,
    Text,
    Title,
    Badge,
    useMantineTheme,
    Center,
    ActionIcon,
    Modal,
    Button,
    Divider,
    Tooltip
} from "@mantine/core"
import { useState, useMemo } from "react"
import { SheetOptions } from "../CharacterSheet"
import { bgAlpha, hexToRgba } from "../utils/style"
import MeritFlawSelectModal from "../components/MeritFlawSelectModal"
import { MeritFlaw } from "~/data/Character"
import { IconPlus, IconX } from "@tabler/icons-react"
import { PredatorTypes } from "~/data/PredatorType"
import { loresheetGrantLists, supersededByGrants } from "~/data/loresheetGrants"
import { ownerNote } from "~/data/backgroundOwners"
import { nameWithDetail } from "~/data/MeritFlawDetail"
import StaffDetailEditor, { staffCanSetDetail } from "../components/StaffDetailEditor"

type MeritsAndFlawsProps = {
    options: SheetOptions
}

const MeritsAndFlaws = ({ options }: MeritsAndFlawsProps) => {
    const { character, primaryColor, mode, setCharacter, canEditDetails } = options
    const theme = useMantineTheme()
    const paperBg = hexToRgba(theme.colors.dark[7], bgAlpha)
    const [meritModalOpened, setMeritModalOpened] = useState(false)
    const [flawModalOpened, setFlawModalOpened] = useState(false)
    const [itemToDelete, setItemToDelete] = useState<{
        type: "merit" | "flaw"
        item: MeritFlaw
    } | null>(null)
    const isEditable = mode === "xp" || mode === "free"
    const isFreeMode = mode === "free"

    // TODOdin: Make a hook that gets you all merits and flaws
    // TODOdin: Make descriptions of merits and flaws editable
    const predatorTypeMerits = useMemo(() => {
        if (!character.predatorType?.name) return []
        const predatorType =
            PredatorTypes[character.predatorType.name as keyof typeof PredatorTypes]
        if (!predatorType) return []
        return predatorType.meritsAndFlaws.filter((mf) => mf.type === "merit")
    }, [character.predatorType?.name])

    const predatorTypeFlaws = useMemo(() => {
        if (!character.predatorType?.name) return []
        const predatorType =
            PredatorTypes[character.predatorType.name as keyof typeof PredatorTypes]
        if (!predatorType) return []
        return predatorType.meritsAndFlaws.filter((mf) => mf.type === "flaw")
    }, [character.predatorType?.name])

    // TODOdin: picked merits and flaws are already added to character.merits and flaws;
    // consider whether we want to change that (I'm thinking probably yes)
    // const pickedPredatorTypeMerits = useMemo(() => {
    //     if (!character.predatorType?.pickedMeritsAndFlaws) return []
    //     return character.predatorType.pickedMeritsAndFlaws.filter((mf) => mf.type === "merit")
    // }, [character.predatorType?.pickedMeritsAndFlaws])

    // const pickedPredatorTypeFlaws = useMemo(() => {
    //     if (!character.predatorType?.pickedMeritsAndFlaws) return []
    //     return character.predatorType.pickedMeritsAndFlaws.filter((mf) => mf.type === "flaw")
    // }, [character.predatorType?.pickedMeritsAndFlaws])

    // Backgrounds, merits and flaws the character's loresheet dots grant.
    const granted = useMemo(
        () => loresheetGrantLists(character),
        [character.merits, character.loresheet_purchases, character.loresheet_choices]
    )

    // What the player picked at the predator type (a Folkloric Block, with its
    // answer) is kept under predatorType, not in merits/flaws (#482). A pick the
    // sheet also holds under its own name (merits, or backgrounds once raised
    // with Starting XP) is not listed twice, and the sheet's entry is kept.
    const pickedPredatorMerits = useMemo(
        () =>
            (character.predatorType?.pickedMeritsAndFlaws ?? []).filter(
                (mf) =>
                    mf.type === "merit" &&
                    ![...character.merits, ...(character.backgrounds ?? [])].some((m) => m.name === mf.name)
            ),
        [character.predatorType?.pickedMeritsAndFlaws, character.merits, character.backgrounds]
    )
    const pickedPredatorFlaws = useMemo(
        () =>
            (character.predatorType?.pickedMeritsAndFlaws ?? []).filter(
                (mf) => mf.type === "flaw" && !character.flaws.some((f) => f.name === mf.name)
            ),
        [character.predatorType?.pickedMeritsAndFlaws, character.flaws]
    )

    // Combine regular merits with predator type merits (both automatic and picked)
    const allMerits = useMemo(() => {
        const replaced = supersededByGrants([...character.merits, ...granted.merits])
        const regularMerits = character.merits.filter((merit) => !replaced.has(merit.name)).map((merit) => ({
            merit,
            isFromPredatorType: false,
            addedBy: undefined as string | undefined
        }))
        const autoMerits = [...predatorTypeMerits, ...pickedPredatorMerits].filter((merit) => !replaced.has(merit.name)).map((merit) => ({ merit, isFromPredatorType: true, addedBy: undefined as string | undefined }))
        // Loresheet grants stay out of character.merits (#479); shown read-only.
        const loresheetMerits = granted.merits.map((merit) => ({ merit, isFromPredatorType: true, addedBy: merit.source }))
        return [...regularMerits, ...autoMerits, ...loresheetMerits]
    }, [character.merits, predatorTypeMerits, pickedPredatorMerits, granted])

    // Combine regular flaws with predator type flaws (both automatic and picked)
    const allFlaws = useMemo(() => {
        const regularFlaws = character.flaws.map((flaw) => ({ flaw, isFromPredatorType: false, addedBy: undefined as string | undefined }))
        const autoFlaws = [...predatorTypeFlaws, ...pickedPredatorFlaws].map((flaw) => ({ flaw, isFromPredatorType: true, addedBy: undefined as string | undefined }))
        const loresheetFlaws = granted.flaws.map((flaw) => ({ flaw, isFromPredatorType: true, addedBy: flaw.source }))
        return [...regularFlaws, ...autoFlaws, ...loresheetFlaws]
    }, [character.flaws, predatorTypeFlaws, pickedPredatorFlaws, granted])

    const allBackgrounds = [...(character.backgrounds ?? []), ...granted.backgrounds]
    // What an Ally, Retainer or Mawla provides: not the character's own.
    const provided = character.attached_backgrounds ?? []
    // What an entry belongs to shows only while the sheet still holds it (#264).
    const belongsTo = (item: MeritFlaw) => {
        const note = ownerNote(character, item)
        return note ? (
            <Text span size="xs" c="dimmed" ml={6} data-testid="owner-note">
                {note}
            </Text>
        ) : null
    }

    if (
        allMerits.length === 0 &&
        allFlaws.length === 0 &&
        allBackgrounds.length === 0 &&
        provided.length === 0 &&
        predatorTypeMerits.length === 0 &&
        predatorTypeFlaws.length === 0 &&
        !isEditable
    ) {
        return null
    }

    // Staff set a detail on an entry the sheet itself holds: its own merits, flaws and
    // backgrounds, or what the player picked at the predator type (#531). Loresheet
    // grants and what a predator type gives outright name their own subject.
    const holdsEntry = (item: MeritFlaw) =>
        !!character.predatorType?.pickedMeritsAndFlaws?.includes(item) ||
        [character.merits, character.backgrounds ?? [], character.flaws].some((l) => l.includes(item))
    const setDetail = (item: MeritFlaw, detail: string) => {
        const { detail: _was, ...bare } = item
        const next: MeritFlaw = detail ? { ...bare, detail } : bare
        const swap = (list: MeritFlaw[] | undefined) => list?.map((m) => (m === item ? next : m))
        const picks = character.predatorType?.pickedMeritsAndFlaws
        if (picks?.includes(item)) {
            setCharacter({
                ...character,
                predatorType: { ...character.predatorType, pickedMeritsAndFlaws: swap(picks) ?? picks }
            })
            return
        }
        if (!holdsEntry(item)) return
        // A merit bought with Starting XP keeps the detail on its purchase too, and the
        // server wants the two equal. Only the detail fields change (no replay, which
        // would rebuild ratings staff adjusted by hand), clearing included.
        const withDetail = <T extends { detail?: string }>(x: T): T => {
            const { detail: _old, ...rest } = x
            return (detail ? { ...rest, detail } : rest) as T
        }
        setCharacter({
            ...character,
            merits: swap(character.merits) ?? [],
            flaws: swap(character.flaws) ?? [],
            ...(character.backgrounds ? { backgrounds: swap(character.backgrounds) } : {}),
            ...(character.cc_xp_purchases
                ? {
                      cc_xp_purchases: character.cc_xp_purchases.map((p) =>
                          p.name === item.name &&
                          (p.kind === "merit" || p.kind === "background") &&
                          // Only a purchase that carried the entry's old detail follows it;
                          // one bought for something else keeps its own.
                          (p.detail ?? "") === (item.detail ?? "")
                              ? withDetail(p)
                              : p
                      )
                  }
                : {})
        })
    }
    const staffDetailEditor = (item: MeritFlaw) =>
        canEditDetails && holdsEntry(item) && staffCanSetDetail(item.name) ? (
            <StaffDetailEditor name={item.name} value={item.detail} onChange={(d) => setDetail(item, d)} />
        ) : null

    const handleDeleteMerit = (merit: MeritFlaw) => {
        setItemToDelete({ type: "merit", item: merit })
    }

    const handleDeleteFlaw = (flaw: MeritFlaw) => {
        setItemToDelete({ type: "flaw", item: flaw })
    }

    const confirmDelete = () => {
        if (!itemToDelete) return

        if (itemToDelete.type === "merit") {
            setCharacter({
                ...character,
                merits: character.merits.filter((m) => m !== itemToDelete.item)
            })
        } else {
            setCharacter({
                ...character,
                flaws: character.flaws.filter((f) => f !== itemToDelete.item)
            })
        }

        setItemToDelete(null)
    }

    return (
        <>
            <Box>
                <Title order={2} mb="md" c={primaryColor}>
                    Advantages & Flaws
                </Title>
                <Grid>
                    {allBackgrounds.length > 0 ? (
                        <Grid.Col span={{ base: 12, md: 4 }}>
                            <Title order={4} mb="sm">
                                Backgrounds
                            </Title>
                            <Stack gap="xs">
                                {allBackgrounds.map((bg, index) => (
                                    <Paper
                                        key={index}
                                        p="sm"
                                        withBorder
                                        style={{ backgroundColor: paperBg }}
                                    >
                                        <Group justify="space-between">
                                            <Text fw={700}>
                                                {nameWithDetail(bg)}
                                                {belongsTo(bg)}
                                            </Text>
                                            <Badge color={primaryColor} circle>{bg.level}</Badge>
                                        </Group>
                                        {staffDetailEditor(bg)}
                                        {bg.summary ? (
                                            <Text size="sm" c="dimmed" mt="xs">
                                                {bg.summary.charAt(0).toUpperCase() + bg.summary.slice(1)}
                                            </Text>
                                        ) : null}
                                    </Paper>
                                ))}
                            </Stack>
                        </Grid.Col>
                    ) : null}
                    {provided.length > 0 ? (
                        <Grid.Col span={12} data-testid="provided-backgrounds-sheet">
                            <Title order={4} mb={4}>
                                Provided by Others
                            </Title>
                            <Text size="sm" c="dimmed" mb="sm">
                                Not this character's own. They come with an Ally, Retainer or Mawla.
                            </Text>
                            <Stack gap="xs">
                                {provided.map((item, index) => (
                                    <Paper key={index} p="sm" withBorder style={{ backgroundColor: paperBg }}>
                                        <Group justify="space-between">
                                            <Text fw={700}>
                                                {item.name}
                                                {belongsTo(item)}
                                            </Text>
                                            <Badge color={primaryColor} circle>{item.level}</Badge>
                                        </Group>
                                    </Paper>
                                ))}
                            </Stack>
                        </Grid.Col>
                    ) : null}
                    {allMerits.length > 0 || isEditable ? (
                        <Grid.Col span={{ base: 12, md: allBackgrounds.length > 0 ? 4 : 6 }}>
                            <Title order={4} mb="sm">
                                Merits
                            </Title>
                            <Stack gap="xs">
                                {allMerits.map(({ merit, isFromPredatorType, addedBy }, index) => {
                                    const meritPaper = (
                                        <Paper
                                            key={index}
                                            p="sm"
                                            withBorder
                                            style={{
                                                backgroundColor: paperBg,
                                                position: "relative"
                                            }}
                                        >
                                            {isFreeMode && !isFromPredatorType ? (
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="red"
                                                    onClick={() => handleDeleteMerit(merit)}
                                                    style={{
                                                        position: "absolute",
                                                        top: "8px",
                                                        right: "8px"
                                                    }}
                                                >
                                                    <IconX size={16} />
                                                </ActionIcon>
                                            ) : null}
                                            <Group
                                                justify={
                                                    isFreeMode ? "flex-start" : "space-between"
                                                }
                                            >
                                                <Text
                                                    fw={700}
                                                    style={{
                                                        paddingRight: isFreeMode ? "60px" : "0"
                                                    }}
                                                >
                                                    {nameWithDetail(merit)}
                                                    {belongsTo(merit)}
                                                </Text>
                                                {!isFreeMode ? (
                                                    <Badge color={primaryColor} circle>
                                                        {merit.level}
                                                    </Badge>
                                                ) : null}
                                            </Group>
                                            {isFreeMode ? (
                                                <Badge
                                                    color={primaryColor}
                                                    circle
                                                    style={{
                                                        position: "absolute",
                                                        top: "8px",
                                                        right: "40px"
                                                    }}
                                                >
                                                    {merit.level}
                                                </Badge>
                                            ) : null}
                                            {staffDetailEditor(merit)}
                                            {merit.summary ? (
                                                <Text size="sm" c="dimmed" mt="xs">
                                                    {merit.summary.charAt(0).toUpperCase() +
                                                        merit.summary.slice(1)}
                                                </Text>
                                            ) : null}
                                        </Paper>
                                    )

                                    if (isFromPredatorType) {
                                        return (
                                            <Tooltip
                                                key={index}
                                                label={addedBy ? `Added by loresheet: ${addedBy}` : "Added by predator type"}
                                                withArrow
                                            >
                                                <Box>{meritPaper}</Box>
                                            </Tooltip>
                                        )
                                    }

                                    return meritPaper
                                })}
                                {isEditable ? (
                                    <Paper
                                        p="md"
                                        withBorder
                                        style={{
                                            height: "100%",
                                            display: "flex",
                                            alignItems: "center",
                                            justifyContent: "center",
                                            backgroundColor: paperBg
                                        }}
                                    >
                                        <Center style={{ height: "100%" }}>
                                            <ActionIcon
                                                size="xl"
                                                variant="light"
                                                color={primaryColor}
                                                radius="xl"
                                                onClick={() => setMeritModalOpened(true)}
                                                style={{
                                                    display: "flex",
                                                    alignItems: "center",
                                                    justifyContent: "center"
                                                }}
                                            >
                                                <IconPlus size={24} />
                                            </ActionIcon>
                                        </Center>
                                    </Paper>
                                ) : null}
                            </Stack>
                        </Grid.Col>
                    ) : null}
                    {allFlaws.length > 0 || isEditable ? (
                        <Grid.Col span={{ base: 12, md: allBackgrounds.length > 0 ? 4 : 6 }}>
                            <Title order={4} mb="sm">
                                Flaws
                            </Title>
                            <Stack gap="xs">
                                {allFlaws.map(({ flaw, isFromPredatorType, addedBy }, index) => {
                                    const flawPaper = (
                                        <Paper
                                            key={index}
                                            p="sm"
                                            withBorder
                                            style={{
                                                backgroundColor: paperBg,
                                                position: "relative"
                                            }}
                                        >
                                            {isFreeMode && !isFromPredatorType ? (
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="red"
                                                    onClick={() => handleDeleteFlaw(flaw)}
                                                    style={{
                                                        position: "absolute",
                                                        top: "8px",
                                                        right: "8px"
                                                    }}
                                                >
                                                    <IconX size={16} />
                                                </ActionIcon>
                                            ) : null}
                                            <Group
                                                justify={
                                                    isFreeMode ? "flex-start" : "space-between"
                                                }
                                            >
                                                <Text
                                                    fw={700}
                                                    style={{
                                                        paddingRight: isFreeMode ? "60px" : "0"
                                                    }}
                                                >
                                                    {nameWithDetail(flaw)}
                                                    {belongsTo(flaw)}
                                                </Text>
                                                {!isFreeMode ? (
                                                    <Badge color="red" circle>
                                                        {flaw.level}
                                                    </Badge>
                                                ) : null}
                                            </Group>
                                            {isFreeMode ? (
                                                <Badge
                                                    color="red"
                                                    circle
                                                    style={{
                                                        position: "absolute",
                                                        top: "8px",
                                                        right: "40px"
                                                    }}
                                                >
                                                    {flaw.level}
                                                </Badge>
                                            ) : null}
                                            {staffDetailEditor(flaw)}
                                            {flaw.summary ? (
                                                <Text size="sm" c="dimmed" mt="xs">
                                                    {flaw.summary.charAt(0).toUpperCase() +
                                                        flaw.summary.slice(1)}
                                                </Text>
                                            ) : null}
                                        </Paper>
                                    )

                                    if (isFromPredatorType) {
                                        return (
                                            <Tooltip
                                                key={index}
                                                label={addedBy ? `Added by loresheet: ${addedBy}` : "Added by predator type"}
                                                withArrow
                                            >
                                                <Box>{flawPaper}</Box>
                                            </Tooltip>
                                        )
                                    }

                                    return flawPaper
                                })}
                                {isEditable ? (
                                    <Paper
                                        p="md"
                                        withBorder
                                        style={{
                                            height: "100%",
                                            display: "flex",
                                            alignItems: "center",
                                            justifyContent: "center",
                                            backgroundColor: paperBg
                                        }}
                                    >
                                        <Center style={{ height: "100%" }}>
                                            <ActionIcon
                                                size="xl"
                                                variant="light"
                                                color="red"
                                                radius="xl"
                                                onClick={() => setFlawModalOpened(true)}
                                                style={{
                                                    display: "flex",
                                                    alignItems: "center",
                                                    justifyContent: "center"
                                                }}
                                            >
                                                <IconPlus size={24} />
                                            </ActionIcon>
                                        </Center>
                                    </Paper>
                                ) : null}
                            </Stack>
                        </Grid.Col>
                    ) : null}
                </Grid>
            </Box>
            <MeritFlawSelectModal
                opened={meritModalOpened}
                onClose={() => setMeritModalOpened(false)}
                options={options}
                type="merit"
            />
            <MeritFlawSelectModal
                opened={flawModalOpened}
                onClose={() => setFlawModalOpened(false)}
                options={options}
                type="flaw"
            />
            <Modal
                opened={!!itemToDelete}
                onClose={() => {
                    setItemToDelete(null)
                }}
                title=""
                centered
                withCloseButton={false}
            >
                <Stack>
                    <Text fz="xl" ta="center">
                        Delete {itemToDelete?.type} &quot;{itemToDelete?.item.name}&quot;?
                    </Text>
                    <Divider my="sm" />
                    <Group justify="space-between">
                        <Button
                            color="yellow"
                            variant="subtle"
                            onClick={() => {
                                setItemToDelete(null)
                            }}
                        >
                            Cancel
                        </Button>
                        <Button color="red" onClick={confirmDelete}>
                            Delete
                        </Button>
                    </Group>
                </Stack>
            </Modal>
        </>
    )
}

export default MeritsAndFlaws

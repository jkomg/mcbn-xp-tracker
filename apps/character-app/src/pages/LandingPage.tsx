import AppTopbar from "~/components/AppTopbar"
import {
    Anchor,
    Box,
    Button,
    Card,
    Container,
    Grid,
    Group,
    List,
    Stack,
    Text,
    Title
} from "@mantine/core"
import { useDisclosure } from "@mantine/hooks"
import { notifications } from "@mantine/notifications"
import { IconSparkles } from "@tabler/icons-react"
import { Link, useNavigate } from "@tanstack/react-router"
import { motion } from "framer-motion"
import { useEffect, useRef, useState } from "react"
import AboutLegalModal from "~/components/AboutLegalModal"
import DarkPackAttribution from "~/components/DarkPackAttribution"
import StartNewCharacterModal from "~/components/StartNewCharacterModal"
import { CONTACT_LINKS, SITE_LINKS } from "~/constants/contactLinks"
import { getEmptyCharacter } from "~/data/Character"
import { useAuth } from "~/hooks/useAuth"
import { useCharacterLocalStorage } from "~/hooks/useCharacterLocalStorage"
import alley from "~/resources/backgrounds/thomas-le-KNQEvvCGoew-unsplash.jpg"
import { loadPage } from "~/utils/browserNavigation"
import { CC_DRAFT_ID_KEY, saveCharacterAsDraft } from "~/utils/ccDraftSave"
import "./LandingPage.css"

type FeatureCardProps = {
    title: string
    bullets: string[]
    primaryLabel: string
    onPrimaryClick: () => void
}

function FeatureCard({ title, bullets, primaryLabel, onPrimaryClick }: FeatureCardProps) {
    return (
        <Card radius="lg" p="xl" className="landing-page__feature-card">
            <Stack gap="xl" className="landing-page__feature-card-inner">
                <Box className="landing-page__feature-heading">
                    <Title order={3} size="h2" className="landing-page__card-title">
                        {title}
                    </Title>
                </Box>
                <Box className="landing-page__feature-bullets">
                    <List spacing="sm" className="landing-page__feature-list">
                        {bullets.map((bullet) => (
                            <List.Item key={bullet}>
                                <Text size="lg" className="landing-page__body">
                                    {bullet}
                                </Text>
                            </List.Item>
                        ))}
                    </List>
                </Box>
                <Group gap="lg" className="landing-page__feature-actions">
                    <Button
                        color="red"
                        variant="transparent"
                        className="landing-page__card-button"
                        onClick={onPrimaryClick}
                    >
                        {primaryLabel}
                    </Button>
                </Group>
            </Stack>
        </Card>
    )
}

// Flask serves the creator at /player/new. /create is a client-side alias that
// 404s on a reload, so the landing page never sends anyone there.
const CREATOR_PATH = "/player/new"
// The same fresh-draft entry My Characters uses: CreatorPage clears the
// browser's character and cc-draft-id when it mounts with ?new=1.
const NEW_CHARACTER_URL = `${CREATOR_PATH}?new=1`

export default function LandingPage() {
    const navigate = useNavigate()
    const { isAuthenticated, signIn } = useAuth()
    const [character] = useCharacterLocalStorage()
    const [aboutOpened, { open: openAbout, close: closeAbout }] = useDisclosure(false)
    const [
        startNewCharacterModalOpened,
        { open: openStartNewCharacterModal, close: closeStartNewCharacterModal }
    ] = useDisclosure(false)
    const [currentCharacterName, setCurrentCharacterName] = useState(character.name)
    const [isSavingCurrentCharacter, setIsSavingCurrentCharacter] = useState(false)
    const savingRef = useRef(false)
    const mountedRef = useRef(false)
    useEffect(() => {
        mountedRef.current = true
        return () => { mountedRef.current = false }
    }, [])
    const emptyCharacter = getEmptyCharacter()

    const isCurrentCharacterEmpty = () =>
        JSON.stringify({
            ...character,
            id: "",
            name: "",
            version: emptyCharacter.version,
            characterVersion: emptyCharacter.characterVersion
        }) === JSON.stringify(emptyCharacter)

    // The account area is the Flask player portal. The SPA's old /me page was
    // the upstream template's cloud account (sharing, profiles, its own
    // coteries) and had no backend here.
    const openPlayerPortal = () => {
        if (isAuthenticated) {
            loadPage(SITE_LINKS.playerPortal.href)
            return
        }

        signIn()
    }

    const continueCurrentCharacter = () => {
        if (savingRef.current) return
        closeStartNewCharacterModal()
        navigate({ to: CREATOR_PATH })
    }

    const openGenerator = () => {
        if (!isAuthenticated || isCurrentCharacterEmpty()) {
            navigate({ to: CREATOR_PATH })
            return
        }

        setCurrentCharacterName(character.name)
        openStartNewCharacterModal()
    }

    // Saves through the CC draft API and only then starts a new character, by
    // a full load of the fresh-draft entry. Nothing in the browser changes
    // unless the server acknowledged the save: on any failure the character
    // and its cc-draft-id stay exactly as they were. See saveCharacterAsDraft
    // for which stored drafts are updated, created or refused.
    const saveCurrentCharacterAndStartNew = async () => {
        if (savingRef.current) return
        const trimmedName = currentCharacterName.trim()

        if (!trimmedName) {
            notifications.show({
                title: "Name required",
                message: "Give the current character a name before saving it as a draft.",
                color: "red"
            })
            return
        }

        savingRef.current = true
        setIsSavingCurrentCharacter(true)

        let snapshot: { character: string | null; draftId: string | null }
        try {
            snapshot = {
                character: localStorage.getItem("character"),
                draftId: localStorage.getItem(CC_DRAFT_ID_KEY)
            }
            await saveCharacterAsDraft(character, trimmedName, snapshot.draftId ?? "")
        } catch (error) {
            if (!mountedRef.current) return
            savingRef.current = false
            notifications.show({
                title: "Character not saved",
                message:
                    error instanceof Error ? error.message : "Failed to save current character",
                color: "red"
            })
            setIsSavingCurrentCharacter(false)
            return
        }

        // Browser history can leave this page even while its dialog is locked.
        // An older request must never navigate away from the user's newer work.
        if (!mountedRef.current) return
        let unchanged = false
        try {
            unchanged = localStorage.getItem("character") === snapshot.character &&
                localStorage.getItem(CC_DRAFT_ID_KEY) === snapshot.draftId
        } catch {
            // The save succeeded, but storage can no longer confirm that the
            // current browser copy is still the snapshot that was saved.
        }
        if (!unchanged) {
            savingRef.current = false
            setIsSavingCurrentCharacter(false)
            closeStartNewCharacterModal()
            notifications.show({
                title: "Draft saved; current work kept",
                message: "The saved snapshot is in your drafts. Your browser copy changed or could not be checked, so it was not reset.",
                color: "yellow"
            })
            return
        }

        notifications.show({
            title: "Character saved",
            message: `"${trimmedName}" was saved to your drafts in the player portal.`,
            color: "green",
            autoClose: 3000
        })
        closeStartNewCharacterModal()
        loadPage(NEW_CHARACTER_URL)
    }

    return (
        <Box className="landing-page">
            <Box className="landing-page__nav">
                <AppTopbar />
            </Box>

            <Box className="landing-page__section landing-page__hero">
                <Box
                    className="landing-page__hero-bg"
                    style={{ backgroundImage: `url(${alley})` }}
                />
                <Container size="md" className="landing-page__hero-content">
                    <motion.div
                        initial={{ opacity: 0, y: 28 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.55, ease: "easeOut" }}
                    >
                        <Stack gap="lg" align="center">
                            <Text size="xs" className="landing-page__eyebrow">
                                Vampire: The Masquerade V5 — Nashville, TN
                            </Text>
                            <Title order={1} size="3.8rem" className="landing-page__title">
                                Music City by Night
                            </Title>
                            <div className="landing-page__divider" />
                            <Text size="2rem" maw={760} className="landing-page__lede">
                                Character creator
                            </Text>
                            <Text size="sm" maw={680} className="landing-page__kicker">
                                Build your character step by step and submit it for Storyteller
                                review. Approved characters, XP and coteries live in the player
                                portal.
                            </Text>
                            <Group gap="md" justify="center" className="landing-page__cta-group">
                                <Button
                                    size="lg"
                                    radius="md"
                                    px="xl"
                                    className="landing-page__primary-button"
                                    leftSection={<IconSparkles size={18} />}
                                    onClick={openGenerator}
                                >
                                    Embrace a new character
                                </Button>
                            </Group>
                            <Stack gap={4} mt="lg" align="center">
                                <Text size="sm" className="landing-page__hero-meta">
                                    Feedback, requests or questions? Email{" "}
                                    <Anchor
                                        href={CONTACT_LINKS.email.href}
                                        className="landing-page__hero-meta-link"
                                    >
                                        {CONTACT_LINKS.email.label}
                                    </Anchor>
                                </Text>
                                <Text size="sm" className="landing-page__hero-meta">
                                    All campaigns:{" "}
                                    <Anchor
                                        href={CONTACT_LINKS.community.href}
                                        className="landing-page__hero-meta-link"
                                    >
                                        {CONTACT_LINKS.community.label}
                                    </Anchor>
                                </Text>
                            </Stack>
                        </Stack>
                    </motion.div>
                </Container>
            </Box>

            <Box className="landing-page__section landing-page__grid-section">
                <Container size="lg">
                    <Stack gap="xl" mb="xl">
                        <Text size="xs" className="landing-page__small-label">
                            Continue the night
                        </Text>
                        <Title order={2} size="2.5rem" className="landing-page__section-title">
                            After you create a character
                        </Title>
                        <Text size="xl" maw={780} className="landing-page__body">
                            The creator is the first step. Storytellers review what you submit,
                            and approved characters are kept in the player portal.
                        </Text>
                    </Stack>

                    <Grid gutter="xl">
                        <Grid.Col span={{ base: 12, md: 4 }}>
                            <FeatureCard
                                title="Guided character creation"
                                bullets={[
                                    "Step-by-step creation for the chronicle",
                                    "Your draft saves automatically while you are signed in",
                                    "Submit it for Storyteller review when it is ready"
                                ]}
                                primaryLabel="Start creating"
                                onPrimaryClick={openGenerator}
                            />
                        </Grid.Col>
                        <Grid.Col span={{ base: 12, md: 4 }}>
                            <FeatureCard
                                title="Character sheet"
                                bullets={[
                                    "Look over the character kept in this browser",
                                    "Dice roller, including one-click rouse checks and remorse rolls",
                                    "Export to PDF, Foundry or Inconnu"
                                ]}
                                primaryLabel="Open sheet"
                                onPrimaryClick={() => navigate({ to: "/sheet" })}
                            />
                        </Grid.Col>
                        <Grid.Col span={{ base: 12, md: 4 }}>
                            <FeatureCard
                                title="Player portal"
                                bullets={[
                                    "Your drafts and approved characters",
                                    "Claim and spend XP",
                                    "Form and manage coteries"
                                ]}
                                primaryLabel={
                                    isAuthenticated ? "Open player portal" : "Sign in with Discord"
                                }
                                onPrimaryClick={openPlayerPortal}
                            />
                        </Grid.Col>
                    </Grid>
                </Container>
            </Box>

            <Box className="landing-page__section landing-page__explainers">
                <Container size="md">
                    <Card
                        id="sheet-explainer"
                        radius="lg"
                        p="xl"
                        mb="xl"
                        className="landing-page__explainer"
                    >
                        <Stack gap="md" className="landing-page__explainer-inner">
                            <Text size="xs" className="landing-page__small-label">
                                Character sheet
                            </Text>
                            <Title order={2} size="2.15rem" className="landing-page__section-title">
                                Move from creation into play
                            </Title>
                            <Text size="xl" className="landing-page__body">
                                The sheet shows the character kept in this browser. Open it to
                                review stats, Disciplines and merits, roll dice, or export the
                                character.
                            </Text>
                            <Text size="lg" className="landing-page__body">
                                It is a companion, not the record: changes made there stay in this
                                browser. Approved characters, XP and spends are kept in the player
                                portal.
                            </Text>
                            <Group gap="lg" mt="xs">
                                <Anchor
                                    component={Link}
                                    to="/sheet"
                                    underline="never"
                                    className="landing-page__link"
                                >
                                    Open the sheet
                                </Anchor>
                            </Group>
                        </Stack>
                    </Card>

                    <Card
                        id="account-explainer"
                        radius="lg"
                        p="xl"
                        className="landing-page__explainer"
                        style={{
                            backgroundImage: `linear-gradient(180deg, rgba(35, 27, 27, 0.9), rgba(12, 10, 10, 0.96)), url(${alley})`,
                            backgroundSize: "cover"
                        }}
                    >
                        <Stack gap="md" className="landing-page__explainer-inner">
                            <Text size="xs" className="landing-page__small-label">
                                Player portal
                            </Text>
                            <Title order={2} size="2.15rem" className="landing-page__section-title">
                                Your characters, XP and coteries
                            </Title>
                            <Text size="xl" className="landing-page__body">
                                Sign in with Discord to open the player portal. Your drafts and
                                approved characters are listed there, along with XP claims and
                                spends. Coteries are formed and managed there too.
                            </Text>
                            <Group gap="lg" mt="xs">
                                <Anchor
                                    href={SITE_LINKS.playerPortal.href}
                                    underline="never"
                                    className="landing-page__link"
                                    onClick={(event) => {
                                        event.preventDefault()
                                        openPlayerPortal()
                                    }}
                                >
                                    {isAuthenticated ? "Open player portal" : "Sign in with Discord"}
                                </Anchor>
                                <Anchor
                                    href={SITE_LINKS.coteries.href}
                                    underline="never"
                                    className="landing-page__link"
                                >
                                    {SITE_LINKS.coteries.label}
                                </Anchor>
                            </Group>
                        </Stack>
                    </Card>
                </Container>
            </Box>

            <Box component="footer" className="landing-page__footer">
                <Container size="lg">
                    <Stack gap="lg">
                        <Group
                            justify="space-between"
                            align="flex-start"
                            gap="xl"
                            className="landing-page__footer-layout"
                        >
                            <Stack gap="xs">
                                <Button
                                    variant="subtle"
                                    color="gray"
                                    className="landing-page__footer-button"
                                    onClick={openAbout}
                                >
                                    About, credits & legal
                                </Button>
                            </Stack>

                            <Group gap="lg" className="landing-page__footer-links">
                                <Text className="landing-page__link">Contact:</Text>
                                <Anchor
                                    href={CONTACT_LINKS.email.href}
                                    underline="never"
                                    className="landing-page__link"
                                >
                                    {CONTACT_LINKS.email.label}
                                </Anchor>
                                <Anchor
                                    href={CONTACT_LINKS.community.href}
                                    underline="never"
                                    className="landing-page__link"
                                >
                                    All campaigns
                                </Anchor>
                            </Group>
                        </Group>
                        <DarkPackAttribution />
                    </Stack>
                </Container>
            </Box>

            <AboutLegalModal opened={aboutOpened} onClose={closeAbout} />

            <StartNewCharacterModal
                opened={startNewCharacterModalOpened}
                onClose={() => { if (!savingRef.current) closeStartNewCharacterModal() }}
                characterName={currentCharacterName}
                setCharacterName={setCurrentCharacterName}
                isCharacterNameEditable={!character.name.trim()}
                isSaving={isSavingCurrentCharacter}
                onContinueCurrent={continueCurrentCharacter}
                onSaveAndStartNew={saveCurrentCharacterAndStartNew}
            />
        </Box>
    )
}

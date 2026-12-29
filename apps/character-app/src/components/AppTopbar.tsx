import { Anchor, Box, Burger, Button, Container, Group, Text } from "@mantine/core"
import { useDisclosure, useMediaQuery } from "@mantine/hooks"
import {
    IconBrandDiscord,
    IconBook,
    IconInfoCircle,
    IconLogout,
    IconUserCircle
} from "@tabler/icons-react"
import AboutLegalModal from "~/components/AboutLegalModal"
import { SITE_LINKS } from "~/constants/contactLinks"
import { useAuth } from "~/hooks/useAuth"
import { globals } from "~/globals"

export type AppTopbarProps = {
    asideBar?: {
        show: boolean
        onToggle: () => void
    }
}

const NAV_MUTED = "#9898b0"
const NAV_HOVER = "#e0e0e0"

const AppTopbar = ({ asideBar }: AppTopbarProps) => {
    // Measured here, not read from globals: only CreatorPage sets
    // globals.isSmallScreen, so on the landing page and the sheet the bar laid
    // itself out for a desktop and pushed its last buttons off a phone screen.
    const smallScreen =
        useMediaQuery(`(max-width: ${globals.smallScreenW}px)`, globals.isSmallScreen, {
            getInitialValueInEffect: false
        }) ?? false
    // On a phone the bar is wider than the screen with the logo and both text links, which
    // pushed the side bar button 13 px off a 375 px screen (#601). Below this width My XP and
    // Wiki keep their icon and, as Sign out and About already do, drop the word.
    const narrow = useMediaQuery("(max-width: 480px)", false, { getInitialValueInEffect: false }) ?? false
    const { user, isAuthenticated, signIn, signOut } = useAuth()
    const [aboutOpened, { open: openAbout, close: closeAbout }] = useDisclosure(false)

    const navLinkStyle = {
        fontFamily: "Inter, Segoe UI, sans-serif",
        fontSize: "0.88rem",
        color: NAV_MUTED,
        display: "flex",
        alignItems: "center",
        gap: 5,
        padding: "0.35rem 0.6rem",
        borderRadius: 4,
        transition: "color 0.15s, background 0.15s",
        whiteSpace: "nowrap" as const,
    }

    return (
        <Box
            h="100%"
            style={{
                backgroundImage: "linear-gradient(rgba(22,33,62,0.88), rgba(22,33,62,0.95)), url('/static/images/music.png')",
                backgroundSize: "cover",
                backgroundPosition: "center",
                borderBottom: "1px solid rgba(139,0,0,0.5)",
            }}
        >
            <Container size="lg" py="xs" px="md" h="100%">
                <Group justify="space-between" align="center" h="100%" wrap="nowrap">
                    {/* Brand */}
                    <Anchor href="/" underline="never">
                        <Group gap={8} align="center" wrap="nowrap">
                            <img
                                src="/static/images/music.png"
                                alt="Music City by Night"
                                style={{ height: 28, width: "auto", borderRadius: 3, opacity: 0.9 }}
                            />
                            {!smallScreen && (
                                <Text
                                    style={{
                                        fontFamily: "Cinzel, Georgia, serif",
                                        fontSize: "0.95rem",
                                        letterSpacing: "0.06em",
                                        color: "#e0e0e0",
                                        whiteSpace: "nowrap",
                                    }}
                                >
                                    Music City by Night
                                </Text>
                            )}
                        </Group>
                    </Anchor>

                    <Group gap={4} align="center" wrap="nowrap">
                        {isAuthenticated && (
                            <>
                                {/* Display name */}
                                {!smallScreen && user?.display_name && (
                                    <Text size="sm" style={{ color: NAV_MUTED, paddingRight: 4 }}>
                                        {user.display_name}
                                    </Text>
                                )}

                                {/* Player Portal */}
                                <Anchor
                                    href={SITE_LINKS.playerPortal.href}
                                    underline="never"
                                    style={navLinkStyle}
                                    aria-label="My XP"
                                    title="My XP"
                                    onMouseEnter={(e) => {
                                        e.currentTarget.style.color = NAV_HOVER
                                        e.currentTarget.style.background = "rgba(255,255,255,0.06)"
                                    }}
                                    onMouseLeave={(e) => {
                                        e.currentTarget.style.color = NAV_MUTED
                                        e.currentTarget.style.background = "transparent"
                                    }}
                                >
                                    <IconUserCircle size={15} />
                                    {!narrow && "My XP"}
                                </Anchor>

                                {/* Wiki */}
                                <Anchor
                                    href={SITE_LINKS.wiki.href}
                                    underline="never"
                                    style={navLinkStyle}
                                    aria-label="Wiki"
                                    title="Wiki"
                                    onMouseEnter={(e) => {
                                        e.currentTarget.style.color = NAV_HOVER
                                        e.currentTarget.style.background = "rgba(255,255,255,0.06)"
                                    }}
                                    onMouseLeave={(e) => {
                                        e.currentTarget.style.color = NAV_MUTED
                                        e.currentTarget.style.background = "transparent"
                                    }}
                                >
                                    <IconBook size={15} />
                                    {!narrow && "Wiki"}
                                </Anchor>

                                {/* Sign out */}
                                <Anchor
                                    component="button"
                                    underline="never"
                                    onClick={signOut}
                                    style={navLinkStyle}
                                    title="Sign out"
                                    onMouseEnter={(e) => {
                                        e.currentTarget.style.color = NAV_HOVER
                                        e.currentTarget.style.background = "rgba(255,255,255,0.06)"
                                    }}
                                    onMouseLeave={(e) => {
                                        e.currentTarget.style.color = NAV_MUTED
                                        e.currentTarget.style.background = "transparent"
                                    }}
                                >
                                    <IconLogout size={15} />
                                    {!smallScreen && "Sign out"}
                                </Anchor>
                            </>
                        )}

                        {!isAuthenticated && (
                            <Button
                                size="xs"
                                variant="outline"
                                color="gray"
                                leftSection={<IconBrandDiscord size={14} />}
                                onClick={signIn}
                            >
                                Sign in with Discord
                            </Button>
                        )}

                        {/* About & legal: contact, campaigns, Dark Pack notice, credits.
                            A button in the bar rather than a footer, so it is on every
                            creator step without taking height from the pickers. */}
                        <Anchor
                            component="button"
                            type="button"
                            underline="never"
                            onClick={openAbout}
                            style={navLinkStyle}
                            aria-label="About, contact and legal"
                            title="About, contact and legal"
                            data-testid="about-legal-button"
                            onMouseEnter={(e) => {
                                e.currentTarget.style.color = NAV_HOVER
                                e.currentTarget.style.background = "rgba(255,255,255,0.06)"
                            }}
                            onMouseLeave={(e) => {
                                e.currentTarget.style.color = NAV_MUTED
                                e.currentTarget.style.background = "transparent"
                            }}
                        >
                            <IconInfoCircle size={15} />
                            {!smallScreen && "About"}
                        </Anchor>

                        {/* Aside bar toggle on mobile */}
                        {asideBar && smallScreen && (
                            <Burger
                                opened={asideBar.show}
                                onClick={asideBar.onToggle}
                                aria-label={asideBar.show ? "Close side bar" : "Open side bar"}
                                size="sm"
                                color={NAV_MUTED}
                                ml={4}
                            />
                        )}
                    </Group>
                </Group>
            </Container>
            <AboutLegalModal opened={aboutOpened} onClose={closeAbout} />
        </Box>
    )
}

export default AppTopbar

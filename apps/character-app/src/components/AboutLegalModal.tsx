import { Anchor, Divider, Group, Modal, Stack, Text, Title } from "@mantine/core"
import DarkPackAttribution from "~/components/DarkPackAttribution"
import {
    CONTACT_LINKS,
    CREDIT_LINKS,
    DARK_PACK_LINKS,
    SITE_LINKS
} from "~/constants/contactLinks"

type AboutLegalModalProps = {
    opened: boolean
    onClose: () => void
}

/**
 * Contact, the chronicle's pages, the Dark Pack notice and credits, in one
 * place. Opened from the top bar on every creator step, the landing page and
 * the sheet, and from the sheet menu.
 */
const AboutLegalModal = ({ opened, onClose }: AboutLegalModalProps) => (
    <Modal
        opened={opened}
        onClose={onClose}
        title="About & legal"
        centered
        size="lg"
        zIndex={2500}
        data-testid="about-legal-dialog"
    >
        <Stack gap="lg">
            <Stack gap={6}>
                <Title order={4}>Music City by Night</Title>
                <Text size="sm" c="dimmed">
                    Vampire: The Masquerade V5 — Nashville, TN
                </Text>
                <Text size="sm">
                    Questions, problems or feedback? Email{" "}
                    <Anchor href={CONTACT_LINKS.email.href}>{CONTACT_LINKS.email.label}</Anchor>.
                </Text>
                <Group gap="md" wrap="wrap">
                    <Anchor href={SITE_LINKS.playerPortal.href} size="sm">
                        {SITE_LINKS.playerPortal.label}
                    </Anchor>
                    <Anchor href={SITE_LINKS.coteries.href} size="sm">
                        {SITE_LINKS.coteries.label}
                    </Anchor>
                    <Anchor href={SITE_LINKS.wiki.href} size="sm">
                        {SITE_LINKS.wiki.label}
                    </Anchor>
                    <Anchor href={CONTACT_LINKS.community.href} size="sm">
                        All campaigns ({CONTACT_LINKS.community.label})
                    </Anchor>
                </Group>
            </Stack>

            <Divider />

            <Stack gap={8}>
                <Anchor
                    href={DARK_PACK_LINKS.darkPack.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    fw={600}
                    size="sm"
                >
                    {DARK_PACK_LINKS.darkPack.label}
                </Anchor>
                <DarkPackAttribution />
            </Stack>

            <Divider />

            <Stack gap={6} data-testid="about-legal-credits">
                <Title order={5}>Credits</Title>
                <Text size="sm">
                    This character creator is adapted from{" "}
                    <Anchor href={CREDIT_LINKS.progeny.href} target="_blank" rel="noreferrer">
                        {CREDIT_LINKS.progeny.label}
                    </Anchor>{" "}
                    by {CREDIT_LINKS.progeny.author}. Report problems with this version to{" "}
                    {CONTACT_LINKS.email.label}, not to the Progeny project.
                </Text>
                <Text size="sm">
                    PDF template, favicon, discipline icons and dice result icons by{" "}
                    <Anchor href={CREDIT_LINKS.nerdbert.href} target="_blank" rel="noreferrer">
                        {CREDIT_LINKS.nerdbert.label}
                    </Anchor>
                    .
                </Text>
                <Text size="sm">
                    Background images by Aleksandr Popov, Amber Kipp, Dominik Hofbauer, Marcus
                    Bellamy, Peter Scherbatykh and Thomas Le on{" "}
                    <Anchor href={CREDIT_LINKS.unsplash.href} target="_blank" rel="noreferrer">
                        {CREDIT_LINKS.unsplash.label}
                    </Anchor>
                    .
                </Text>
            </Stack>
        </Stack>
    </Modal>
)

export default AboutLegalModal

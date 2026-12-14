import { Anchor, Group, Image, Text } from "@mantine/core"
import { CONTACT_LINKS, DARK_PACK_LINKS } from "~/constants/contactLinks"
import darkPackLogo from "../resources/darkpack_logo.png"

/**
 * The Dark Pack logo and notice, worded as the wiki footer words it
 * (apps/web/app/templates/wiki/base.html). The logo is byte-identical to the
 * wiki's static/images/darkpack_logo.png.
 *
 * Rendered inside the About & legal dialog and in the landing page footer,
 * never as a fixed bar: a reserved strip at the bottom of the wizard would
 * cover the pickers on a phone.
 */
const DarkPackAttribution = () => (
    <Group
        gap="md"
        align="flex-start"
        wrap="wrap"
        data-testid="dark-pack-notice"
        style={{ rowGap: 10 }}
    >
        <Anchor
            href={DARK_PACK_LINKS.darkPack.href}
            target="_blank"
            rel="noopener noreferrer"
            style={{ flexShrink: 0 }}
        >
            <Image src={darkPackLogo} alt="Dark Pack" h={60} w="auto" style={{ opacity: 0.85 }} />
        </Anchor>
        <Text size="xs" c="dimmed" style={{ lineHeight: 1.6, flex: "1 1 220px", minWidth: 0 }}>
            Portions of the materials are the copyrights and trademarks of Paradox Interactive AB,
            and are used with permission. All rights reserved. For more information please visit{" "}
            <Anchor
                href={DARK_PACK_LINKS.worldOfDarkness.href}
                target="_blank"
                rel="noopener noreferrer"
                size="xs"
                c="dimmed"
                underline="always"
            >
                {DARK_PACK_LINKS.worldOfDarkness.label}
            </Anchor>
            .
            <br />
            Music City by Night is not official World of Darkness material and is not endorsed by
            Paradox Interactive AB.
            <br />
            Created by{" "}
            <Anchor href={CONTACT_LINKS.email.href} size="xs" c="dimmed" underline="always">
                jkomg
            </Anchor>
            .
        </Text>
    </Group>
)

export default DarkPackAttribution

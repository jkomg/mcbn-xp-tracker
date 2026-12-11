import { Anchor, Center, Stack, Text } from "@mantine/core"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect } from "react"
import { SITE_LINKS } from "~/constants/contactLinks"
import { loadPage } from "~/utils/browserNavigation"

// /me was the upstream template's account hub (cloud saves, sharing, profile,
// its own coteries), none of which has a backend here. MePage is no longer
// routed; anything that reaches /me inside the SPA is sent to the Flask
// player portal instead. A direct load of /me never reaches the SPA: Flask
// does not serve it.
export const Route = createFileRoute("/me")({
    component: Me
})

function Me() {
    useEffect(() => {
        loadPage(SITE_LINKS.playerPortal.href)
    }, [])

    return (
        <Center mih="60vh">
            <Stack gap="xs" align="center">
                <Text>Your characters and account are in the player portal.</Text>
                <Anchor href={SITE_LINKS.playerPortal.href}>Open the player portal</Anchor>
            </Stack>
        </Center>
    )
}

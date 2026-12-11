import { Button, Group } from "@mantine/core"
import { useAuth } from "../hooks/useAuth"

export const AuthButton = () => {
    const { user, isLoading, isAuthenticated, signIn, signOut } = useAuth()

    if (isLoading) {
        return (
            <Button loading color="gray">
                Loading...
            </Button>
        )
    }

    if (isAuthenticated && user) {
        return (
            <Group gap="xs">
                <Button
                    onClick={() => {
                        window.location.href = "/player/"
                    }}
                    variant="subtle"
                    color="red"
                >
                    {user.display_name || user.username}
                </Button>
                <Button onClick={signOut} variant="outline" color="red">
                    Sign Out
                </Button>
            </Group>
        )
    }

    return (
        <Button onClick={signIn} variant="filled" color="red">
            Sign In
        </Button>
    )
}

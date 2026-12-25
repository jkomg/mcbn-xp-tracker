import { AppShell, Box, useComputedColorScheme } from "@mantine/core"
import { useMediaQuery, useViewportSize } from "@mantine/hooks"
import { useEffect, useRef, useState } from "react"
import React from "react"
import { useLocation, useNavigate } from "@tanstack/react-router"
import RenderProfiler from "~/components/RenderProfiler"
import { notifications } from "@mantine/notifications"
import {
    getEmptyCharacter,
    parseStoredDraft,
    type Character as CharacterType,
} from "~/data/Character"
import { createSaveQueue } from "~/utils/saveQueue"
import Generator from "~/generator/Generator"
import {
    defaultGeneratorStepId,
    normalizeGeneratorStepId,
    type GeneratorStepId,
} from "~/generator/steps"
import { globals } from "~/globals"
import { useCharacterLocalStorage } from "~/hooks/useCharacterLocalStorage"
import { MeritRestrictionsProvider } from "~/hooks/useMeritRestrictions"
import AsideBar from "~/sidebar/AsideBar"
import Sidebar from "~/sidebar/Sidebar"
import Topbar from "~/topbar/Topbar"
import { ApiError, cc } from "~/utils/api"
import { CC_DRAFT_ID_KEY as DRAFT_ID_KEY } from "~/utils/ccDraftSave"

export default function CreatorPage() {
    const navigate = useNavigate()
    const location = useLocation()
    const { height: viewportHeight, width: viewportWidth } = useViewportSize()
    globals.viewportHeightPx = viewportHeight
    globals.viewportWidthPx = viewportWidth
    globals.isPhoneScreen = useMediaQuery(`(max-width: ${globals.phoneScreenW}px)`)
    globals.isSmallScreen = useMediaQuery(`(max-width: ${globals.smallScreenW}px)`)
    const computedColorScheme = useComputedColorScheme("dark", { getInitialValueInEffect: true })

    useEffect(() => {
        globals.largeFontSize = globals.isPhoneScreen ? "21px" : "30px"
        globals.smallFontSize = globals.isPhoneScreen ? "16px" : "25px"
        globals.smallerFontSize = globals.isPhoneScreen ? "14px" : "20px"
    }, [globals.isPhoneScreen, globals.isSmallScreen])

    const [character, setCharacter] = useCharacterLocalStorage()
    const [showAsideBar, setShowAsideBar] = useState(!globals.isSmallScreen)

    // Draft persistence — localStorage for reload survival.
    //
    // The ref exists so the debounced auto-save closure always reads the
    // current id without re-subscribing; the state exists so components that
    // RENDER the id (Final's submit button) actually update when it changes.
    // It used to be ref-only and passed straight to Final as a prop, so after
    // the first auto-save created a draft React never re-rendered and Final
    // still saw "" — its submit refused with "No draft found. Try making a
    // change to trigger an auto-save, then submit again", a message written to
    // work around this rather than fix it. Always go through setDraftId.
    const draftIdRef = useRef(localStorage.getItem(DRAFT_ID_KEY) ?? "")
    const [draftId, setDraftIdState] = useState(draftIdRef.current)

    const setDraftId = (id: string) => {
        draftIdRef.current = id
        setDraftIdState(id)
        if (id) {
            localStorage.setItem(DRAFT_ID_KEY, id)
        } else {
            localStorage.removeItem(DRAFT_ID_KEY)
        }
    }
    // Latest character, so the debounced save and the pre-submit flush both
    // write what is on screen now rather than what was there when they were set up.
    const characterRef = useRef(character)
    const enqueueSave = useRef(createSaveQueue<string>()).current
    // True from mount until a ?draft= load, or the check that the stored draft
    // is still the player's to work on, settles. See the auto-save effect.
    const draftLoadPendingRef = useRef(
        new URLSearchParams(window.location.search).has("draft") || !!draftIdRef.current
    )

    // Set once a ?draft= link is being opened; that effect strips the parameter.
    const openedDraftRef = useRef(false)

    // Ticket channel ID from ?ticket= URL param (set by Lasombra's welcome message link).
    // Captured once on mount; stored in a ref so it's available when the first draft is created.
    const ticketChannelIdRef = useRef(new URLSearchParams(location.search).get("ticket") ?? "")

    useEffect(() => {
        characterRef.current = character
    }, [character])

    useEffect(() => {
        setShowAsideBar(!globals.isSmallScreen)
    }, [globals.isSmallScreen])

    // ---------------------------------------------------------------------------
    // Step routing via URL hash
    // ---------------------------------------------------------------------------
    const routeHash = location.hash.replace(/^#/, "")
    const selectedStep = normalizeGeneratorStepId(routeHash || defaultGeneratorStepId, character)

    const setSelectedStep = (step: GeneratorStepId, options?: { replace?: boolean }) => {
        const nextHash = `#${step}`
        if (location.hash === nextHash) return
        // Preserve the current pathname (/player/new or /player/<name>/sheet) so
        // that navigating between steps doesn't redirect to /create, which Flask
        // doesn't serve and would 404 on refresh.
        navigate({ to: location.pathname as "/player/new", hash: step, replace: options?.replace ?? false })
    }

    useEffect(() => {
        const normalized = routeHash
            ? normalizeGeneratorStepId(routeHash, character)
            : defaultGeneratorStepId
        if (location.hash !== `#${normalized}`) {
            setSelectedStep(normalized, { replace: true })
        }
    }, [character, location.hash, location.pathname, routeHash])

    // ---------------------------------------------------------------------------
    // Auto-save to Flask CC API (debounced 1.5 s)
    // ---------------------------------------------------------------------------
    const isCharacterEmpty = () => {
        const empty = getEmptyCharacter()
        return (
            JSON.stringify({ ...character, id: "", name: "", version: empty.version, characterVersion: empty.characterVersion, draft_id: "" }) ===
            JSON.stringify(empty)
        )
    }

    // One write path, used by both the debounce and the pre-submit flush.
    const persistCharacter = async (char: CharacterType): Promise<string> => {
        const charName = char.name?.trim() ?? ""
        const charData = { ...char }

        if (!draftIdRef.current) {
            const draft = await cc.createDraft({
                character_name: charName,
                character_data: charData,
                ...(ticketChannelIdRef.current ? { ticket_channel_id: ticketChannelIdRef.current } : {}),
            })
            setDraftId(draft.id)
            return draft.id
        }
        await cc.saveDraft(draftIdRef.current, {
            character_name: charName,
            character_data: charData,
        })
        return draftIdRef.current
    }

    // Queued, not skipped — see createSaveQueue for why that distinction cost
    // us the creation-XP baseline.
    const runSave = (char: CharacterType): Promise<string> => enqueueSave(() => persistCharacter(char))

    useEffect(() => {
        if (isCharacterEmpty()) return
        // A save now would write the character being replaced. With no draft id
        // yet it would also create a new draft and could claim the id afterwards.
        if (draftLoadPendingRef.current) return

        const timer = setTimeout(() => {
            void runSave(characterRef.current).catch((e) => {
                console.warn("Auto-save failed:", e)
                // The server refuses some saves on a draft already in review (for
                // example an Ingrained Discipline that no longer qualifies). Say so:
                // otherwise the change looks saved and is not.
                if ((e as ApiError).status === 422) {
                    notifications.show({
                        id: "autosave-refused",
                        title: "Your latest change was not saved",
                        message: (e as Error).message,
                        color: "red",
                    })
                }
            })
        }, 1500)

        return () => clearTimeout(timer)
    }, [character])

    // Write the current character and resolve to its draft id. Final calls this
    // before submitting: submission flips the stored draft to "submitted", so
    // anything the 1.5 s debounce had not yet written would never reach the STs.
    const flushSave = async (): Promise<string> => {
        if (isCharacterEmpty()) return draftIdRef.current
        return runSave(characterRef.current)
    }

    // ---------------------------------------------------------------------------
    // Load a draft by ID (used by Sidebar character-switch)
    // ---------------------------------------------------------------------------
    const handleLoadDraft = async (draftId: string) => {
        try {
            const draft = await cc.getDraft(draftId)
            const data = draft.character_data as Record<string, unknown> | null
            if (!data) throw new Error("Draft has no readable character data")
            setCharacter(parseStoredDraft(data))
            setDraftId(draftId)
            setSelectedStep(defaultGeneratorStepId)
        } catch (e) {
            console.error("Failed to load draft:", e)
            notifications.show({
                title: "Could not open that draft",
                message: "It may be from an older version of the creator. Contact a storyteller for help.",
                color: "red",
            })
        }
    }

    // ---------------------------------------------------------------------------
    // ?draft=<id> — open a specific draft (My Characters' Edit button)
    // ---------------------------------------------------------------------------
    // Consumed once and stripped from the URL, so a refresh does not replace
    // edits made since with the last saved copy.
    useEffect(() => {
        const params = new URLSearchParams(window.location.search)
        const requestedDraftId = params.get("draft")
        if (!requestedDraftId) return
        openedDraftRef.current = true

        params.delete("draft")
        const query = params.toString()
        window.history.replaceState(
            {},
            "",
            `${window.location.pathname}${query ? `?${query}` : ""}`
        )
        void handleLoadDraft(requestedDraftId).finally(() => {
            draftLoadPendingRef.current = false
        })
        // Mount only: re-running would discard work in progress.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [])

    // ---------------------------------------------------------------------------
    // Start a new draft (clears everything)
    // ---------------------------------------------------------------------------
    const handleNewCharacter = async () => {
        setCharacter(getEmptyCharacter())
        setDraftId("")
        setSelectedStep(defaultGeneratorStepId)
    }

    // ---------------------------------------------------------------------------
    // ?new=1 — start a fresh draft rather than resuming the stored one
    // ---------------------------------------------------------------------------
    // Both `character` and the draft id are restored from localStorage on
    // mount, so navigating to the creator resumes whatever was last worked on.
    // That is right for "Edit draft", but wrong for "Create a new character":
    // without a signal the new-character link resumed the previous draft and
    // the 1.5s autosave then wrote over it — including a draft already
    // submitted or awaiting revision, since cc_update_draft still accepts
    // edits in those states.
    //
    // The flag is consumed once and stripped from the URL, so a refresh does
    // not wipe the character the player has just started.
    useEffect(() => {
        const params = new URLSearchParams(window.location.search)
        if (params.get("new") !== "1") return

        setCharacter(getEmptyCharacter())
        setDraftId("")
        setSelectedStep(defaultGeneratorStepId)

        params.delete("new")
        const query = params.toString()
        window.history.replaceState(
            {},
            "",
            `${window.location.pathname}${query ? `?${query}` : ""}`
        )
        // Mount only: re-running would discard work in progress.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [])

    // ---------------------------------------------------------------------------
    // Stored draft already submitted — start fresh
    // ---------------------------------------------------------------------------
    // The ticket link Lasombra posts has no ?new=1, because it must resume an
    // unfinished draft. Once that draft is submitted, resuming it would autosave
    // the player's next character over the one the STs are reviewing.
    useEffect(() => {
        const storedId = draftIdRef.current
        // ?draft= settles the flag itself; ?new=1 has already cleared the id.
        if (openedDraftRef.current) return
        if (!storedId) {
            draftLoadPendingRef.current = false
            return
        }

        const restored = characterRef.current
        void cc
            .getDraft(storedId)
            .then((draft) => {
                if (draftIdRef.current !== storedId) return
                if (draft.status === "submitted" || draft.status === "approved") {
                    void handleNewCharacter()
                }
            })
            // Offline or similar: keep what the browser has, as before.
            .catch((e) => console.warn("Could not check the stored draft:", e))
            .finally(() => {
                draftLoadPendingRef.current = false
                // An edit made during the check was not scheduled for saving.
                if (draftIdRef.current === storedId && characterRef.current !== restored) {
                    void runSave(characterRef.current).catch((e) =>
                        console.warn("Auto-save failed:", e)
                    )
                }
            })
        // Mount only: later submissions are handled on the next visit.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [])

    // ---------------------------------------------------------------------------
    // Reset (called from Final's "Start over" button)
    // ---------------------------------------------------------------------------
    const handleReset = () => {
        setDraftId("")
    }

    return (
        <AppShell
            padding="0"
            header={{ height: 52 }}
            styles={(theme) => ({
                root: { height: "100vh" },
                header: {
                    background: "transparent",
                    borderBottom: "1px solid rgba(139, 0, 0, 0.4)",
                    zIndex: 200,
                },
                navbar: {
                    top: 52,
                    height: "calc(100vh - 52px)",
                    background: "rgba(16, 21, 40, 0.88)",
                    backdropFilter: "blur(10px)",
                    WebkitBackdropFilter: "blur(10px)",
                    borderRight: "1px solid rgba(139, 0, 0, 0.3)",
                },
                aside: {
                    top: 52,
                    height: "calc(100vh - 52px)",
                    background: "rgba(16, 21, 40, 0.88)",
                    backdropFilter: "blur(10px)",
                    WebkitBackdropFilter: "blur(10px)",
                    borderLeft: "1px solid rgba(139, 0, 0, 0.3)",
                },
                main: {
                    backgroundColor:
                        computedColorScheme === "dark"
                            ? theme.colors.dark[8]
                            : theme.colors.gray[0],
                    height: "100%",
                    display: "flex",
                    flexDirection: "column",
                    overflow: "hidden",
                },
            })}
        >
            <AppShell.Header>
                <RenderProfiler id="CreatorTopbar">
                    <Topbar
                        asideBar={{
                            show: showAsideBar,
                            onToggle: () => setShowAsideBar(!showAsideBar),
                        }}
                    />
                </RenderProfiler>
            </AppShell.Header>
            {!globals.isSmallScreen && (
                <AppShell.Navbar p="xs" w={{ base: 250, xl: 300 }}>
                    <RenderProfiler id="CreatorSidebar">
                        <Sidebar
                            character={character}
                            onLoadFromFile={() => undefined}
                            onLoadSavedCharacter={handleLoadDraft}
                            onCreateCharacter={handleNewCharacter}
                        />
                    </RenderProfiler>
                </AppShell.Navbar>
            )}
            {showAsideBar && (
                <AppShell.Aside
                    p="md"
                    w={{ xs: 200 }}
                    style={{ display: "flex", flexDirection: "column" }}
                    onClick={(e) => e.stopPropagation()}
                >
                    <RenderProfiler id="CreatorAsideBar">
                        <AsideBar
                            selectedStep={selectedStep}
                            setSelectedStep={setSelectedStep}
                            character={character}
                        />
                    </RenderProfiler>
                </AppShell.Aside>
            )}
            <Box
                h="100%"
                style={{
                    flex: 1,
                    minHeight: 0,
                    backgroundImage: "linear-gradient(rgba(10,10,20,0.92), rgba(16,21,40,0.96)), url('/static/images/music.png')",
                    backgroundSize: "cover",
                    backgroundPosition: "center",
                    display: "flex",
                    flexDirection: "column",
                }}
                onClick={() => {
                    if (globals.isSmallScreen && showAsideBar) {
                        setShowAsideBar(false)
                    }
                }}
            >
                <div
                    style={{
                        height: "100%",
                        display: "flex",
                        flexDirection: "column",
                    }}
                >
                    <div
                        style={
                            {
                                width: "100%",
                                height: "100%",
                                display: "flex",
                                flexDirection: "column",
                                flex: 1,
                                minHeight: 0,
                                "--aside-offset": showAsideBar ? "200px" : "0px",
                                "--navbar-offset": globals.isSmallScreen ? "0px" : "250px",
                            } as React.CSSProperties
                        }
                    >
                        <RenderProfiler id="Generator">
                            <MeritRestrictionsProvider>
                                <Generator
                                    character={character}
                                    setCharacter={setCharacter}
                                    selectedStep={selectedStep}
                                    setSelectedStep={setSelectedStep}
                                    draftId={draftId}
                                    onFlushSave={flushSave}
                                    onReset={handleReset}
                                />
                            </MeritRestrictionsProvider>
                        </RenderProfiler>
                    </div>
                </div>
            </Box>
        </AppShell>
    )
}

import { createContext, ReactNode, useContext, useEffect, useState } from "react"
import {
    DEFAULT_MERIT_RESTRICTIONS,
    MeritRestrictions,
    parseMeritRestrictions,
} from "~/data/meritRestrictions"
import { cc } from "~/utils/api"

/**
 * The merit and flaw restrictions in force (#485). The context's default is the
 * packages/rules defaults, so a component rendered on its own (or before the
 * server answers, or after it fails) still applies Object of Power's cap.
 */
const MeritRestrictionsContext = createContext<MeritRestrictions>(DEFAULT_MERIT_RESTRICTIONS)

export const useMeritRestrictions = (): MeritRestrictions => useContext(MeritRestrictionsContext)

/** Fetches /api/cc/restrictions once and provides its merit and flaw rules to the creator. */
export function MeritRestrictionsProvider({ children }: { children: ReactNode }) {
    const [rules, setRules] = useState<MeritRestrictions>(DEFAULT_MERIT_RESTRICTIONS)
    useEffect(() => {
        let live = true
        // Inside a then, so a missing or throwing client is a rejection, not a crash.
        Promise.resolve()
            .then(() => cc.getRestrictions())
            .then((response) => {
                if (live) setRules(parseMeritRestrictions(response))
            })
            .catch(() => {})
        return () => {
            live = false
        }
    }, [])
    return <MeritRestrictionsContext.Provider value={rules}>{children}</MeritRestrictionsContext.Provider>
}

export { MeritRestrictionsContext }

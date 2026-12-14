/**
 * Where the creator sends players for help, the chronicle's own pages, and
 * the attribution it owes.
 *
 * Portal, wiki and coterie links are root-relative on purpose: the SPA is
 * served by the same Flask app it saves to, so on dev.mcbn.jkomg.us they stay
 * on dev rather than sending a tester's edits to production.
 */
export const CONTACT_LINKS = {
    email: {
        label: "jay@jkomg.us",
        href: "mailto:jay@jkomg.us"
    },
    /** Every campaign the owner runs; the wiki footer's "All Campaigns". */
    community: {
        label: "gaming.jkomg.us",
        href: "https://gaming.jkomg.us"
    }
} as const

/** The chronicle's own pages, served by the Flask app. */
export const SITE_LINKS = {
    playerPortal: { label: "Player portal", href: "/player/" },
    coteries: { label: "Coteries", href: "/coteries/" },
    wiki: { label: "Wiki", href: "/wiki/" }
} as const

/**
 * The Dark Pack notice, as the wiki footer (apps/web/app/templates/wiki/base.html)
 * shows it. Keep the two in step; do not add claims the wiki does not make.
 */
export const DARK_PACK_LINKS = {
    darkPack: { label: "The Dark Pack", href: "https://www.worldofdarkness.com/dark-pack" },
    worldOfDarkness: { label: "worldofdarkness.com", href: "https://worldofdarkness.com" }
} as const

/**
 * Credits for work this creator builds on. These are attribution, not support
 * contacts: send players to CONTACT_LINKS for help.
 */
export const CREDIT_LINKS = {
    /** The open-source creator this one is adapted from. */
    progeny: {
        label: "Progeny",
        author: "Odin",
        href: "https://github.com/Odin94/Progeny-vtm-v5-character-creator"
    },
    nerdbert: { label: "Nerdbert", href: "https://linktr.ee/nerdbert" },
    unsplash: { label: "Unsplash", href: "https://unsplash.com" }
} as const

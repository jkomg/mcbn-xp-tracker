/**
 * A full page load, for destinations Flask serves rather than the SPA router:
 * the player portal, and /player/new?new=1, whose fresh-draft handling runs
 * when CreatorPage mounts. A module of its own so component tests can observe
 * the navigation, which jsdom cannot perform.
 */
export const loadPage = (url: string) => {
    window.location.assign(url)
}

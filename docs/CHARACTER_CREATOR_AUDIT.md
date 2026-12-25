# Character Creator: Upstream Legacy Audit

What is left of the upstream template in `apps/character-app`, the React
creator adapted from [Progeny](https://github.com/Odin94/Progeny-vtm-v5-character-creator)
by Odin, and where each surface actually loads. Taken on 2026-12-11 against
`dbcd9c1` plus the branch `fix/creator-branding-audit`.

This is not a claim that no upstream text remains. The tables below list what is
kept and why. Real sourcebook uses of "progeny" (for example in loresheet text)
are game rules, not branding, and are left alone.

## Where each surface loads

Flask decides what a direct load reaches. Resolved with `app.url_map` from
`create_app()`:

| Path | Direct load | Inside the SPA |
|------|-------------|----------------|
| `/player/new` | SPA, behind sign-in and `require_character_creation_page` | Creator |
| `/player/new?new=1` | SPA; clears the browser's character and `cc-draft-id` on mount | Creator, fresh draft |
| `/player/new?draft=<id>` | SPA; opens that draft | Creator |
| `/st/draft/<id>` | SPA, staff only | ST draft editor |
| `/player/<name>/sheet` | **Jinja `player.view_sheet`**, not the SPA | — |
| `/` | Flask dashboard (`dashboard.index`) | Landing page, client-side only |
| `/sheet` | 404 | Local sheet, client-side only |
| `/create` | 404 | Creator, client-side alias |
| `/me` | 404 | Sends players to `/player/` (was the upstream account page) |
| `/auth/callback` | Flask Discord callback | SPA route redirects to `/`; unused |

`character_creator.character_creator_sheet` registers `/player/<name>/sheet` too,
but `player.view_sheet` was registered first and wins, so that SPA route never
runs. The SPA also has no route matching `/player/<name>/sheet`.

The landing page and local sheet require in-app navigation: the sheet menu's
**Generator** link leads to the landing page, and **Open sheet** leads back to
the local sheet. The served staff editor (`/st/draft/<id>`) embeds that same
sheet menu, so staff can reach both pages through it. The player's wizard
(`/player/new`) has no such link, and the top-bar logo fully loads `/`, the
Flask dashboard. Directly loading or bookmarking the client-only pages still
does not work. This conclusion comes from the checked-in route graph, not a
live authenticated production walkthrough.

The builder initially missed the staff-editor menu and called these pages
unreachable in production. Integration corrected that finding and added a phone
browser test from the staff-editor entry through About/legal and Generator.
The tests use Vite and stubbed APIs; they do not prove Flask authorization.

## Fixed in this change

| Surface | Was | Now |
|---------|-----|-----|
| Landing hero, section and cards | "Progeny" title and "Everything Progeny has to offer" | Music City by Night character creator |
| Landing "Play online" card and account explainer | Cloud accounts, sharing with your coterie, session chat, "completely free" | Player portal card and explainer, linking `/player/` and `/coteries/` |
| Landing "Save and start new" | Called `api.createCharacter`/`updateCharacter` (no-ops), said "Character saved", then emptied the character and left `cc-draft-id` on the old draft, so the next character autosaved over it | Saves through the CC draft API, reports success only after the server answers, then loads `/player/new?new=1`. See below. |
| Landing links to the creator | `/create` (404 on reload) | `/player/new` |
| Landing and sheet-menu account entry, `/me` | Upstream account page with coterie, sharing and profile panes that cannot work | Flask player portal `/player/` |
| Landing credits modal | "Progeny is an independent project created under the Dark Pack License" (Progeny's claim, a paradoxinteractive.com URL) | Shared **About & legal** dialog with the wiki's notice |
| Sheet menu **Disclaimer** | Upstream wording the wiki does not use | **About & legal**, the same dialog |
| Review & Submit footer | "Based on Progeny by Odin" | Moved to the Credits section of About & legal |
| Sheet session chat (`ChatWindow`) | Floating chat bubble offering sessions, coterie sessions and shared dice rolls against `/api/ws/sessions`, which does not exist | Not mounted |
| Dark Pack notice | `DarkPackAttribution` existed but was never mounted | In About & legal and the landing footer |
| Top bar on the landing page and sheet | Laid out for a desktop on phones, pushing its last buttons off screen | Measures the screen itself |

### Save and start new

The stored draft id is localStorage `cc-draft-id` (the character's own `id` is
never a draft id). Before writing, the landing page reads that draft:

- `draft` or `revision_requested`: updated in place (`PUT`), sending the status
  it just read as `expected_status`. The server applies the save only if the
  draft still has that status, in the `UPDATE`'s `WHERE` clause. If a submission
  landed between the read and the write, the answer is `409`
  (`draft_status_conflict`): nothing is written, the player is told the saved
  copy was not overwritten, and the character and id stay in the browser.
- `submitted` or `approved`: **not written**. The player is told why, and the
  character and id stay in the browser. The server still accepts an
  unconditioned `PUT` to a submitted draft, since STs edit during review and the
  creator autosaves without a condition, so for a draft already read as
  submitted this rule is the client's. (Since #475 that unconditioned save is
  still written only while the draft is editable, so one landing just after an
  approval is `409`, and one holding Ingrained Discipline, or a merit or flaw that
  needs a detail (#482), is bound to the status the server read.)
- `404`, or no stored id: a new draft (`POST`), still behind
  `require_character_creation`.
- `403`, `401`, `5xx` or offline: an error is shown and the browser keeps
  everything. A failed preflight prevents writes; after a write request fails,
  its remote outcome can be uncertain. No automatic retry creates a fresh copy.
- An unreadable browser draft ID also stops the save; it is not treated as an
  unsaved character and cannot cause a speculative duplicate POST.

Only after a successful save does it load `/player/new?new=1`, the same
fresh-draft entry My Characters uses. Server authorization and the saved
character format are unchanged.

Before the `expected_status` condition existed, the gap between the status read
and the write was open: the `PUT` had no precondition, so a draft submitted in
that window was overwritten. That was a defect, not a design. The condition is
now checked by the database as above. The ownership, status and closed-path checks
run first, in their old order, and a request with an invalid `expected_status`
is a `400`.
An expected status different from the loaded status is rejected with `409`
before state-dependent validation. This prevents a predicted future status
from bypassing the approved lock or closed-path checks; the SQL predicate
still protects against transitions after that initial comparison.

Every successful save through this `PUT` writes one `cc_draft_save` audit row,
including autosaves and staff edits; see
[TESTING_CHARACTER_CREATION.md](TESTING_CHARACTER_CREATION.md#saving-drafts-the-conditional-put-and-its-audit-row)
for the volume and the failure behavior. Local tests run on SQLite; the
production database (Turso) was not exercised, and its row-count behavior rests
on the same single-statement pattern other routes already use.

While saving, the dialog cannot be dismissed with Escape, its close button or
the overlay, and its inputs/actions are disabled. Browser history can still leave
the page: a late response after unmount does not navigate or reset local work.
If the stored character or draft ID changed while saving, the earlier snapshot
is saved but the current browser copy is kept, with a notice. This fixes a race
found in code review where a late response erased edits made on the local sheet.

### About & legal

A button in the shared top bar, so it is on every creator step, the landing page
and the sheet without a fixed footer taking height from the pickers on a phone.
It holds:

- contact `jay@jkomg.us`, the player portal, coteries, wiki, and all campaigns
  at `https://gaming.jkomg.us`;
- the wiki footer's Dark Pack logo and notice, word for word, with the
  `https://www.worldofdarkness.com/dark-pack` link (the logo file is
  byte-identical to the wiki's);
- **Credits**: Progeny by Odin; PDF template, favicon, discipline and dice icons
  by Nerdbert; background photographers on Unsplash.

Portal, coterie and wiki links are root-relative, so on dev they stay on dev.

## Kept on purpose

### Credits

| Where | What |
|-------|------|
| About & legal → Credits | Progeny by Odin, Nerdbert, Unsplash photographers |
| PDF download notification (`pdfCreator.ts`) | "PDF template kindly provided by Nerdbert!" |
| Sheet export dialog | Foundry WoD5E and Inconnu links (export targets) |

### Compatibility identifiers

Renaming these would break saved data, exports or tests for no user-visible gain.

| Identifier | Why it stays |
|------------|--------------|
| `package.json` name `progeny-vtm-v5-character-generator` | Private package name; never shown |
| `progeny:auth-unauthorized` event (`api.ts`) | Internal DOM event name |
| `progenyReactProfiler` localStorage key, `__PROGENY_REACT_PROFILER__` | Developer profiler toggle |
| `progeny_1.0.0` version in `src/test/jsonExports/` | Import fixtures for old exports |
| `createPdf_nerdbert`, `getNerdbertTemplate` | Names the PDF template's author |
| `cc-draft-id`, `character` localStorage keys | Hold players' work in progress |
| `TODOdin` comments (17) | Upstream author's notes; not shown |
| `CurrentUser` optional upstream fields, `CharacterDraft.name` | Read by leftover template code; documented in `api.ts` |

### Inactive modules

Retained in source; not mounted by the current routes/screens. Typechecking these
files does not establish that Vite includes them in the production bundle:

| Module | State |
|--------|-------|
| `pages/MePage.tsx`, `pages/sections/*` | No longer routed; `/me` sends players to the portal |
| `hooks/useCoteries.tsx`, `hooks/useShares.tsx` | Call `api` stubs that reject with "not implemented in MCbN" |
| `character_sheet/components/ChatWindow.tsx`, `stores/sessionChatStore.ts` | Not mounted. Dice and rouse buttons only share rolls while connected, which no longer happens. |
| `components/AuthButton.tsx` | Unused; its account link now points at `/player/` |
| `components/CharacterSheetLinkButton.tsx` | Unused; would push `/sheet` and reload into a Flask 404 |
| `api.createCharacter` / `updateCharacter` | No-ops that resolve as if they saved; only MePage calls them |
| `api` coterie, sharing and admin stubs | Reject with a message naming the missing backend |
| `routes/auth.callback.tsx` | Flask owns `/auth/callback` |

## External destinations and telemetry

From source and build config only; no deployed environment values were read.

- All API calls go to same-origin `/api`. The dev server proxies `/api`,
  `/login`, `/logout` and `/auth` to `127.0.0.1:5001`.
- Sign-in is Flask's Discord OAuth (`/login`), scope `identify`.
- `posthog-js`, `posthog-js/react` and `react-ga4` are aliased to no-op stubs
  in `vite.config.ts` and `vitest.config.ts`. `__root.tsx` still passes
  `VITE_PUBLIC_POSTHOG_KEY`/`HOST` to the stubbed provider, so nothing is sent
  whatever those are set to. No upstream analytics account receives data from
  this build.
- Outbound links: worldofdarkness.com, gaming.jkomg.us, the Progeny GitHub
  repository, linktr.ee/nerdbert, unsplash.com, foundryvtt.com, docs.inconnu.app,
  and Google Fonts from `LandingPage.css`.

## Not fixed here

- `/player/<name>/sheet` is served by the Jinja sheet, not the SPA. The SPA
  sheet only shows the browser's local character, and an approved character's
  sheet has no SPA route or loader. This change does not add one.
- The landing page and local sheet have a staff-editor entry but no player-wizard
  entry (see above). `/`, `/sheet`, `/create` and `/me` cannot load those SPA pages
  directly (dashboard or 404). Adding public routes or a player-facing entry was
  out of scope; existing client-side paths are audited and tested here.
- The ST draft editor (`/st/draft/<id>`) has its own header without an About
  button; **Sheet menu → About & legal** provides the notice there. It is staff-only.
- The sheet's Preferences (colour, background) are live and save to the
  browser. `useUserPreferences` also tries to sync them through the
  `getPreferences`/`updatePreferences` stubs when signed in; that fails
  quietly and the browser copy stays in use. The panel promises only that
  "changes are saved automatically", which holds for the browser.
- The local sheet still has free-edit and XP-spending modes. They change only the
  browser's copy, and the landing page now says so.

# Manual Test Plan — Character Creation

End-to-end passes to run by hand on `https://dev.mcbn.jkomg.us`. Automated
coverage handles the wizard's internal logic and the server's XP maths; these
sets cover what it cannot: the Discord round trip, staff review, the roster
handoff, and how the whole thing feels to a player.

Setup, sign-in, and troubleshooting: [TESTING_CHARACTER_CREATION.md](TESTING_CHARACTER_CREATION.md).

**Before you start**, confirm what is deployed:

```bash
gh run list --workflow=deploy-web-dev.yml --limit 3
curl -s -o /dev/null -w '%{http_code}\n' https://dev.mcbn.jkomg.us/api/health
```

Dev has no branch filter: it redeploys whenever a CI run completes
successfully. For a branch that is every passing CI run on an **open PR** — a
branch pushed with no PR runs no CI and deploys nothing — plus every passing CI
run on `main`. (A CI run whose jobs were all skipped by path filters still
completes successfully, so it deploys too. Forks and commits that are no longer
their branch head are not deployed.) If behaviour changes mid-session,
another CI run finished. `gh run list` shows that a dev deploy ran, not which
commit it built — the run's own `headSha` can be the tip of `main` rather than
the commit it checked out. The last verified commit is in the latest Discord
"Dev web deployed" notification; a later health check request or failed deploy
means dev may be running something else. With Cloud Run access, the image is a
digest (`gcloud run services describe mcbn-xp-tracker-dev --region us-central1
--format='value(spec.template.spec.containers[0].image)'`), matched to a commit
as described in
[Which image is deployed](DEV_ENVIRONMENT.md#which-image-is-deployed). See also
[CONTRIBUTING.md](../CONTRIBUTING.md#deploy-paths).

**Some steps also run locally, with no Discord, as part of `npm run e2e:local`.**
Where that is so, the set says which spec covers which step (in a line headed
*Local runner*) and which steps stay manual. Those specs prove the app's behaviour
against a throwaway Flask and SQLite database; they do not replace looking at the
page on dev. The full table is in
[LOCAL_E2E_RUNNER.md](LOCAL_E2E_RUNNER.md#coverage-by-manual-plan-step).

Each set is independent. Sets 1–3 are the core paths; 4–7 are where the recent
bugs lived and where new ones are most likely. Set 9 covers the landing page's
*Save and start new*, Set 15 the sect choice, Set 16 Mystic of the Void, and
Set 17 the optional coterie pick, Set 18 Ingrained Discipline powers, and Set 19 the
Discipline power warning.

`npm run e2e:live` automates much of Sets 2–7 against a real deployment; see
[its README](../apps/character-app/e2e-live/README.md) for what it does and does
not cover. Run it first, then spend the manual time on what it leaves out: Set 1,
Set 5's mode, generation, disciplines and era-XP purchases, and how it feels.

---

## Set 1 — New player onboarding

The path a genuinely new player takes. Use **View As** from the staff dashboard
to see it as a player would; staff see extra UI that hides these branches.

| # | Step | Expected |
|---|------|----------|
| 1.1 | Sign in as a player with **no** characters and no drafts | Lands on My Characters, not redirected to the link page |
| 1.2 | Look at the dashboard | Both **Create a Character** and **Link an Existing Character** are offered, with a line explaining which is which |
| 1.3 | Click **Create a Character** | Wizard opens at the **age category** step |
| 1.4 | Go back to My Characters, click **Create a new character** again | Starts a **fresh** wizard — not the draft you just began |
| 1.5 | As a player whose only characters are **retired** | Create/Link actions still visible, alongside "Show N retired/deceased" |
| 1.6 | Visit `/player/link` directly | Offers "create a new character instead" |

> 1.4 is the one to be pedantic about. The link carries `?new=1`; without it the
> creator resumes the last draft from localStorage and autosaves over it —
> including a draft already submitted for review.

> **Local runner.** None of 1.1 to 1.6 is automated. `phone-width.spec.ts` is not a
> numbered step: it is a phone layout check only (My Characters with a draft, a long
> staff note, Edit and Delete, and the creator from the first step to Submit at 390 px
> wide, with no sideways scroll). **Manual:** all of 1.1 to 1.6 (they need a real
> Discord sign-in or a player with no characters), 2.3b's pool text on a real phone,
> and how it feels.

---

## Set 2 — Neonate, full pass

The most common path. Budget is **15 XP**.

| # | Step | Expected |
|---|------|----------|
| 2.1 | Age category → **Neonate** | Ancilla is disabled unless you have a roster character 60+ days old |
| 2.2 | Clan → **Toreador** | Advances to attributes |
| 2.3 | Attributes, skills, predator type, basics | Each advances; nothing lets you continue under-allocated |
| 2.3a | On **Predator Type**, read the list, then open a type | Row and details window show the same hunting pool and book page. Blood Leech and Roadside Killer show a Storyteller note, not a formula. A type your clan cannot take shows no pool and does not open |
| 2.3b | On a phone, find **Trapdoor** and **Bagger**; then use the menu button to open **Attributes**, **Skills**, and **Predator Type** again without re-picking | Pool text is not cut off sideways. Saved dots, predator type and the order of stages are unchanged |
| 2.3c | On **Attributes** and again on **Skills**, pick some dots, open **Browse hunting pools**, change the type shown, close it, then finish the picks | The pool and book page show. The dots picked before opening it are still picked, and no predator type is chosen by looking |
| 2.3d | Open **Browse hunting pools** as a **Ventrue**; then check a Mortal, a Ghoul and a Thin-blood | Ventrue is not offered Bagger or Farmer. The other three have no button |
| 2.4 | Disciplines: 2 dots in one clan discipline, 1 in another | Level 2 powers unlock only after a level 1 in the *same* discipline |
| 2.5 | Look at the **Predator Type** section | Only levels you can actually take are shown. No greyed-out TAKE buttons for levels above your dots |
| 2.6 | Put your 2 clan dots into the **same** discipline your predator type grants | Level 3 opens up in the PT section |
| 2.7 | Touchstones | Advances |
| 2.8 | **Freebies** — try Continue with no flaws | **Blocked.** Message says you must take 2 flaw dots |
| 2.9 | Take 1 flaw dot | Still blocked |
| 2.10 | Take the 2nd dot | Continue enabled |
| 2.10a | On **Freebies**, find the flaw **Ingrained Discipline** (0 dots). First as a character with **no** clan Discipline at 3+ dots, then with one (e.g. Toreador with 3 Auspex powers) | With none: the **0** button is disabled and *Needs 3+ dots in a clan Discipline.* shows. With one: click **0**; the Discipline list offers only clan Disciplines you hold 3+ dots in (a Caitiff: any Discipline held at 3+; a Thin-blood: only with the *Discipline Affinity* merit, never Thin-Blood Alchemy, and the message then reads *Thin-bloods need Discipline Affinity and 3+ dots in that Discipline.*). Dots bought with Starting XP count: a Toreador with 2 Celerity who buys a third on Starting XP can take it when they return to Freebies. It costs no flaw dots, can be removed with **×** and taken again, and cannot be taken twice. Until a Discipline is chosen, Confirm is disabled with a red message. Choose **Auspex**, Confirm and carry on to submit (3.10a) |
| 2.10b | With Ingrained Discipline set to Auspex, go back to **Disciplines**, drop Auspex under 3 dots (or change clan), then return to Freebies and open Review & Submit | Freebies blocks Confirm with a red message naming the problem, and Review & Submit shows *Fix Ingrained Discipline* and will not submit. The choice is flagged, not silently cleared |
| 2.10c | Take Ingrained Discipline, then submit | Submit succeeds with a qualifying Discipline. The refusal messages for the other cases are in 3.10c |
| 2.11 | **Starting XP** — spend 12 of 15 on loresheets | Sidebar and step both show **3 remaining** |
| 2.12 | Raise an attribute | Both figures drop by the same amount, and agree |
| 2.13 | **Hard-reload the page** | Spent still counts the raise. Budget does **not** reset |
| 2.13a | **Disciplines** tab: buy a clan Discipline's next dot | Costs new rating × 5. Your predator type's Discipline is also open (× 7 if it is not in clan) |
| 2.13b | Open any other Discipline | Blocked until you have a Mawla (× 7) or the Low Clan loresheet dot *Trade Among Equals* (× 5, for the one Low Clan Discipline you named on the loresheet only). A note says a Storyteller will review it |
| 2.13c | Undo the Mawla (or loresheet dot) that allowed it | The Discipline is refunded too, and the page says so |
| 2.13d | Buy a background, go back to **Freebies**, Confirm | The background is still there and did not use freebie dots. Spent is unchanged |
| 2.14 | Continue | Advances to Review & Submit — the button does something |
| 2.15 | Submit for Review | Draft becomes `submitted`. It leaves the player's *Pending Drafts* list on My Characters, which shows only `draft` and `revision_requested` rows on purpose, and the staff dashboard's *Pending Drafts* count and **CC Admin → Drafts** include it |

> **Local runner.** `character-creation-local`, `revision-cycle` and `phone-width`
> walk a neonate through the wizard to 2.14 and 2.15 (Review, Submit; the draft
> becomes `submitted`). Separately from 2.13, `submit-refusals` checks the server
> refusing a hand-built sheet that overspends its Starting XP budget (`422`
> `over_xp_budget`). **Manual:** 2.1 to 2.13d, 2.13 included (what each step offers and
> blocks, and the reload and budget-reset exploit itself).

> 2.13 is the budget-reset exploit. Before the fix, reloading let you spend the
> whole budget a second time.

---

## Set 3 — Staff review and approval

| # | Step | Expected |
|---|------|----------|
| 3.1 | As staff: **CC Admin → Drafts** | The submitted draft is listed |
| 3.2 | Open it | Shows **Creation XP budget / Spent / Banks into play** |
| 3.3 | Check the banked figure | Equals unspent budget, capped at **5** |
| 3.4 | If unspent exceeds 5 | A warning says the excess is forfeit |
| 3.5 | **Approve** | Roster character created |
| 3.6 | Open the roster character | Clan and age category are correct, and the sect is the one the player chose (Set 15), not one worked out from the clan |
| 3.7 | Check its XP | `creation_xp` equals the banked figure from 3.3 |
| 3.8 | Approve a draft whose name matches the same player's roster character | Links to it — no duplicate row, existing XP untouched |
| 3.8a | Approve a draft whose name matches another player's or an unlinked roster character | Refused with an error — draft stays submitted, that character untouched |
| 3.9 | Review a draft with an out-of-clan Discipline bought with Starting XP | **Bought with Starting XP** lists it with its cost, an *ST Review Required* badge, and what allowed it (or that nothing does) |
| 3.10 | Review a draft holding loresheet dots its clan cannot take (7.8 makes one) | A warning lists each one, from Freebies or Starting XP, and the clan or clans it is open to. Those rows show *Not open to clan*. **Approve** still works |
| 3.10a | Review the draft from 2.10a, then tick **Storyteller consents to Ingrained Discipline (Auspex)** and **Approve**, and open the player's sheet (Flask sheet and the character app's sheet, sidebar and PDF) | The staff review's Flaws list shows **Ingrained Discipline (Auspex) (•0)**, with no warning. After approval the same name and Discipline show on the sheet views and PDF, and a detail that is not one of the Disciplines is never shown |
| 3.10b | Review a draft whose Ingrained Discipline names a Discipline under 3 dots or outside the clan, or none at all (edit the draft JSON in a dev database: the player's submit would refuse these). Do it for a *submitted* draft and for a *revision requested* one | A yellow *Ingrained Discipline needs a Storyteller's check* warning says which (under 3 dots, not a clan Discipline, a Thin-blood without Discipline Affinity, or none chosen), and the consent box shows beside Approve. The warning is gone once the draft is approved. Approve still works once the box is ticked. To waive the clan limit before approval, use the staff draft editor (3.10g) |
| 3.10c | As the player, try to submit a draft whose Ingrained Discipline names a Discipline under 3 dots, outside your clan (not Caitiff), a Thin-blood without the *Discipline Affinity* merit (or naming Thin-Blood Alchemy), or that holds the flaw twice (edit the draft JSON in a dev database; the creator won't let you) | Submit is refused with a message saying which, and the draft stays a draft. A draft with no Discipline chosen is refused too |
| 3.10d | Approve the same kind of draft **without** ticking the consent box (use a draft with the flaw; the box is also `required`, so clear it in the browser's tools or post the form without it) | Approval is refused with a red message naming the Discipline, and the draft stays *submitted*. After a ticked approval, the approval's audit-log entry says the Storyteller consented to Ingrained Discipline (Auspex). A draft without the flaw shows no box and approves as before. Posting any other value for the box (for example `false`, `0` or `no`) is refused the same way |
| 3.10e | As staff, approve a **sheet import** (a Realm of Darkness upload) whose flaws include Ingrained Discipline, with and without the consent box | The import review page shows the same *Storyteller consents to Ingrained Discipline* box beside **Approve Import** only when the sheet holds the flaw. Without it (or with any other value) approval is refused, a red message appears and the import stays in *sheet review*. Ticked, it approves, supersedes the prior sheet, and the audit log records the consent. An import without the flaw approves without the box, and every approved import writes an audit entry. Note: real Realm of Darkness imports do not carry the Discipline (the import mapping drops `detail`), so the consent label shows no Discipline in brackets. For a character with an Ingrained Discipline power bought with XP (Set 18), the import approval re-marks that power on the new sheet and the review page warns if the import omits it; see 18.14 to 18.16. |
| 3.10f | Open a submitted draft's review page (as staff) in one tab. In another, change the draft before approving: as the player, switch the Ingrained Discipline to another they qualify for (also try one that does not qualify); or as staff in the draft editor, add a second Ingrained Discipline entry. Back in the first tab, tick the consent box and **Approve** | The player's save to a qualifying Discipline works; a non-qualifying one is refused, and the creator shows a red *Your latest change was not saved* message with the reason. Approving from the first tab, which was opened before the change, is refused with *This draft changed since you opened the review; review it again*: the draft stays as it was, no roster character is made and nothing is audited. The same holds for any change to the draft, with or without the flaw, and for sheet imports. After reloading the review page, ticking the box and approving works, and the audit entry names every Ingrained Discipline on the sheet. (A change in the instant between the check and the save is not guarded and is not tested here.) |
| 3.10g | As staff, open a *submitted* draft holding Ingrained Discipline in the staff draft editor (`/st/draft/<id>`, sheet view), and find the flaw under **Flaws**. Pick a Discipline the character is not eligible for (outside the clan, or under 3 dots), **Save**, then **← Review**. Repeat for a *revision requested* draft and a plain *draft* | The flaw has a Discipline list offering **every** known Discipline, not only eligible ones. The save works. The review page still shows the yellow *Ingrained Discipline needs a Storyteller's check* warning for the choice and the consent box, and approval is refused without it. The player's own sheet (**Me** page) has no such list. As the player, saving the same ineligible choice to the draft in review is still refused |
| 3.10h | After 3.10g, open the audit log | The `cc_draft_save` entry for the staff save ends with *detail changes: Ingrained Discipline: Auspex -> Potence* (old and new Discipline). A staff save that changes no detail has no such text, and the entry never holds the sheet |

> **Local runner.** These run in `npm run e2e:local` (the per-step table is in
> [LOCAL_E2E_RUNNER.md](LOCAL_E2E_RUNNER.md#coverage-by-manual-plan-step)).
> 3.1 (a submitted draft is listed for staff, asserted only in `submit-refusals`) and 3.5 (approve) run in several
> specs. 3.2, 3.3, 3.4 and 3.7 run in `review-xp-figures`: five honest neonates, each with a hand-edited spend after
> submit, leave 15, 6, 5, 3 and (overspent) minus 3 XP unspent; the review page's budget, spent and banks figures are
> read as text, the forfeit warning's wording shows at 15 and 6 and is absent at 5 and 3, and the roster's
> `creation_xp` equals the banked figure. 3.6: clan and age in `normalisation` and `tampering`; a chosen sect that
> the clan does not map to (Camarilla and Hecata on a Brujah) in `review-page`. 3.8 and 3.8a run in
> `roster-name-match` (the same player's draft links, in the same and in other capitals; another player's, and a
> character staff added with no player, are refused). 3.10 runs in `review-page` (7.8's two Helena dots on a Brujah,
> with a Toreador control).
> **Manual:** 3.2 to 3.4 for a draft that is not a neonate (an Ancilla or In Memoriam budget) and how the card looks;
> 3.6's Autarkis and None flags (Set 15) and a draft with no sect; 3.8a's two roster characters whose names differ
> only in capitals; 3.9; 3.10 for a dot open to more than one clan; 3.10a to 3.10h.

---

## Set 4 — Revision cycle

| # | Step | Expected |
|---|------|----------|
| 4.1 | Staff: **Request revision** with a note | Draft becomes `revision_requested` |
| 4.2 | As the player, open My Characters | Draft shows "Revision Requested" with the staff note |
| 4.3 | Click **Edit** on that draft, in a browser that has not opened it before | The wizard opens that draft, not a blank or different one |
| 4.3a | Resubmit | Back to `submitted` |
| 4.4 | Staff view | The original note is still visible (deliberate — it keeps ST context) |
| 4.5 | Approve | Roster character created as normal |

> **Local runner.** `revision-cycle.spec.ts` runs 4.1 to 4.5 start to finish with a
> made-up staff user and a made-up player, and checks the one `cc_draft_request_revision`
> audit row. 4.3 is done in a browser context that has never opened the draft.
> **Manual:** the Discord notification a send-back sends, and how the note reads to a
> real player.

---

## Set 5 — In-Memoriam ancilla

> **Closed since 2026-12-02.** The Creation Path step offers only Standard
> Ancilla and the server refuses new In Memoriam submissions. Skip this set until
> `IN_MEMORIAM_OPEN` is turned back on.

The least-covered path. Automation stops at the neonate walk; this is all
manual. Budget is **era-derived**, not the flat 35.

| # | Step | Expected |
|---|------|----------|
| 5.1 | Ancilla → **In Memoriam** (not standard) | Generation and era steps appear |
| 5.2 | Pick eras | Era XP pool matches the sum of era values |
| 5.3 | **Era XP step** — spend part of the pool | Banked and **wasted** shown separately |
| 5.3a | On the Era XP step with Oblivion, open **Oblivion Ceremony** and look at the list | A Ceremony whose prerequisite power you do not hold is greyed out and says "needs X or Y". Buy that power with era XP and it opens up. Remove the power after picking the Ceremony: a warning appears and **Confirm Era XP** is disabled until you remove the Ceremony. Names are matched exactly like the other Ceremony pickers; an oddly spelt hand-edited save is left to the server's 422 at submit (#572) |
| 5.4 | Leave more than 5 unspent | Banked caps at 5; the rest is explicitly wasted |
| 5.5 | Continue to **Starting XP** | Budget equals the **banked** figure (≤5) — *not* the era pool |
| 5.6 | Spend 3 of a banked 5 | 2 remaining |
| 5.7 | Submit and approve | `creation_xp` = 2 |
| 5.8 | Repeat, spending the entire era pool | `creation_xp` = 0 |
| 5.9 | Flaw budget | Generation-derived: 12th gen owes 0, 11–10th owes 3, 9–8th owes 5, plus era bonuses |

> 5.5 is the ordering bug fixed most recently. If Starting XP offers the whole
> era pool (20, 60…) rather than the banked ≤5, the cap is being applied in the
> wrong place.

---

## Set 6 — Name and category normalisation

| # | Step | Expected |
|---|------|----------|
| 6.1 | Create a **Ministry** character, approve | Roster clan reads **The Ministry** |
| 6.2 | Filter the roster by clan | The character appears |
| 6.3 | Create a **Thin-blood**, approve | Roster clan reads **Thin-Blood** |
| 6.4 | Create a **Ghoul**, approve | Age category stays **Ghoul**, not Ancilla |
| 6.5 | Ghoul's XP | `creation_xp` = 0 |
| 6.6 | Start a **Ghoul** | The clan step asks what clan your domitor is, and Basics asks for a domitor, not a sire. No Predator Type step; Disciplines allows one level 1 power |
| 6.7 | Create a **Mortal**, approve | No Clan, Predator Type or Disciplines steps. Roster clan and age category both read **Mortal** |
| 6.8 | Spend Starting XP as a neonate, then switch to **Mortal** | The spending is undone and the draft can be submitted |
| 6.9 | As a **Toreador** neonate, take a **Descendant of Helena** dot (Toreador only) and a **Theo Bell** dot (any clan) on the Loresheets tab of **Freebies**, and buy one of each on the Loresheets tab of **Starting XP**. Go back to **Clan** and pick **Toreador** again | Nothing is removed and no *Removed* notice appears. Advantage Points and Spent are unchanged |
| 6.10 | Now pick **Brujah** | *Removed Loresheet Merits* names the Freebies Helena dot and the Advantage Points it frees. *Removed Loresheets* names the Starting XP Helena dot and the XP it frees. Both Theo Bell dots stay. Advantage Points on Freebies and Spent on Starting XP change by exactly those amounts |
| 6.11 | Hard-reload | Still Brujah, still without either Helena dot |

> **Local runner.** `normalisation.spec.ts` runs 6.1 to 6.5 and 6.7 at the approval end:
> a finished sheet is saved with the clan or age the creator writes (*Ministry*,
> *Thin-blood*, *ghoul*, *mortal*), submitted and approved, and the roster edit form
> and clan filter are read back. It does not walk the wizard's own clan or basics steps.
> **Manual:** 6.6, 6.8, and 6.9 to 6.11.

> The creator and roster spelled these differently. Mis-normalised characters
> are invisible to clan filters and rejected by the bot's own roster endpoint.
>
> 6.9–6.11: the clan step also resets Disciplines, as before. Starting XP
> Disciplines that are no longer in clan can drop out when the purchases are
> replayed, without a notice of their own.

---

## Set 7 — Robustness and tampering

The server no longer trusts the draft's budget. Edit `character_data` via
`PUT /api/cc/characters/<draft_id>` (see TESTING_CHARACTER_CREATION.md), then
approve. Each of those saves writes a `cc_draft_save` audit row, except a refused one (7.10), which writes none.

| # | Tamper | Expected |
|---|--------|----------|
| 7.1 | `cc_xp_budget: 500` on a neonate | Banks at most 5 |
| 7.2 | `cc_xp_budget: 50` on a ghoul | Banks 0 |
| 7.3 | `inherited_xp: 20` | Ignored entirely |
| 7.4 | `clan: "Definitely Not A Clan"` | Roster clan stored blank, not the junk string |
| 7.5 | `age_category: "methuselah"` | Roster age category reads Neonate, but it banks **0** creation XP: an age the app does not know gets no budget, by design |
| 7.6 | Corrupt the JSON entirely | `/cc-admin/drafts` still lists every other draft; the player's own draft list returns that one with `character_data: null` rather than a 500 |
| 7.7 | A draft written before the current schema | Review screen warns "older character-creator format" and lists what it missed |
| 7.8 | On a Brujah, add `"Descendant of Helena: Skin-Deep"` to `merits`, or `{"loresheet_id": "descendant-of-helena", "dot": 1}` to `loresheet_purchases` | Review warns that it is not open to Brujah (Toreador only); approval still works. A `loresheet_id` that does not exist is listed as *could not be checked*, not passed; that draft's approval is refused, because every pick must be in the loresheet catalogue (#479) |
| 7.9 | Set `backgrounds` to `7`, `"x"` or `{}`, or an entry to `{"name": null, "level": 2}`, `[7]`, `{"name": "Allies", "level": "abc"}` or `{"name": "Allies", "level": 2.5}` | The review page opens with a red *Approval is blocked* notice and the Send back form. Approve refuses with a message, the draft stays as it was and nothing reaches the roster. Send back works and writes a `cc_draft_request_revision` audit row. Separately, two entries `Allies` 3 and `allies` 1 approve as one Allies at 3 |
| 7.10 | `PUT` a draft, then `POST` a new one, with a lone surrogate in the body: `"Allies\ud800"` as a background name, in `character_name`, in a nested story field, or as a dict key (send the raw JSON, e.g. with `curl --data`) | `400` with code `unencodable_text` and a message naming the path (for a key, the field name). Nothing is stored (the draft is as it was; no new draft) and no `cc_draft_save` or `cc_draft_create` row is written. A draft already stored this way (dev database) still opens on the review page, the drafts list and the living sheet with a replacement mark, can be sent back, and **Approve** refuses; a sheet import holding one cannot be approved; in the staff sheet editor the textarea shows the escaped `\ud800` (an unedited save is refused) and such a specialty has no Remove button |
| 7.11 | In the staff sheet editor for an approved character, give Athletics both `Jump` and `jump` (edit the JSON), then use **Remove** with the specialty box set to `JUMP`; then `jump`; then `Jump` | `JUMP` is refused with "differ only in case" and nothing changes (no audit row). `jump` removes exactly `jump` and leaves `Jump`; with only one spelling left, a differently-cased request (`JUMP`) removes it. An exact match always wins over a case-insensitive one |
| 7.12 | On a sheet holding the specialty ` Jump ` (padded with spaces; edit the JSON), Remove `Jump`, then repeat with the padded text. Also put `7` and `null` in the Athletics specialty list and add, then remove, another specialty | The padded entry is removed by `Jump` and by the padded text. With `7` and `null` in the list, add and remove both work (a 302 with a success message, not a 500); the non-text entries are left where they were |
| 7.13 | `POST /api/spends` with the bot token and a body whose `powerName` (then `traitName`, `justification`, `characterName`) holds a lone surrogate, e.g. `"Jump\ud800"` (raw JSON via `curl --data`) | `400` with code `unencodable_text` and a message naming the field; no spend request is created and no audit row is written. The same body with clean text returns `201`. The same refusal applies to `POST /api/wiki/page`, `/api/plots/<role_id>/export` and the other routes whose API_ENDPOINTS.md entry lists the `unencodable_text` 400 |
| 7.14 | Approve (single and **Approve selected**) a spend for a character who has no approved sheet (or whose spend category the sheet patch does not handle) | The approval and XP charge stand; a yellow warning says the character sheet was not updated and to check it manually. A spend that does patch the sheet shows no warning |
| 7.15 | `PUT /api/cc/characters/<id>` a draft whose `character_data` holds a wrong-typed field (send the raw JSON): `"attributes": "strong"`, `"disciplines": 7`, `"merits": [null]`, `"skillSpecialties": {"a": 1}`, `"touchstones": [1]`. Submit it, then open its review page as staff (#598) | The page opens (no 500) with a red *This draft's saved data is damaged* notice and no sheet, **no Approve button**, and only **Request Revision** and **Delete Draft**. A hand-built `POST .../approve` (with a fresh `reviewed_fingerprint`) is refused with *Approval aborted: this draft's saved data is damaged*; the draft stays *submitted*, no roster character is made and nothing is audited. Request Revision works and the player can open the draft in the creator. Text that is not JSON, JSON that is not an object, and `"touchstones": "text"` still open as before (an empty or plain draft, not the notice). A database outage on the page is an ordinary error page, never the notice |
| 7.16 | As a player, import a Realm of Darkness export where one rating is text (`"merits": [{"name": "Linguistics", "rating": "two"}]`), then one where an attribute is text (`"attributes": {"strength": "strong"}`) (#599) | The import form comes back with a red message *This sheet could not be imported, and nothing was saved* naming the value (`merits[0] "Linguistics": rating is text ("two"), not a number`, `attributes.strength is text ("strong"), not a number`); no pending import is created, an import already waiting for review is left as it was, and nothing is audited. A normal export, one with extra keys, unrated skills or a skill given as a digit string, still imports and reviews as before |
| 7.17 | In the staff sheet editor (`/roster/<name>/edit-sheet`) for a character with **no** living sheet and no linked player, paste a valid sheet and **Save**; repeat for one with a linked player | The sheet saves (no error page), an audit row *staff_sheet_edit* says it was created by hand, and the editor now shows it. The sheet is not on any player's pending drafts |
| 7.18 | Open the editor on a sheet in two tabs. In tab A change a value and **Save**; in tab B (still the old page) edit the JSON and **Save**, then try **Delete**, a specialty **Add** or **Remove**, and (Low Clan dot 4) **Record pick** | Each action in tab B is refused with a red notice that the sheet changed since you opened it, and nothing is written (no audit row; tab A's change is intact). The refused **Save** keeps what you typed and shows the stored sheet under it; a refused specialty **Add** keeps the skill and specialty typed. Reloading the editor makes the buttons work again. Same for a sheet deleted and re-imported, or created by someone else, while a tab was open |

> **Local runner.** `tampering.spec.ts` runs 7.1 to 7.5 (the edit is the creator's own
> PUT, made after the draft is submitted, and staff approve from the review page) and
> one variant of 7.9, `backgrounds = 7`: the blocked notice, the refused approval, an
> empty roster and a working send back with its audit row. **Manual for 7.9:** the other
> malformed variants (`"x"`, `{}`, an entry with a null name, `[7]`, a text or fractional
> level) and "`Allies` 3 and `allies` 1 approve as one `Allies` at 3". On 7.5 the roster
> reads *Neonate* and the draft banks 0, as the step now says. The same spec checks the
> ownership and role walls: a second player who may create characters gets the ownership
> check's 403 on someone else's draft (read, save, submit, delete), a player the creator
> is not open to gets the rollout gate's `character_creation_disabled`, a player is
> turned away from the staff pages (a redirect or a 403) while a hand-built approve goes
> to login, and an approved draft cannot be edited or deleted.
> `review-page.spec.ts` runs 7.7 (drafts at schema version 3, version 8 and with no version: the
> *older character-creator format* warning with the version and the lines the contract lists
> for what it missed, and approval still works) and 7.8 (a Freebies merit and a Starting XP
> purchase of Helena's dots on a Brujah: both listed, both badged *Not open to clan*,
> approval works; a purchase with an unknown loresheet id: listed as *could not be
> checked*, approval refused). `unencodable-text.spec.ts` runs the request half of 7.10
> (a raw JSON body with a lone surrogate in a background name, the character name, a nested
> story field and a field name: `400` `unencodable_text` on save and on create, nothing stored
> or audited). `damaged-sheet.spec.ts` runs 7.15 (the five wrong-typed fields the step names:
> the red notice, no Approve button, a hand-built approval with the right fingerprint refused
> as damaged, Request Revision working, and a text `touchstones` control that approves).
> **Manual:** 7.6 (a corrupt stored blob needs a database write the app has no endpoint for);
> 7.7 for a version other than 3, 8 and none; 7.8 beyond the Helena dots; 7.10's stored-draft half (what the review
> page, the lists, the sheet, approval, the sheet import and the staff sheet editor do with a
> draft already stored with a lone surrogate); 7.11 to 7.14 (7.13 needs the bot's API token and
> 7.14 spends made through the bot, neither of which exists here; 7.11 and 7.12 would run here
> and are not yet automated); 7.15's non-JSON and non-object stored text and the database-outage page;
> 7.16 (the import form would run here and is not yet automated).

---

## Set 8 — Volume

Use `scripts/generate-test-data.py` (dev only; refuses to run against prod,
and fails closed on any host it cannot confirm is non-production). Everything
it creates is prefixed `ZZTest_`, and `--cleanup` removes exactly that, plus the
`ZZLive_` drafts and characters the live e2e suite leaves behind.

Needs Python 3.10+ — macOS `python3` is 3.9 and fails at import:

```bash
# Dry run first; it makes no network calls and needs no credentials.
./apps/web/venv/bin/python scripts/generate-test-data.py \
  --mode db --characters 50 --claims 100 --spends 100

# Then for real, against dev.
DATABASE_URL=<dev libsql url> TURSO_AUTH_TOKEN=<dev token> \
./apps/web/venv/bin/python scripts/generate-test-data.py \
  --mode db --characters 50 --claims 100 --spends 100 --yes
```

`--mode api` exercises real server-side validation but is paced under the
20/min rate limit, so it is slow for volume; `--mode db` is the fast path.
`--cleanup` requires `--mode db`, because the roster delete endpoint refuses
characters that have claim or spend history.

| # | Step | Expected |
|---|------|----------|
| 8.1 | Generate ~50 characters with claims and spends | Completes without errors |
| 8.2 | Load the staff dashboard and roster | Still responsive; no timeouts |
| 8.3 | Load CC Admin → Drafts with many drafts | Lists without a 500 |
| 8.4 | Approve one generated character | Normal behaviour under load |
| 8.5 | `--cleanup` | Only `ZZTest_` and `ZZLive_` records removed; nothing else touched |

---

## Set 9 — Save and start new

On the creator's landing page (reached through the staff draft editor's sheet
menu; see [CHARACTER_CREATOR_AUDIT.md](CHARACTER_CREATOR_AUDIT.md)), with a
character in progress and its draft saved. Keep the browser's Network tab open.
Technical detail and the audit row:
[TESTING_CHARACTER_CREATION.md](TESTING_CHARACTER_CREATION.md#saving-drafts-the-conditional-put-and-its-audit-row).

| # | Step | Expected |
|---|------|----------|
| 9.1 | Draft is `draft`. **Embrace a new character**, name it, **Save and start new** | A `GET` of the draft, then a `PUT` whose request body has `"expected_status": "draft"`. "Character saved", then a fresh wizard. The old draft has the new name and data |
| 9.2 | Same, with a draft staff sent back (`revision_requested`) | The `PUT` has `"expected_status": "revision_requested"`; saved, fresh wizard, status still `revision_requested` |
| 9.3 | The draft is already `submitted` or `approved` | "Character not saved". No `PUT` is sent. The character and draft id stay in the browser |
| 9.4 | **A submission lands mid-save.** In Chrome DevTools → Sources → XHR/fetch breakpoints, add `/api/cc/characters/`. Press **Save and start new**; resume the paused `GET`; at the paused `PUT`, submit that draft from a second tab (My Characters → **Edit**, then **Submit for Review**), then resume. The creator's own autosave `PUT`s match the breakpoint too; just resume them | `409` in Network. "Character not saved" says the saved copy was not overwritten and the character is still in the browser. No new wizard loads, and "Character saved" never shows. Staff see the draft exactly as the player submitted it |
| 9.5 | After 9.4, reload the landing page | The same character is still there, with its draft id |
| 9.6 | Staff: open a `submitted` draft in the ST editor (`/st/draft/<id>`), change something, **Save** | Saved. Staff can still edit a draft under review. This request has no `expected_status` |
| 9.7 | Open **Audit** after 9.1, 9.2 and 9.6 | One `cc_draft_save` row per successful save, including each creator autosave in between, naming the draft id and its status. None for 9.3 or the 9.4 conflict |

> 9.4 is the only manual way to reach the `409` from the page: the gap between
> the read and the write is milliseconds, so the breakpoint holds it open. The
> automated tests produce it by changing the row between the checks and the
> `UPDATE`.

---

## Set 10 — Background stories (#494)

A neonate with **Contacts •**, **Haven •** and the **Adversary** flaw (plus any
other flaw to fill the flaw budget).

| # | Step | Expected |
|---|------|----------|
| 10.1 | Finish Starting XP | A **Background Stories** step appears before Review & Submit, with one card each for Contacts, Haven and Adversary and their questions. Flaws with no prompt (Creepy, say) get no card |
| 10.2 | Confirm without writing anything | Review & Submit says which stories are missing; **Submit for Review** is disabled; **Go to Background Stories** returns to the step |
| 10.3 | On Contacts, pick a sphere (Police) | The first dot of Police's abilities shows under the picker |
| 10.4 | Write all three, leave Contacts' sphere empty, try to submit | Still blocked: Contacts needs a sphere |
| 10.5 | Pick the sphere, give each background its nickname, submit | Submitted |
| 10.6 | Staff: open the draft in CC Admin | A **Background Stories** card shows each write-up, the picks and dots behind it, and Contacts' sphere with what it can do at that rating |
| 10.7 | Take **Dark Secret** at one dot, then at two | The question changes: the debt and who it is owed to, then how it came about |
| 10.8 | With a draft that has a story background but no write-up, `POST /api/cc/characters/<id>/submit` directly | `422` with `"code": "missing_background_stories"` and the missing groups listed |
| 10.8a | With a draft that has a Haven, Contacts or other main advantage and no nickname, `POST /api/cc/characters/<id>/submit` directly | `422` with `"code": "missing_background_nicknames"`, naming each one |
| 10.9 | Staff: approve the draft, open the character page | A **Background Stories** section shows each write-up with its picks, dots and sphere |
| 10.10 | Repeat with predator type **Sandman** | Sidebar lists **Resources •**; Background Stories asks for a Resources write-up; the review page lists Resources marked *From predator type*; after approval the character has Resources 1 |

> **Local runner.** `submit-refusals.spec.ts` runs 10.2 (Review & Submit names the
> missing stories, **Submit for Review** is disabled, **Go to Background Stories**
> returns to the step, and writing them lets the draft submit) and 10.8 (a `422` with
> `missing_background_stories`; the draft stays a draft and no submit is audited). The
> smoke spec writes the stories for a Sandman neonate (the 10.10 start). **Manual:**
> 10.1, 10.3 to 10.7 and 10.9 (the cards, the sphere picker and the staff and sheet
> displays).

## Set 11 — Loresheet effects (#479)

| # | Step | Expected |
|---|------|----------|
| 11.1 | Freebies: open **Minneapolis**, **St. Paul** or **The Ruby Throat** | Not listed (banned) |
| 11.2 | As Nosferatu, take **The Nictuku** dot 4 (Deathmark) | The dot lists Adversary ••••, a haven split and its bonuses; the sidebar shows Adversary with four dots, and Final's **From your loresheets** lists it as *Flaw: Adversary •••• (the Nictuku) — The Nictuku • Deathmark* |
| 11.3 | In Deathmark's haven split, try 4 in **Cell** | The field stops at 1 |
| 11.4 | Take **Fatima al-Faqadi** dot 2 and leave the split empty; go to Final | "Loresheet choices needed" lists it and Submit is blocked |
| 11.5 | With that choice still open, `POST /api/cc/characters/<id>/submit` directly | `422` with `"code": "missing_loresheet_choices"` |
| 11.6 | Place the dots, add **Allies: Effectiveness** 2 on the sheet too | Background Stories rates Allies by the total, sheet plus loresheet |
| 11.7 | As Gangrel, take **Descendant of Xaviar**, then open **Descendant of Kerwiya** | Kerwiya's dots are blocked: one bloodline per character |
| 11.8 | Staff: open the draft (for the needs-approval line, use a Tremere character holding The Pyramid 3) | **From Loresheets** lists each grant with its source, any needs-approval dot (The Pyramid 3) and any background over 5 |
| 11.9 | Approve | The roster gets the loresheet background dots added to the sheet's, never above 5. Status, Domain and backgrounds marked **place by hand** (e.g. Salvador Garcia 4's Allies) are not added |
| 11.10 | On a draft holding **Minneapolis** dot 1 (saved before the ban, or set through the API), open Starting XP → Loresheets | Minneapolis is listed, marked *Banned on this server*; its held dot can be unticked alone; nothing else changes |
| 11.10a | As staff, ban **Fatima al-Faqadi** (not otherwise banned) at CC Admin → Loresheets with a reason. As the player, on a plain *draft* holding Fatima dot 2 (tamper in a dev database, or pick it before the ban), `POST /api/cc/characters/<id>/submit` | `422` with `"code": "loresheet_banned"`, the reason in `error` and the lines in `problems`; the draft is still a draft and its data unchanged. The audit log has a `cc_loresheet_restriction_set` row for it (#540) |
| 11.10b | With Fatima still banned, `PUT` a *submitted* draft and a *revision requested* draft (set up in a dev database) with Fatima's dot added or kept | `422` `loresheet_banned`, the stored draft unchanged. A `PUT` that removes the dot saves; the same `PUT` as staff saves; an autosave of a plain draft saves |
| 11.10c | Take a Freebies merit by its older bare dot name (a draft saved before dots named their sheet, e.g. **Peacock**) under a banned **High Clan** | Refused the same way, and the staff review shows the warning |
| 11.10c2 | With High Clan banned (tamper in a dev database): submit a plain *draft*, then `PUT` a *submitted* and a *revision requested* draft, each with `predator_type_grants` holding `{"name": "High Clan: Peacock", "type": "merit", "level": 1}`; repeat with `"loresheet_id": ""` or `"loresheet_id": "the-nictuku"` added | Every one is refused `422 loresheet_banned` and the stored draft is unchanged: a supplied id never hides a banned name. The staff review of such a draft already stored shows the ban warning |
| 11.10d | Staff open the submitted draft from 11.10b that still holds the dot | A red *holds loresheets that staff have banned* box lists it; approval is still allowed |
| 11.10f | On a plain *draft* (tamper in a dev database) hold a dot of a loresheet the **catalogue** bans (no staff ban), as a Freebies merit (qualified or older bare name such as `I Was There`) or a `predator_type_grants` entry, e.g. **Annabelle** dot 1 (whole sheet) or **The Week of Nightmares** dot 3 (that dot only), then `POST /api/cc/characters/<id>/submit`; also `PUT` a *submitted* and a *revision requested* draft with the dot added (#568) | `422` `loresheet_banned`, "banned on this server" in `error`, the draft unchanged. Week of Nightmares dot 1 submits. The same `PUT` as staff saves, and staff approval is allowed with the red warning showing |
| 11.10g | Import a Realm of Darkness sheet with a merit named like a banned loresheet dot (e.g. `Annabelle: Intern`, or a dot of a staff-banned loresheet), open **CC Admin → Sheet imports** → the import | A red *This import holds loresheets that are banned* box lists it; approval is still allowed (#568) |
| 11.10e | **Unban** Fatima, then submit the *plain draft* from 11.10a again | Submits. The audit log has a `cc_loresheet_restriction_removed` row. Minneapolis and the other bans 11.1 and 11.10 rely on are untouched |
| 11.11 | As Toreador with **Descendant of Xaviar** held (changing clan in the creator removes it, so set this up on an older draft or through the API), open Loresheets | Xaviar is listed, marked *Gangrel only*; drop its dot, then **Descendant of Helena** can be taken |
| 11.12 | With a loresheet dot held, `POST /api/cc/characters/<id>/submit` on a deploy whose catalogue is missing (local only: delete `app/static/character-app/loresheet-catalog.json` and restart) | `503` with `"code": "loresheet_catalog_unavailable"`; the draft stays saved; staff review shows the catalogue alert and approval is refused |
| 11.13 | Freebies: take **The Book of Nod** (the Chicago sheet) dot 2, *Well-versed*, and submit | Submitted, not refused for the catalogue |
| 11.14 | As Banu Haqim, take **Descendant of Al-Ashrad** dot 5 and submit; open the staff review | The Final page lists *Status ••••• (with the Banu Haqim) [staff add by hand]*, *Flaw: Adversary •••* and the free Ritual; the staff review's From Loresheets card shows Status (•5) with a *place by hand* badge; on approval Status is not added to the roster |
| 11.14a | Take **Anarch Revolt** dot 4 and approve | No *Under ST review* badge; Status ••, Herd •• and Resources •• each carry a "place by hand" badge in staff review; approval adds no Herd or Resources to the roster (staff place them) |
| 11.15 | As a **Gangrel**, take **Bahari** dot 3; then search the picker for **The Red Lady** and open **Descendant of Kerwiya** (Gangrel only) | Bahari 3 has no *Under ST review* badge and adds only its note; The Red Lady isn't listed (banned); Kerwiya dot 4 shows *Banned on this server* and its other dots can still be taken |
| 11.15a | As a Toreador **Ancilla** (the three dots cost 30 Starting XP; a neonate has 15), take **Descendant of Helena** dot 5, **Succubus Club Copycat** dot 1 and **Relics of the Veil** dot 4 (Starting XP), submit and open the draft in staff review | Helena 5 asks for four dots among Resources, Fame and Status and lists a "One per server" note; Copycat lists "One Copycat club per server, separate from Helena's Succubus Club Franchise"; Relics 4 lists the three-Nail cap |
| 11.15b | Open a draft whose Freebies merits include an untagged **The Eternal Arena: Bloody Ancestry** (the dot's old, misprinted name; seed it in a dev draft) and submit | The draft submits; The Eternal Arena 1 applies Champion's Aura (+2 dice to Intimidation against vampires, once per story); staff review doesn't list it as unchecked |
| 11.16 | As a Gangrel, take **Low Clan: Trade Among Equals** in Freebies, choose **Potence** under it, then buy Potence in Starting XP | Potence costs ×5, as with the XP loresheet dot |
| 11.16a | As a Nosferatu with Brawl 1 and no Brawl specialty bought, take **The Nictuku** dots 4 and 5 (place dot 4's haven dots), then open Starting XP → Specialties; approve and open the playable sheet, then roll Strength + Brawl | Starting XP refuses Brawl *Kindred* ("Already known") and any second Brawl specialty; the sheet's Skills lists Brawl *Kindred*; the dice roller offers it once, marked *(Loresheet)*; Merits & Flaws lists *Adversary* read-only, with *Added by loresheet* on hover |
| 11.16b | As a Toreador, take **Fiorenza Savona** dot 3 (Mawla), then buy Potence in Starting XP and submit; open the staff review | The XP table marks Potence *Out-of-clan, allowed by Mawla* (without dot 3 it shows no teacher) |
| 11.16c | As a Malkavian, take **Descendant of the Ankou** dot 2 (Starting XP) and buy an Oblivion power; submit and open the staff review | No Mawla needed; first dot × 5. Review lists it under **Bought with Starting XP** with *ST Review Required* and "allowed by Descendant of the Ankou", and the loresheet grants say "no teacher". The information-power rule is not enforced (no repo data says which Oblivion powers qualify): the review shows a *Loresheet power rules for staff to check* note naming the Oblivion powers held. The note beside the purchase reads *Charged the in-clan price, allowed by Descendant of the Ankou* |
| 11.16d | As a Toreador, take **Descendant of Baron Vollgirre** dot 2 and buy a Protean power; open the staff review | As 11.16c: × 5, no Mawla, flagged, named, and the note says *Charged the in-clan price*. Vicissitude by the second Protean dot is enforced (11.28); the fourth-dot rule is a staff-check note (11.29) |
| 11.16e | As a Brujah, take **Tegyrius the Vizier** dot 4 and buy Auspex; then as a Brujah with a predator type that grants Auspex, buy Auspex 2 | × 5 then × 10. Both are flagged *ST Review Required* and name Tegyrius the Vizier (the loresheet prices it, even when the predator type's Discipline would not be flagged); the grant line says only "in-clan price" |
| 11.16f | As a Gangrel, take **Descendant of Kerwiya** dot 1 and buy Obfuscate; repeat as a Caitiff | Gangrel: × 7, no Mawla asked, flagged and named; the review note says *Out-of-clan, allowed by Descendant of Kerwiya*. Caitiff: × 6, flagged and named; the note says *Charged the Caitiff price* |
| 11.16g | As a Tremere, take **Machinations of Saulot** dot 5, then buy Blood Sorcery and Fortitude | Blood Sorcery is natively in clan: × 5, no flag. Fortitude: × 5, flagged and named, no Mawla |
| 11.16h | Drop the loresheet dot in any of 11.16c–g | The Discipline is blocked again (needs a Mawla, × 7) and its purchase is refunded |
| 11.16i | As a Brujah with a Mawla, take **Low Clan: Trade Among Equals** and look at its choice; pick **Obfuscate**, buy an Animalism power then an Obfuscate power in Starting XP; change the pick to **Animalism**; submit and open the staff review | Celerity, Potence and Presence (the Brujah's own) are greyed out; with no pick Submit refuses (*Some loresheet choices still need making*). Obfuscate costs × 5 and Animalism × 7, then after the change Animalism × 5 and Obfuscate × 7. Review shows *Trade Among Equals: the player chose Animalism* and the same prices. An already-submitted older draft with no pick still prices the first Low Clan Discipline bought and says so on review; an unsubmitted one must pick before it can submit |
| 11.16j | Continuing 11.16i with the pick on **Animalism**, change the clan to **Gangrel** (Animalism is now its own), then open Starting XP and buy Obfuscate | The loresheet shows Animalism greyed with *no longer qualifies*; Obfuscate costs × 7 (or is refused with no Mawla), not × 5; Final lists the choice under *Loresheet choices needed* and blocks Submit; a direct `POST …/submit` returns `422` `missing_loresheet_choices`; staff review says the saved pick no longer qualifies. Pick another valid Discipline: the discount returns and Submit works |
| 11.16k | Submit a draft with a valid Trade Among Equals pick and a Mawla; then, as the player, save it again (PUT) with the pick's `loresheet_choices` entry set to `{"pick": 99}` and the Mawla removed | `422` `missing_loresheet_choices`; the stored draft is unchanged and still prices the Discipline at × 7. The same save from a staff account succeeds. Any open loresheet choice, not only this pick, blocks a player's save to a submitted or revision draft |
| 11.16l | On an approved character who holds **Low Clan: Trade Among Equals** with the pick on Animalism (a clan without Animalism in clan, such as Brujah), open the spend form: choose *Discipline (Out-of-Clan)*, type Animalism, 1 to 2, then type Obfuscate; repeat on the wish list; submit the Animalism one; as staff open the request and approve it | Animalism previews and is quoted at × 5 (10 XP, not 14); Obfuscate stays × 7. The submitted row keeps the category you filed and its cost is 10; the review page says it should be 10 XP and prefills 10; approval charges 10. A sheet with no recorded pick falls back to the first eligible Discipline in its saved Starting XP purchases; only one with neither a pick nor such a purchase, or whose clan now has Animalism as its own, is not discounted |
| 11.16m | On an approved character that bought **Low Clan** dot 4 with XP after approval (so no pick is recorded), as staff open `/roster/<name>/edit-sheet` and find the **Trade Among Equals** card; choose Animalism (a Brujah), **Record pick**; then as the player quote Animalism out-of-clan on the spend form; then as staff **Clear pick**, and try the form with a Discipline the clan already has in-clan, and as a Thin-blood | The card says no pick is recorded and offers only the Disciplines Trade Among Equals can price (not Celerity, Potence or Presence). Recording saves the sheet with an audit row (*staff_trade_among_equals_pick*, naming you and the Discipline) and the quote becomes × 5 (10 XP, not 14). Clearing saves another audit row and the quote returns to 14. The own-clan Discipline and the Thin-blood are refused with a plain message, nothing saved. No XP is charged at any point |
| 11.17 | As a Toreador, open Loresheets | **Low Clan** isn't offered; **High Clan** is. As a Gangrel, the reverse |
| 11.18 | As a Hecata, take **Bankers of Dunsirn** dots 1 and 4 and approve | Mask (••) is marked *place by hand* and not added to the roster; Resources goes up by 3 (never above 5); a dot of another Hecata family (e.g. **Little Siblings**) can't then be taken: one bloodline per character |
| 11.19 | Open Loresheets and look for **Juggler** | Not offered: banned, tied to another city |
| 11.20 | Take **The Circulatory System** dot 5 and put 1 dot in **Spare Plates** | The field shows "0 or at least 2" and the dot stays unfinished; 2 in Spare Plates and 1 in Contacts completes it |
| 11.21 | As a Tremere, expand **Revenant Family: Ducheski** before buying any dot | "Any dot: Retainer •…" is shown; take dot 1 and approve: Retainer goes up by 1 |
| 11.22 | As a Thin-blood, open Loresheets | **The Ashfinders** and **Student of Kirin Taunk** are offered |
| 11.23 | As a Tremere, open Loresheets and search for **Meerlinda** | **Descendant of Meerlinda** is offered with a *Courts of the Damned* badge, and dot 2 can't be taken; as a Lasombra, search for **Marconius** instead. Taking either blocks a second bloodline |
| 11.24 | As a Toreador, take **Ugly** in Freebies, then open **Child of the Angel Michael** (Freebies and Starting XP) | Dot 2 (Stunning) is disabled with "This dot grants Stunning, which clashes with Ugly."; drop Ugly and it can be taken, after which Ugly can't be taken in Freebies and a new Beautiful can't be bought in Freebies or Starting XP |
| 11.25 | As a Toreador, take **Beautiful** in Freebies, then **Child of the Angel Michael** dot 2; separately, buy Beautiful with Starting XP and then take the dot in Starting XP | Both can be taken; the Freebies points and the 6 XP spent on Beautiful stay spent; the sidebar, PDF and playable sheet show Stunning and no Beautiful; dice rolls offer Stunning (+2); drop the loresheet dot and Beautiful returns on the playable sheet; staff review shows the Stunning grant with its note |
| 11.26 | Take **Nashville Sewers** dot 3 and **Plagues of Gehenna** dot 4 (Starting XP or Freebies), write the background stories, submit and open the draft in staff review; then search the picker for **Capone Gang** and **Succubus Club Copycat** | Nashville Sewers adds Side Hustler and Contacts •; in staff review, Plagues of Gehenna's Influence ••••• carries a "place by hand" badge; Capone Gang isn't listed (banned sheets are hidden unless a draft already holds one); Copycat's dots show the one-per-server rule and add only notes |
| 11.27 | As a Ravnos, give the character an Academics specialty, then open **Descendant of Phaedyme**; drop the specialty, take dot 1, and go back to the Skills step | Dot 1 can't be taken at first: "This dot forbids Academics specialties…"; once taken, the Skills step's specialty dialog no longer offers Academics, Science or Medicine, and Starting XP refuses a Medicine specialty |
| 11.28 | As a Toreador, take **Descendant of Baron Vollgirre** dot 2, buy two Protean powers that are not Vicissitude (Eyes of the Beast, Feral Weapons), write the Dark Secret story and open the Review step; then `POST …/submit` directly | Final shows *A loresheet requires a power*: once you know 2 Protean powers, Vicissitude must be one of them; Submit is disabled; the direct submit returns `422` `loresheet_required_power_missing` with that line in `problems`, and the draft stays unsubmitted. Swap Feral Weapons for Vicissitude (Presence 2 stands in for Dominate, 11.30): the alert goes and the submit works |
| 11.29 | Submit a Vollgirre dot 2 draft with Vicissitude and open the staff review; repeat for a Malkavian with **Descendant of the Ankou** dot 2 and two Oblivion powers | Each shows *Loresheet power rules for staff to check*, nothing blocks: Vollgirre's note is the Protean 4 rule (a power with Vicissitude as a prerequisite) and lists the Protean powers held; Ankou's is the perception or information rule and lists the Oblivion powers held. Approval is not blocked, and an approved draft shows neither note |
| 11.30 | As a Toreador **Ancilla** (35 Starting XP) with Presence 2, open Starting XP → Disciplines → Protean with and without **Descendant of Baron Vollgirre** dot 2 (6 XP). With the dot, buy Eyes of the Beast (Protean 1, 5 XP), then check Vicissitude (level 2, Dominate 2) and buy it (Protean 2, 10 XP): 21 of 35 XP so far. Then check, without buying, that Visceral Absorption (level 3, Blood Sorcery 2) is listed with no *Needs* message (buying it, 15 XP, would make 36). For The Heart of Darkness (level 5, Fortitude 2) use a staff-seeded or In Memoriam sheet that already holds four Protean powers | Without the dot Protean is out of clan, and Presence 2 never meets a Dominate or Blood Sorcery amalgam. With it, Vicissitude is bought on Presence 2 and Visceral Absorption is offered; The Heart of Darkness still says *Needs Fortitude 2* (Presence does not stand in for Fortitude) |
| 11.31 | With 11.28's draft in revision, save as the player (PUT) with Vicissitude removed; repeat as staff | The player's save returns `422` `loresheet_required_power_missing` and the stored draft is unchanged; the staff save succeeds, and the review page warns *This draft lacks a power a loresheet dot requires* (a warning only; approval still works) |
| 11.32 | Buy a Discipline opened by **Tegyrius the Vizier** dot 4 (× 5) and one opened by **Descendant of Kerwiya** dot 1 (× 7); open Starting XP, then submit and open the staff review | Starting XP says *Opened by Tegyrius the Vizier* and *Out-of-clan, allowed by Descendant of Kerwiya*. Review notes read *Charged the in-clan price, allowed by Tegyrius the Vizier* (5 XP) and *Out-of-clan, allowed by Descendant of Kerwiya* (7 XP); a Trade Among Equals pick also reads *Charged the in-clan price* |
| 11.33 | As a Toreador, take Vollgirre dot 2 with Eyes of the Beast and Vicissitude (both bought), then `PUT` the draft with `"source": "ingrained"` on Eyes of the Beast and Feral Weapons in place of Vicissitude, and submit | `422` `loresheet_required_power_missing`: the marker does not lower the Protean count. With a real Vicissitude carrying the marker beside Eyes of the Beast, submit works (an Ingrained Vicissitude satisfies the rule). The rule never runs on an approved character |
| 11.34 | Submit a valid Vollgirre dot 2 draft while a second tab saves it without Vicissitude between the checks and the status change (dev only: pause the request in a debugger, or run the pytest in `test_cc_loresheet_powers.py`) | The submit returns `409` `draft_changed_during_submit`; the draft stays a draft with the second tab's sheet and has no `cc_draft_submitted` audit row. Submitting again refuses it with `422` `loresheet_required_power_missing` |

## Set 12 — Merit and flaw details (#482)

Some merits and flaws mean nothing without a subject: the bane, the object, the
phobia. They are listed, with the question each asks, in
`packages/rules/merit_flaw_details.json`. A neonate on Freebies; use a draft you
can edit in a dev database for the tampering rows.

| # | Step | Expected |
|---|------|----------|
| 12.1 | On **Freebies**, take **Folkloric Bane** (flaw, 1 dot) | A text box appears under it, asking *What is the bane?*, marked *Required*. **Confirm** is disabled and a red line under the list says Folkloric Bane needs an answer. A merit with no detail (Beautiful) shows no box |
| 12.2 | Type a bane, click away | Confirm enables (once the flaw budget is met). Leading and trailing spaces are removed when you leave the box; the box stops you at 120 characters |
| 12.3 | Repeat for **Grief Phobia**, **Folkloric Block**, **Remarkable Feature**, **Object of Power** (try 1 then 3 dots) and **Cursed Object** | Each asks its own question. Changing the dots keeps what you typed. Removing the entry (×) removes the box |
| 12.4 | Take a few more from the list: **Prey Exclusion**, **Linguistics**, **Banned From...**, **Addiction**, **Knowledge Hungry** | Each asks its question (the prey, the language, the city, the drug, the subject) |
| 12.5 | Reload the page and return to Freebies | The details are still there |
| 12.6 | Choose predator type **Osiris** and, in its flaw group, take **Folkloric Bane** (or **Folkloric Block**) | A box asking for the bane/block appears under the group; **Confirm** stays disabled until it is filled. After confirming, the pick carries the text. Do the same with **Scene Queen** and **Prey Exclusion (another scene)**. Predator types that grant **Prey Exclusion** outright (Roadside Killer, Consensualist, Grim Reaper, Blood Leech) ask nothing: the grant already says who |
| 12.7 | Clear a detail on Freebies after confirming (or go straight to **Review & Submit** with one empty, via a draft edited in the database) | Review & Submit shows *Merits and flaws need a detail*, naming each, and **Submit for Review** is disabled |
| 12.8 | With a draft holding one with no detail, `POST /api/cc/characters/<id>/submit` directly | `422` with `"code": "missing_merit_detail"`, the entries listed in `missing`, and the draft stays a draft. Also try a blank (`"   "`), a number, a list, and 121 characters: all refused. Exactly 120 is accepted. Do the same for a predator pick (`predatorType.pickedMeritsAndFlaws`) |
| 12.9 | As the player (not staff), with a *submitted* draft and then a *revision requested* one, `PUT` the draft with one of the details blanked | `422` with the same code; the stored draft keeps its detail, and the creator shows *Your latest change was not saved*. The same `PUT` as staff (the draft editor, `/st/draft/<id>`) saves. An ordinary autosave of a plain draft with the box still empty also saves |
| 12.10 | Submit a draft with every detail given, then as staff open it in CC Admin | The Merits & Flaws card lists **Folkloric Bane (Silver) (•1)** and so on for merits and flaws, and a *Picked at the predator type* list shows the Osiris pick with its text. No warning shows |
| 12.11 | Staff: open a draft submitted before this change that holds one of them with no detail (edit the JSON in a dev database) | A yellow *Some merits and flaws have no detail* warning names it. Approval is not blocked (the Storyteller may know the answer) |
| 12.12 | Approve the draft from 12.10 and open the player's pages: the character page, **/player/<name>/sheet**, the character app's sheet, sidebar, and the PDF export | The merit/flaw names read **Name (detail)** everywhere, including the predator pick on the two Flask pages and in the PDF's merit rows. The header on the Flask sheet shows only the predator type's name |
| 12.12a | From the character app, export the character from 12.10 (with Folkloric Bane `Silver` and a detail like `Running water`) to Foundry JSON and to Inconnu JSON | Foundry: the feature names read **Folkloric Bane (Silver)** and so on, descriptions still hold the summary. Inconnu: the trait carries the detail as its subtrait (`Silver`, `Running_Water`; letters and underscores only, long details shortened). An item with no detail exports as before |
| 12.13 | Use a detail of `**bold** @everyone <@123> [x](https://example.com) <script>alert(1)</script>` (type it in the box; or tamper with the JSON) | The box accepts it. Everywhere it is shown (review page, both Flask pages, the character app, the PDF and the wiki stats block) it reads as plain words: the markup, mention and bracket characters (`strip_characters` in `merit_flaw_details.json`) are dropped, no script runs, nothing pings, no link or formatting appears. A detail made only of those characters counts as empty |
| 12.14 | On **Starting XP** → Merits & Backgrounds, find **Linguistics** (not yet on the sheet) | A box asking *Which language?* sits beside it and the **Buy** button is disabled (with the reason) until it is filled. Buy it: the bought list shows the same box, holding what you typed, and editing it there changes the sheet's merit. Go back to **Freebies** and forward again, change an attribute, or Undo and re-buy: the language is never lost. A merit already held (raised from Freebies, with its detail) asks nothing again. Review & Submit does not block once it is given |
| 12.15 | Choose **Osiris**, pick **Folkloric Block** at the predator type (12.6), then open the character app's playable sheet (**Merits & Flaws**) | The flaw is listed as **Folkloric Block (Running water)** with the other predator-type entries, and a pick the sheet also holds under merits/flaws is listed once |
| 12.16 | Legacy draft: in a dev database, take a draft that was *submitted* before this change holding **Folkloric Bane** with no `detail`, and open it as its player in the creator (or `PUT` it as the player without adding a detail) | The save is refused with `422` `missing_merit_detail` and the creator shows *Your latest change was not saved* with the reason, until the detail is added; with it, the save works. Staff opening the same draft see the *Some merits and flaws have no detail* warning and can still approve |
| 12.17 | Type 61 emoji into a detail box, then 119 letters plus one emoji, then paste 130 characters | The first two are accepted whole (each emoji counts as one character; the server agrees on submit). The paste is cut at 120 characters without breaking an emoji |
| 12.18 | Buy **Linguistics** on Starting XP with a language, then in a dev database edit the draft JSON so one Starting XP purchase of it has a `detail` of `***`, none, or a different one from the sheet's merit (a raise with a `from` above 0 is checked the same), and submit, or `PUT` it as the player once submitted | The server refuses with `422` `missing_merit_detail`, naming the Starting XP purchase. Every purchase of one of these must carry a valid detail equal to the sheet entry's, and be recorded as `merit` (`background` for Banned From...). In the creator, raise a merit taken at Freebies (say Object of Power) on Starting XP: you are not asked again, and changing the answer at Freebies or in the bought list changes it everywhere. A matching set submits |
| 12.19 | Staff: open (or import) a sheet whose `backgrounds` holds `Banned From...` with detail `Prague` at 1 dot, and view it on the CC Admin review page, the sheet import review, and in the character app (the playable sheet and the Me page) | Each reads **Banned From... (Prague)**. A detail of `**x** <script>` shows as plain words, and a row with a list as its detail, no name, or not an object does not break the page. (The Flask player pages, `player/character.html` and `player/sheet.html`, do not list `backgrounds` rows from the sheet in this way and are not part of this row; the sheet page already merges them into Merits & Backgrounds through `with_detail`.) (#538) |
| 12.20 | On **Freebies**, take **Baneful Blood** (flaw) and **Inherited Bane** | Each shows a list, not a text box. Baneful Blood offers exactly Lasombra, Malkavian, Ministry, Nosferatu, Ravnos, Salubri and Toreador (the clans its catalogue text allows). Inherited Bane offers the 14 clans, not Caitiff or Thin-blood. Confirm stays disabled until one is picked. Reload: the pick is still there |
| 12.21 | Take **Clan Curse** (flaw) and, as a Thin-blood, **Discipline Affinity** | Clan Curse offers the same 14 clans and Discipline Affinity every Discipline except Thin-Blood Alchemy. Both are **required**: Confirm and Review & Submit stay disabled until one is picked, and a direct submit without one is `422` `missing_merit_detail`. A pick reads **Clan Curse (Banu Haqim)** and **Discipline Affinity (Auspex)** on the review page, both Flask sheets and the character app |
| 12.22 | In a dev database give a draft an **Inherited Bane** with the old free text `Tremere, maybe` and a **Clan Curse** with `Thin-blood`, then open it in the creator, submit and open it as staff | Each list shows its saved value and keeps it selectable (Caitiff and Thin-blood are not offered for a new pick but a saved one loads); submit is accepted; staff see **Inherited Bane (Tremere, maybe)** and **Clan Curse (Thin-blood)**. Nothing is rejected for not being on the list |
| 12.23 | On the character app's sheet (free or XP mode) open **Add a merit** and choose **Linguistics**, then **Add a flaw** and choose **Clan Curse** and then **Hopeless Addiction**; then on the **Custom** tab type `linguistics` (any case) | Linguistics asks *Which language?* and **Add** stays disabled until it is answered. Clan Curse shows a clan list and also waits. Hopeless Addiction shows **Rating: 2** (no clickable pip) and asks the drug. The Custom name `linguistics` shows the same language box, **Add** waits for it, and the merit is stored as **Linguistics**. A merit that asks nothing (Hidden Armory) is added at once as before |
| 12.24 | Approve a **Sandman** character (grants **Resources**) and a **Cleaver** character (grants the **Dark Secret** flaw), and an **Osiris** character who picks **Folkloric Block** (answer `Running water`) at the predator step. Open each wiki page's stats block | The **Merits & Backgrounds** line includes **Resources** for the Sandman and the **Flaws** line **Dark Secret** for the Cleaver (predator grants carry no detail). The Osiris **Flaws** line reads **Folkloric Block (Running water)**. An entry also held under the sheet's own lists appears once |
| 12.25 | Open a draft whose `loresheet_choices["low-clan:4:1"]` is `{"pick": 1.5}` in the creator and as staff | Both treat the Trade Among Equals choice as open, with no discount, and say the saved choice is not valid (creator: *"the saved choice is not valid"*; staff: *"the saved pick is no longer valid"* on the review page; the creator's `savedPickIndex` and the server's `pick_index` read a pick by the same rule). A `1.0` reads as `1` once the browser parses the draft, and the server takes an integral float as the same pick (#581), so a `{"pick": 1.0}` is accepted as option 1 by both |
| 12.26 | As staff, open a draft holding a flaw on the required-detail list (Folkloric Bane) in the staff draft editor (`/st/draft/<id>`), change its detail box (and one picked at the predator type, and a merit bought with Starting XP such as Linguistics, if the draft has them), **Save** | The same box or clan/Discipline list the player sees sits under each entry. The change saves, shows on the sheet and review page, and for a Starting XP merit the sheet and its purchase agree (no *different detail* warning on the review page); clearing the box clears both, and a rating staff set by hand stays. A player who opens their own draft at `/st/draft/<id>` gets no such boxes. The audit entry names the change (3.10h) |
| 12.27 | As a player whose character has an approved sheet, import a Realm of Darkness export with an **Ingrained Discipline** flaw and a **Linguistics** merit, then as staff open the import in CC Admin | The review shows a *Merit and flaw details* card with a Discipline list for Ingrained Discipline and a text box for Linguistics. The consent label reads *Storyteller consents to Ingrained Discipline* with nothing in brackets. The export carries no detail, so the sheet lists both without one (#532) |
| 12.28 | Pick **Auspex** and type `French`, then **Save details** | *Details saved.* The consent label now reads *(Auspex)*, the summary shows **Ingrained Discipline (Auspex)** and **Linguistics (French)**, and the audit log has a `sheet_import_detail_set` entry such as `flaws[0] Ingrained Discipline (rating 0): none -> Auspex` (#532) |
| 12.29 | Before 12.28, keep a second review tab open; after saving in the first tab, press **Approve Import** in the second | Refused as changed since you opened it; the import stays pending. Reload, tick consent and approve: the player's character page and sheet show **Ingrained Discipline (Auspex)** (#532) |
| 12.30 | Save with the Discipline list left on *Choose a Discipline* and the text box blank, then with a text box holding only `**`, then with a forged `detail_flaws_0=Bogus` post | Blank: *No detail was changed.* The other two are refused with a message and nothing is written, none of them audited (#532) |
| 12.31 | Import a sheet with two **Linguistics** merits at different ratings, give them French and German, save, then swap the two and save again | The swap is saved and the sheet shows the new order. The audit entry names each entry, e.g. `merits[0] Linguistics (rating 1): French -> German; merits[2] Linguistics (rating 3): German -> French` (#532) |
| 12.32 | Open the same pending import in two tabs. Save **Auspex** in the first, then choose **Potence** and save in the second | The second save is refused as changed since you opened it, with nothing written and no audit entry; Auspex stays. Reload the second tab and save again, and it works (#532) |

> **Local runner.** `submit-refusals.spec.ts` runs the server half of the missing-detail
> refusal: a Folkloric Bane flaw with no detail is `422` `missing_merit_detail`, the draft
> stays a draft and nothing is audited. **Manual:** every other Set 12 step (the detail
> boxes and lists, display on the review page, sheets and PDF, and the staff editor).

## Set 13 — Flaws linked to their background (#264)

A flaw such as Creepy modifies one background (Haven). The creator stamps a
`background` field on the flaw whenever the draft is saved, and the coterie
donation shows what a donated background comes with. Links come from the
catalogue's categories: Haven, Mask and Fame flaws link to that background;
flaws that exclude it (No Haven, Destitute, Disliked, Despised) and flaws in
broader categories (Enemy, Adversary) never do. Only the catalogue links a
flaw: a link added any other way is removed on the next save. A neonate; use a draft you
can edit in a dev database for the tampering rows.

| # | Step | Expected |
|---|------|----------|
| 13.1 | On **Freebies**, take **Haven** (2 dots) and the flaws **Creepy** and **Haunted** | Both are accepted as before. In the saved draft JSON (`/api/cc/characters/<id>`), each flaw carries `"background": "Haven"` |
| 13.2 | Take **Enemy** and **Adversary** | Neither carries a `background` |
| 13.3 | Take **Creepy** with no Haven, then add **Haven** with Starting XP | Creepy has no link until Haven is on the sheet, then gains `"background": "Haven"` on the next save. Removing Haven again removes the link |
| 13.4 | Choose predator type **Trapdoor** (it grants Haven •) and, in its second group, pick **Creepy**; with no Haven bought | After Confirm, the saved draft's `predatorType.pickedMeritsAndFlaws` Creepy entry carries `"background": "Haven"` and keeps its other fields. Switch to a predator type with no Haven: the link is gone. A Haven from a loresheet dot counts the same |
| 13.4a | Take **Known Corpse** and **Known Blankbody** with and without **Mask** (the creator saves Mask under `merits`, not `backgrounds`, so check the draft JSON there); take **Disliked** and **Despised** with **Influence** held (they exclude it, so the picker refuses) and without | Known Corpse and Known Blankbody link to Mask only while Mask is on the sheet, and a Mask donation pre-fills them. Disliked and Despised never carry a `background` |
| 13.5 | Approve the draft (with Trapdoor's Creepy and a bought Haven flaw both present), then open the character app's playable sheet, **/player/<name>** and **/player/<name>/sheet** | Under Flaws, **Creepy** and **Haunted** read *on Haven*; Enemy shows nothing extra. Trapdoor's **Creepy**, listed under *Predator Type Picks* on the two Flask pages and with the flaws in the character app, reads *on Haven* too |
| 13.6 | In a dev database, edit the approved draft so Creepy's `background` is `Mask`, `["Haven"]`, `7` or `<b>Haven</b>` | No page shows a link for it; nothing errors, and the flaw is still listed |
| 13.6a | In a dev database, give an approved draft's `flaws` or `predatorType.pickedMeritsAndFlaws` entries with a list, object, `null` or blank `name`, a non-object entry, or make `flaws` a string; also add a flaw `creepy` beside Trapdoor's `Creepy` | The coterie manage page and the coterie page still load; the malformed entries are ignored, and Creepy is listed once in the notes prefill |
| 13.7 | In a coterie you belong to, request to donate **Haven** | Your pending request on the coterie page reads *Comes with: Creepy (1), Haunted (1)*. Resources, with no linked flaws, shows no such line |
| 13.8 | As staff, open **Manage** for that coterie | The pending Haven row's **Flaw Notes** box is pre-filled with `Creepy (1), Haunted (1)` and stays editable; Resources' box is empty |
| 13.9 | Approve Haven leaving the notes as they are | The coterie pool lists *Haven flaw(s)* (0 dots) with those notes. The character's sheet still lists Creepy and Haunted: donating does not move them |
| 13.10 | Repeat 13.7 to 13.9, clearing the box before approving | Approved with no flaw entry added |
| 13.11 | Legacy sheet: donate a Haven from a character approved before this change, or imported from Realm of Darkness | The Flaw Notes box is empty and staff type the flaws by hand, as before |

## Set 14 — Merit and flaw restrictions (#485)

Staff can ban, cap or flag a merit or flaw in **CC Admin → Merit & Flaw
Restrictions**, like loresheet bans. Defaults apply with nothing stored
(`packages/rules/merit_restrictions.json`): **Object of Power** is capped at 2 dots
and every item in the **Cult** category is flagged. A ban and a cap bound what the
player *chooses* (Freebies, Starting XP, predator-type picks); what a predator
type or loresheet dot grants outright is exempt. Whoever submits is held to them (a
staff member's own character too); staff saves in the draft editor and staff approval
are exempt.
A neonate; use a draft you can edit in a dev database for the tampering rows,
and a staff account plus a separate non-staff player account.

| # | Step | Expected |
|---|------|----------|
| 14.1 | As staff, open **CC Admin → Merit & Flaw Restrictions** | Lists **Object of Power** *Capped at 2* and every Cult merit and flaw (Apocryphal Texts … Yearning, 22 in all) *Flagged*, each marked *Default*. Cursed Object is not listed. Nothing needed saving for them to show |
| 14.2 | As the player, on **Freebies** → Merits & Flaws, find **Object of Power** | Ratings 1 and 2 can be taken; 3 is disabled, with *Limited to 2 dots at character creation.* under it. **Cursed Object** is unrestricted. Do the same for **Starting XP → Merits & Backgrounds**: only 1 and 2 are offered, and with 2 held the row says why nothing more can be bought |
| 14.3 | Take a Cult merit (say **Gardener**) and a Cult flaw (**Empty**) | Both are accepted with a note *Staff will review this…*. On **Review & Submit** a blue *Staff will look at these* box names them. Submit works |
| 14.4 | As staff, open that draft | A blue *Flagged for staff review* box lists Gardener (with its dots) and Empty with the reason. Approving asks for the *I checked the restrictions* tick, and the audit entry records it. The same tick is on an XP purchase (pending list and its own page) and a sheet import; bulk approval skips such a purchase |
| 14.5 | As staff, **ban** **Beautiful** with a reason, **cap** **Contacts** at 2, then set **Gardener** to *allow* | Each saves ("saved." flash), shows the right badge and *Staff* source, and the audit log has a `cc_merit_restriction_set` row each. Reload the creator as the player: Beautiful's ratings are all disabled with your reason; Contacts stops at 2; Gardener has no note |
| 14.6 | The cap form: try a cap of 0, 4 on Object of Power (max 3), `abc`, blank, and an item name that is not a merit | Each is refused with a message and nothing is stored. A cap equal to the item's maximum is accepted |
| 14.7 | A player holding Beautiful (taken before the ban) opens Freebies | The note says *Remove it to continue.*, Confirm is disabled until it is removed (× works). A pick over a cap says *Lower it to continue.* |
| 14.8 | As the player, `POST /api/cc/characters/<id>/submit` for a draft holding Object of Power at 3 dots (tamper in a dev database), then one holding a banned item | `422` with `"code": "merit_over_cap"` / `"merit_banned"`, the lines in `problems`, and the draft stays a draft. Object of Power at 2 submits. A ban outranks a cap for the code when both apply |
| 14.9 | As the player, `PUT` a *submitted* and then a *revision requested* draft with a banned or over-cap item added | `422` with the same codes and the stored draft unchanged. The same `PUT` as staff saves, and so does an ordinary autosave of a plain draft |
| 14.10 | A predator type that grants a restricted item outright (ban it, e.g. a predator-granted Resources), then submit | Not refused: grants are exempt. A predator-type *pick* of a banned item (try **Folkloric Bane** on Osiris after banning it) is hidden in the picker with *Not available at character creation:* and refused by the server if tampered in |
| 14.11 | Staff: open a draft submitted before a ban or cap that holds a now-restricted item | A red *holds merits or flaws that are not allowed at character creation* box lists each; approval is still allowed |
| 14.12 | Staff: **Reset to default** on Object of Power after changing it; **Lift default** on it | Reset brings the 2-dot cap back. Lift (an *allow* row) removes the cap: the creator offers all three dots. Reset again to restore |
| 14.13 | As a non-staff player, open `/cc-admin/merit-restrictions` and `POST` its `/set` and `/reset` routes | Redirected to log in; nothing changes |
| 14.14 | Cap **Enemy** at 1, then choose the **Extortionist** predator type | The Police/Victim Enemy choice (2 dots) is not offered; the note *Not available at character creation: Enemy (limited to 1 dot…)* says why, and the player is not stuck. Staff approval of a draft holding Enemy 2 still works |
| 14.15 | As staff, submit your own draft holding Object of Power at 3 dots | `422 merit_over_cap`: submit applies to everyone. A staff `PUT` of the same sheet to a submitted draft saves |

## Set 15 — Sect choice (#483)

The player chooses a sect on the **Clan** step: Camarilla, Anarch, Hecata,
Autarkis or None (NA), the same list the roster and the bot use. Approval saves
that choice. It used to work the sect out from the clan, which disagreed with
the creator's own clan headings (a Brujah was filed Anarch, a Lasombra
Camarilla). The headings now say where each clan is *usually found*; they
decide nothing.

Two choices are allowed but flagged. **Autarkis** needs staff approval: the
player is told, submit is not blocked, and the staff review page flags it.
**None (NA)** is flagged on review as *Unaligned — check with staff*. A draft
with no sect (made before this) falls back to the old clan-derived value, and
the review page says so. Mortals are not asked.

You need a neonate, a staff account and a separate non-staff player account. The
tampering rows need a draft you can edit in a dev database.

| # | Step | Expected |
|---|------|----------|
| 15.1 | As the player, open the **Clan** step | A *Your sect (required)* row of five buttons sits above the clan list. The headings read *Usually found in the Camarilla*, *Usually found among the Anarchs* and *Usually independent / Thin-Blood*, and a line says the sect is the player's choice |
| 15.2 | Click a clan without choosing a sect | You move on, and a yellow *Choose your sect* notice says it is still to choose |
| 15.3 | Walk to **Review & Submit** with no sect | A yellow *Choose your sect* box with **Go to Clan**; **Submit** is disabled. The link returns to the Clan step. Choose **Anarch**, go back to Review: the box is gone and Submit works |
| 15.4 | Choose **Autarkis** | A note under the buttons says it needs staff approval and staff decide at review. Review & Submit shows a blue *Sect: Autarkis* box, and Submit still works |
| 15.5 | Choose a Brujah and **Camarilla** (and a Lasombra and **Anarch**) and submit, then, as staff, open the draft | The overview shows the chosen sect, with no *derived* badge |
| 15.6 | As staff, open a submitted draft whose sect is **Autarkis** | A yellow *Needs staff approval* box and a *needs staff approval* badge on the sect. **Approve** still works; the box is gone once the draft is approved or sent back |
| 15.7 | **Approve** the draft from 15.5, then open the roster character | The roster sect is the one the player chose, not the clan's old default. The approval's audit entry says `sect Camarilla (chosen)` |
| 15.8 | As the player, `POST /api/cc/characters/<id>/submit` for a draft with no sect, then with `"sect": "Sabbat"` (tamper in a dev database; the creator won't let you) | `422` with `"code": "sect_missing"` then `"sect_invalid"`, and the draft stays a draft. A mortal draft with no sect submits |
| 15.9 | As the player, `PUT` a *submitted* and then a *revision requested* draft that has a sect, with the sect removed, then set to `Sabbat` | `422` `sect_missing` / `sect_invalid`, the stored draft unchanged. A `PUT` changing it to another listed sect saves. The same `PUT` as staff saves |
| 15.10 | Legacy: as staff, open a *submitted* draft with no sect at all (remove it in a dev database) | A grey *No sect was chosen* box says approval will save the clan-derived sect, and the sect shows with a *derived from clan* badge. Its player can still save it; resubmitting after a revision request needs a sect. **Approve** saves the derived one and the audit entry says `(derived)` |
| 15.11 | Approve a draft linked to an existing roster character whose sect is different | The roster character keeps its sect (approval only fills in a new roster row) |
| 15.12 | As staff, approve a **sheet import** (Realm of Darkness upload) for an existing character | No sect is asked for, and the roster character's sect is unchanged |
| 15.13 | As staff, open a submitted draft whose sect is **None (NA)** | A yellow *Unaligned — check with staff* box and a matching badge on the sect. Autarkis' *needs staff approval* wording does not appear. Approval is not blocked; the box is gone once the draft is decided. In the creator, choosing None shows a note that staff will check it, and the button reads *None (NA)*, as in the bot's wizard |
| 15.14 | As the player, on a *submitted* draft with a sect: `PUT` it as `age_category: "mortal"` with no sect (accepted), then `PUT` it back to `neonate` with no sect. Repeat on a *revision requested* draft, and on a submitted **mortal** draft that never had a sect | The move back to a non-mortal age with no sect is refused with `422` `sect_missing` and the stored draft is unchanged; with a sect it saves. Going non-mortal always needs a sect, whatever the draft held before. A staff `PUT` is exempt |
| 15.15 | Edit a draft in a dev database so its clan is a number, a list or `null` (`"clan": 7`), then open its review page, **Request revision**, and **Approve** it | The page renders, the draft can be sent back, and approval files the character with a blank clan rather than failing |

## Set 16 — Mystic of the Void (#481)

The 1–2 dot merit **Mystic of the Void** counts chosen Oblivion powers as known
for Oblivion Ceremony prerequisites. One dot: exactly one power, any clan. Two
dots, Hecata and Lasombra only: exactly three. Each power must be an Oblivion
power the character does not know, of a level at or under their dots in
Oblivion, and distinct. By owner ruling it may be taken with no Oblivion dots
(nothing can be chosen, staff are flagged), powers with amalgam prerequisites
(Arms of Ahriman, Fatal Prediction, Passion Feast) may be chosen with no
prerequisite check since the merit only counts toward Ceremony prerequisites,
and Umbrous Clutch (Sabbat-restricted) may be chosen with a staff flag.
Replacing a chosen power after approval is a Storyteller sheet edit.

You need a neonate Hecata or Lasombra with three Oblivion powers, a Brujah (or
any other clan) with at least one, a Brujah with none, a staff account and a
separate non-staff player account. The tampering rows need a draft you can edit
in a dev database.

| # | Step | Expected |
|---|------|----------|
| 16.1 | As the Brujah with Oblivion, on **Freebies** find **Mystic of the Void** | The **1** button works; **2** is disabled, its tooltip and a note say *Two dots is for Hecata and Lasombra only*. Click **1**: a list of Oblivion powers appears, offering only those of a level at or under your dots that you do not know. Tick one: the rest lock until you untick it. Confirm is disabled, with a red message, until exactly one is chosen |
| 16.2 | As the Hecata (or Lasombra), take the merit at **2** | Both buttons work. Choose three powers, no more; a fourth is locked. Lower it to **1**: the first power is kept. Raise it again: you choose two more. Confirm needs exactly three at two dots |
| 16.3 | As the Brujah with **no** Oblivion, look at the merit on **Freebies** and on **Starting XP** (Merits & Backgrounds) | Both buttons work (the two-dot one only for Hecata and Lasombra). A yellow note says no power can be chosen and you may still take it. Taken, it holds no powers, the picker shows the same note, Confirm and Review & Submit are not blocked and submit succeeds. Buying a power in Oblivion later (or picking one while holding none, in a tampered draft) brings the exactly-N rule back, and a power held with 0 dots is refused (`mystic_power_too_high`) |
| 16.4 | On **Starting XP**, buy Mystic of the Void as the Hecata (**1** or **2**), without choosing powers | The bought list gets a *Mystic of the Void* picker below it. Review & Submit shows *Fix Mystic of the Void* and **Submit** is disabled until the powers are chosen. Choose them there, reload the draft, and they are still chosen. Raise a Freebies one-dot merit to two with Starting XP: the powers chosen at Freebies stay and you pick two more |
| 16.4a | As the Hecata or Lasombra, take the merit at **1** on Freebies, raise it to two dots on Starting XP and choose three powers, then go back to **Freebies** | The Mystic of the Void card shows the three powers (picker at two dots), no red message appears and Confirm works. Take an unrelated merit, Confirm, and return to Starting XP: the three powers are still chosen and nothing is asked again |
| 16.5 | With one dot and a power chosen (say Ashes to Ashes), open **Starting XP**, Rituals tab (the Ceremonies step comes before Freebies, so the merit is not chosen yet there) | A Ceremony whose prerequisite is that power (The Gift of False Life) can be bought as if you knew it. Without the merit it shows *Needs Ashes to Ashes*. Untick the power under Merits & Backgrounds and a Ceremony bought on it is dropped, unless you also bought the power itself, in which case the Ceremony stays |
| 16.6 | With that merit and pick, go back to **Disciplines** and learn the chosen power (or buy it on Starting XP) | Freebies, and Review & Submit, say *You already know Ashes to Ashes*; the pick stays on show, ticked, with the reason, and no longer counts toward Ceremonies. Untick it, choose another, and the blocks go. Submit is refused until then |
| 16.7 | Change the clan (Hecata to Brujah) while holding the two-dot merit, or drop an Oblivion power the pick needed | The same red messages (*Hecata and Lasombra only*, or *Shadow Cast is level 2 and you have 1 dot*). Nothing is cleared silently |
| 16.8 | As the player, `POST /api/cc/characters/<id>/submit` for drafts edited in a dev database: no powers; two powers at one dot; one at two dots; two dots as a Brujah; a power you know; a level-4 power with 3 dots; the same power twice; `"powers": "Ashes to Ashes"`; a number as an entry; a power with no Oblivion dots at all | `422` each time, with `code` one of `mystic_wrong_count`, `mystic_clan_limit`, `mystic_known_power`, `mystic_power_too_high`, `mystic_duplicate_power`, `mystic_unknown_power`, every problem in `problems`, and the draft stays a draft. A staff member submitting their own draft is refused too. The same draft with the merit and an empty list and no Oblivion dots submits (16.3) |
| 16.9 | As the player, `PUT` a *submitted* and then a *revision requested* draft with the merit and a wrong power list (as 16.8). Then `PUT` a valid one. Then do the same as staff | `422` with the same codes and the stored draft unchanged; the valid one saves. The staff `PUT` saves whatever it holds. A `PUT` to a plain *draft* is not checked (autosave) |
| 16.10 | As staff, review a submitted draft holding the merit | The Merits & Flaws card lists *Mystic of the Void: Oblivion powers counted as known for Ceremony prerequisites* with each power and its level, and *n chosen, n expected*. A power that no longer qualifies, or none chosen, has a *Not valid* (or *None chosen*) badge with the reason, and a yellow *Mystic of the Void needs a Storyteller's check* box appears while the draft awaits a decision. It never blocks **Approve**, which asks only for the *I checked the restrictions* tick every cult merit has. Names with HTML or markdown show as plain text. A blue *Flagged for staff review* box says *Mystic of the Void taken with no Oblivion dots — check with staff* for a 0-dot merit and *names Umbrous Clutch (Sabbat-restricted) — check with staff* when it is among the powers; both show only while the draft awaits a decision and never block Approve. Arms of Ahriman, Fatal Prediction and Passion Feast are accepted with no prerequisite check |
| 16.11 | Approve a draft with the merit (tick *I checked the restrictions*), then open the player's sheet, and its Ceremony picker (Add Ceremony) | Approval works. The sheet's ceremony list treats the chosen powers as known for prerequisites. To replace a power later, edit the sheet (the Storyteller's **Edit sheet** JSON): a new player flow is not built |
| 16.12 | Edit a draft in a dev database so `powers` is a string, a number, an object, or a list holding `null`, `3`, `{}` and `"<script>alert(1)</script>"`, and open its review page, the creator and Review & Submit | No page fails. The review page escapes everything and flags the entries; the creator shows them as removable invalid picks |
| 16.13 | Approve a draft holding the merit with powers chosen (tick *I checked the restrictions*), then open the player's character page and sheet page (`/player/<name>` and `/player/<name>/sheet`), the staff view of the same, a pending sheet import in CC Admin, and download the PDF from the creator | Each web page shows *Mystic of the Void powers:* under the merits, each with its level (*Ashes to Ashes (L1)*); nothing shows for a sheet without the merit or with no powers. The PDF's merit row reads *Mystic of the Void (Ashes to Ashes): …*. The character's Chronicle Wiki stats block (after the next sync) gets a *Mystic of the Void:* line. With the 16.12 shapes none of them fail, and markup or mentions in a name are cleaned |
| 16.14 | As a Brujah with Oblivion 1 holding only Shadow Cloak and Mystic of the Void (one dot) choosing Ashes to Ashes, give a draft (dev database) `ceremonies` holding *The Gift of False Life*, and `POST /api/cc/characters/<id>/submit` | Submits: the Mystic pick opens the Ceremony. Remove the merit and submit a fresh copy: `422` with `"code": "ceremony_prerequisite_missing"` and `problems` of *The Gift of False Life needs Ashes to Ashes.* The draft stays a draft |
| 16.15 | Same, with *Knowing Stone* (Ashes to Ashes **or** The Binding Fetter) and a character holding only The Binding Fetter; then one holding neither; then *Maw of Ahriman* (no prerequisite) with no Oblivion power at all | The first submits (any one is enough); the second is refused naming both powers; the third submits |
| 16.16 | Put a Ceremony with no known prerequisite in a draft three ways: in `ceremonies`; as a `cc_xp_purchases` entry `{"kind": "ceremony", "name": ...}`; as an `in_memoriam.era_xp_spends` entry `{"category": "ceremony", "ceremony_name": ...}`. Try the names in other case and with spaces around them | Each is refused `ceremony_prerequisite_missing`. A custom Ceremony (a name not in the core list, any `prerequisitePowers`) is not refused, and a core name with `"isCustom": true` and an empty `prerequisitePowers` is still refused |
| 16.17 | `PUT` a *submitted* and then a *revision requested* draft adding an unqualified Ceremony (as the player); then one that removes it; then the first again as staff | `422` `ceremony_prerequisite_missing` and the stored draft unchanged; the removal saves; the staff `PUT` saves. A `PUT` to a plain *draft* is not checked (autosave), and if a submit lands first that save is `409` |
| 16.18 | As staff, review a submitted draft holding an unqualified Ceremony (16.17, staff save) | A red *holds Ceremonies whose prerequisite power it does not know* box lists each one. **Approve** still works. An approved character holding one shows nothing and is not changed |
| 16.19 | `ceremonies`, `cc_xp_purchases` and `era_xp_spends` each set to a string, a number, an object, or a list holding `null`, `3`, `{}` and a name that is not a string; submit and open the review page | `422` or success as the real Ceremonies decide, never a 500; the review page renders |
| 16.20 | On the player's page, request *Mystic of the Void* with XP: as a Lasombra at 1 then 2 dots, and as another clan at 2 | The form asks for one power, then three. Two dots replaces one on the sheet; another clan is refused two. Reversing the second dot puts the first power back |
| 16.21 | Add a *Haven* to the wish list and submit it from there | The spend form opens filled in and asks for a nickname; once submitted the item leaves the list |
| 16.22 | Import a Realm of Darkness sheet over one with nicknamed Havens and a linked Library | The import's review lists what it cannot keep; the rest shows on the approved sheet |
| 16.23 | On the spend form choose Skill and type one the sheet holds at 3. Switch the category to Loresheet, then back to Skill. Raise New Dots to 5 and leave the trait field again | Current Dots says 3 and New Dots 4. On Loresheet New Dots is 1, and back on Skill 4 again. Your 5 stays |
| 16.24 | Approve a character from the creator, then open Edit Sheet and add a specialty | The specialties from creation are listed, and all of them are on the sheet afterwards |
| 16.25 | On the spend form request a Haven without a nickname | A red line says nothing was sent. It goes when you type one |
| 16.26 | On Edit Sheet, under What Belongs to What, add "Resources 2" from a loresheet; then press View Sheet on the roster page | It is Resources with 2 dots, under that loresheet |
| 16.27 | In the creator, buy a loresheet dot with Freebies, then open the same loresheet under Starting XP | The dot is greyed out and says you already have it, bought with Freebies. The other way round works the same |
| 16.28 | In the creator, take Beautiful with Freebies, then open the merits under Starting XP | Stunning says it replaces Beautiful and costs 6 XP. Bought, only Stunning is on the sheet. Undo brings Beautiful back |
| 16.29 | On the spend form of a character with Beautiful, choose Advantage and type Stunning. Submit, approve, then reverse it | Current Dots says 2, New Dots 4, cost 6 XP. Approved, Stunning is listed and Beautiful is gone. Reversed, Beautiful is back |
| 16.30 | On the spend form ask for a loresheet dot the sheet already has | It is refused and says the character already has it |
| 16.31 | As staff, set a character who is in a coterie to Deceased, then use Delete Character on their roster page. Remove them from the coterie and delete again | The first try keeps them and names the coterie. The second deletes them. While they are Active, the page says to change the status first |

## Set 17 — Optional coterie pick (#395, #429)

On **Review & Submit** a player may say which coterie they plan to join, say
they plan to form a new one (with a proposed name), or skip. It is a note for
staff: stored in the draft as `coterie_plan` (`mode`, `name`, `note`) and shown
on the staff review page. It never blocks a submit, and nothing acts on it: no
coterie membership, no dots, no background donation. Staff link the membership
themselves. The list of coteries to join holds only active coteries with a
public Chronicle Wiki page (the atlas rule), names only; a player may type any
name. Choosing *join* or *form* and leaving the name empty stores nothing, so
after a reload the section reads *No coterie for now* again.

A player's saves (the first autosave `POST` and every later `PUT`) are cleaned
on the server. Staff-only and import writers (the sheet editor, sheet imports,
spend patches, approval) take no coterie pick from a player, and the review
page normalises whatever is stored each time it reads it.

You need a staff account, a separate non-staff player account, one active
coterie with a public wiki page, and one active coterie without. The tampering
rows need a draft you can edit in a dev database.

| # | Step | Expected |
|---|------|----------|
| 17.1 | As the player, reach **Review & Submit** | A *Coterie (optional)* section sits above *Notes to Storytellers*, on *No coterie for now*, with no name field. **Submit** works |
| 17.2 | Choose *I plan to join a coterie* and open the name box | The coterie with a public wiki page is listed; the one without is not. Typing a name that is not listed is accepted |
| 17.3 | Choose *I plan to form a new coterie*, type a name and a note, wait for autosave, reload the draft | The choice, name and note are still there. Switching back to *No coterie for now* clears the name and note |
| 17.4 | Submit with each choice in turn (join, form, none, and join with the name left empty) | Every submit works. An empty name is simply not stored |
| 17.5 | As staff, open the submitted draft with a join, then one with a new coterie | A *Coterie plan* card says *Plans to join the coterie* or *Plans to form a new coterie*, with the name and note, and says approving does not add the player to a coterie. A *none* draft says the player chose not to name one; a draft with no pick shows nothing |
| 17.6 | **Approve** the draft from 17.5 and open the coterie | The character is on the roster, but is **not** a coterie member, and the coterie's dots and backgrounds are unchanged. Staff add them through the coterie page |
| 17.7 | Type `<script>alert(1)</script>` as the name and `<b>x</b>` as the note, submit, and open the review page | Both show as plain text; nothing runs or is bold |
| 17.8 | As the player, `PUT` a draft with `coterie_plan` set to a string, a number, `{"mode":"recruit","name":"x"}`, a name of 500 characters, a name with control characters, and `{"mode":"join","name":"x","coterie_id":"<a real id>"}` | Every `PUT` is `200`. Send the same values in the body of a new `POST /api/cc/characters` too: it is `201` and the stored draft is cleaned the same way. Odd shapes and unknown modes are dropped; a long name is cut to 80 characters (a note to 300); control characters are removed; `coterie_id` is never stored |
| 17.9 | `GET /api/cc/coteries` signed out, then as a player | Signed out is a redirect to login. Signed in, a list of **names only** (`{"coteries": [...]}`): no ids, members, notes or links, and no disbanded coterie or one without a public page |
| 17.10 | Edit a draft in a dev database so `coterie_plan` is a string or holds a number as its name, then open its review page, the creator, and submit | No page fails and submit works; the review page shows nothing for the bad pick |

## Set 18 — Ingrained Discipline powers (#530)

A character with the Ingrained Discipline flaw can buy up to three levels of
extra powers in the flaw's Discipline with XP, after approval. They are a
normal XP spend (category *Ingrained Discipline power*, level x 5 XP) that
staff approve like any other. They never change the Discipline's rating, and
they stay if the flaw is later removed.

You need an approved character with the flaw (say Auspex, with 3+ dots), a
second approved character without it, a staff account and enough XP.

| # | Step | Expected |
|---|------|----------|
| 18.1 | As the player of the character with the flaw, open **Request XP Spend** and choose *Ingrained Discipline power*. As the other player, look at the same list | The category is listed only for the flaw's owner. Choosing it fills Trait Name with the flaw's Discipline (read-only), asks for a Power Name, disables Current Dots and prices New Dots x 5 |
| 18.2 | Request one level 2 power of that Discipline (new dots 2), then a level 1 power | Both are accepted (10 XP and 5 XP) and show as pending |
| 18.3 | Request a third power: another level 1 | Refused, saying 3 levels are allowed in all and 3 are already bought or pending. Nothing is stored |
| 18.4 | Request: a power of another Discipline; a name that is not a power; a real power at the wrong level (for example a level 2 power as level 1); one you already hold; the same power twice; a level 4 | Each is refused with its own reason and nothing is stored |
| 18.5 | As staff, open the spend, then **Approve** | The XP is charged at level x 5. On the player's sheet (the Flask page, the character app sheet, the PDF and the wiki stats) the power is listed under the Discipline with an *Ingrained* mark, and the Discipline's rating, dice pool and the cost of its next dot are unchanged |
| 18.6 | As the player, request the Discipline's next dot normally (*Discipline (In-Clan)*) | It is priced as before, from the rating without the Ingrained powers (a 4 to 5 purchase is 25 XP) |
| 18.7 | As staff, **Reverse** the approved spend from 18.5 | The XP is restored, the spend is pending again, and only that power leaves the sheet. The rating is unchanged. It still counts toward the 3 levels while pending |
| 18.8 | Approve a pending request, then remove the flaw from the sheet in the staff draft editor and approve another pending request | The first stays on the sheet. The second is refused at approval (no XP charged) because the character no longer has the flaw. The review page, the player's character page and the sheet all show *Ingrained Discipline powers without the flaw*, naming the power. Point the flaw at another Discipline: the same warning, naming the new one |
| 18.9 | `POST /api/spends` for the category as the bot, for a character without the flaw, and for one with it | The first is a 400 with the reason; the second is a 201 with `xpCost` of level x 5. `/xp spend-cost` for the category (new dots 1 to 3) prices level x 5 |
| 18.10 | In the audit log (and the Sheets mirror's log tab), find the submit, approve, reverse, deny and bulk-approve entries for these spends | Each exists. Approve, reverse, deny and bulk approve name the power in square brackets, and the mirror carries the same text as the database entry |
| 18.11 | Give the character 4 Dominate powers and no Obfuscate. Request a level 2 power that needs Obfuscate 2 (Dementation). Then give them one ordinary Obfuscate power and request it again. Then give them Obfuscate 2 only through Ingrained powers (edit the sheet in a dev database) | Each is refused, naming *Obfuscate 2* as an amalgam prerequisite and the rating they have. With two ordinary Obfuscate powers it is accepted. Ingrained powers never count toward the prerequisite. Approval repeats the check |
| 18.12 | Queue two requests that together exceed 3 levels (a level 3 and a level 1, from two tabs for the same character, or by editing the rows in a dev database). As staff, **Bulk approve** both, with the newer ticked first | The older request is approved and its power is added. The newer one is refused and stays pending, listed as skipped. No XP is charged for it |
| 18.13 | In two staff browser tabs on the same pending pair, press **Approve** on both at the same moment (or on the second right after the first loads its review page) | The levels never exceed 3. One approval lands; the other shows a red message refusing it (when the race gets past the preliminary checks, the message lists all three possible reasons: no longer pending, past 3 levels, or the character already has this power approved; when a preliminary check catches it first, the message names the one specific reason), stays pending, charges no XP and adds nothing to the sheet |
| 18.14 | As the player, import a Realm of Darkness sheet that contains a power bought here (find it under its level), then as staff open **Sheet imports** and approve it | On the review page nothing is flagged. After approval the power is still marked *Ingrained* on the sheet, the Discipline's rating is unchanged, the spend can still be reversed (18.7), and removing the flaw still gives the warning |
| 18.15 | Import a sheet that leaves out a power bought here, and open its review page | A yellow *Ingrained Discipline powers missing from this import* box names it and says approving removes it from the living sheet |
| 18.16 | Import a sheet holding a bought power, then **Reverse** its spend, then approve the import | The power is on the new sheet as an ordinary power with no *Ingrained* mark, and counts toward the rating, because no spend backs the mark any more |
| 18.17 | Give a Discipline four ordinary powers and buy two Ingrained ones (one more than the template's five rows), then download the PDF and open it in two PDF viewers | The download works. The Discipline shows four rating dots (not six) and all its powers; the fifth row ends with *also: Power name* and the whole line is readable inside the field (small, not cut off) |
| 18.18 | With an Ingrained power on the sheet, check a Discipline dice pool, Mystic of the Void's Oblivion choices, the Ingrained Discipline Discipline list (Freebies) and the Era XP Discipline levels | Each uses the rating without the Ingrained powers: Resolve 3 with Dominate 4 rolls 7 dice however many are bought, Mystic offers powers up to the real Oblivion rating, and a Discipline whose three dots are partly Ingrained is not offered |

## Set 19 — Discipline powers above their dots (#571)

A warning for staff only. The server accepts these sheets: nothing here is refused.
Use a dev draft you edit as staff (the draft editor), or a Realm of Darkness import.

| # | Do | Expect |
|---|----|--------|
| 19.1 | Give a draft `disciplines` holding only `{"discipline": "oblivion", "name": "Necrotic Plague", "level": 4}`, submit it as the player (`POST /api/cc/characters/<id>/submit`), then open its staff review page | Submit succeeds (the Ceremony prerequisite check still counts the power too). A yellow box headed *holds Discipline powers above the dots behind them* (*Discipline power problems* if an amalgam line shows too, see 19.8) says *Oblivion: Necrotic Plague is a level 4 power, but the sheet holds only 1 Oblivion power (1 dot).* **Approve** still works |
| 19.2 | Review a draft whose Disciplines the creator built (powers at levels 1, 2, 3 in one Discipline, say) | No warning box |
| 19.3 | On a draft, tag the lone level 4 power `"source": "ingrained"`, and separately list it four times | The warning still shows: a draft's own marker is ignored and duplicates count once. (For a character with a bought Ingrained power, import a sheet per 18.14: the power is re-marked by the server and not warned about) |
| 19.3a | Give the lone Necrotic Plague a wrong level: `1`, `"4"`, `4.0`, or none | Submit still succeeds and Bind the Spirit still opens, and the warning still says level 4 (the catalogue level) |
| 19.3b | Import a sheet holding a power bought through Ingrained Discipline (Set 18) at a level above the others, with the spend approved *after* the import was made, then reverse a spend and reload | The import page warns (or stops warning) as approval would store the sheet: the marks are recomputed from the spends approved now. The *holds only N powers* count leaves Ingrained powers out |
| 19.3c | Give a Discipline several powers with no name | Each counts as its own dot; no warning from merging them |
| 19.3d | Take a loresheet dot that opens a Discipline, or spend era XP on a Discipline (In Memoriam), and review the draft | Not covered by automated tests: check no Discipline-power warning appears for an ordinary build |
| 19.3e | Put 2500 ordinary Dominate powers (any names) in a draft's `disciplines`, then the lone level 4 Necrotic Plague last; and separately a draft with three different level 5 powers in each of the 12 Disciplines (36 powers, each above its Discipline's 3 dots) | The first still shows the Necrotic Plague line. The second lists 25 lines, the biggest gaps first (all equal here, so in the order the Disciplines first appear), then *and 11 more.* |
| 19.4 | Give a character Mystic of the Void naming Necrotic Plague with only Shadow Cloak held | No Discipline-power warning (the pick is on the merit, not a held power) |
| 19.5 | Name a power `<b>x</b>` at level 4 alone in its Discipline | The box shows the name as plain text |
| 19.6 | Open the review page of the same draft once approved or rejected | No box: it is news only while the draft awaits a decision |
| 19.7 | As the player, import a Realm of Darkness sheet with a level 4 power and nothing under it in its Discipline, then open it under **Sheet imports** as staff | The same yellow box on the import page; **Approve Import** still works |
| 19.8 | Give a draft Protean *Eyes of the Beast* and *Vicissitude* and no Dominate, submit it, open its review page | Submit succeeds. The box says *Protean: Vicissitude needs Dominate 2 (the sheet holds 0) for its amalgam prerequisite.* **Approve** still works. Add two Dominate powers: the line goes. With one: *(the sheet holds 1)* |
| 19.9 | Repeat 19.8 with Descendant of Baron Vollgirre dot 2 and two Presence powers instead of Dominate | No amalgam line (Presence stands in for Dominate). Without the dot the line returns |
| 19.10 | Import a Realm of Darkness sheet with Protean 1 *Eyes of the Beast* and 2 *Vicissitude* and no Dominate | The same amalgam line on the import page; **Approve Import** still works |

## Recording results

Worth noting for anything that fails:

- Which set and step
- What you expected vs. what happened
- The commit deployed (found as above — not the `gh run list` row alone)
- Draft id, and character name if one was created
- Browser console errors — several past bugs were silent in the UI and visible
  only there
